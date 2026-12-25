"""Heating one dish to the right temperature and being sure about it (rules 3 and 4)."""

from .errors import DishFault, StopFault
from .kernel import TICK
from .thermal import CP, CP_CHEESE, CP_FOOD, HeatModel, Thermometer


class Cooking:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = {**m.cfg.control["thermal"], "steam": m.cfg.control["evaporation"]}
        self.serve_min = m.cfg.machine["safety"]["serve_min_c"]
        self.wall_max = m.cfg.machine["safety"]["wall_max_c"]
        self.need = self.serve_min + self.c["serve_margin_c"]        # last reading before pouring
        self.model = HeatModel(self.c, 25.0)
        self.meter = Thermometer(self.c, m.clock)
        self.t = m.clock.now()
        self.there_t = None                  # since when the drum has been standing at COOK
        self.seen = -1e9
        self.t_max = None
        self.steam_g = 0.0

    # --- every scan -----------------------------------------------------------------------------------

    def scan(self) -> None:
        now = self.clock.now()
        dt, self.t = now - self.t, now
        d = self.m.drum
        if dt > 0:
            self.model.step(min(dt, 60.0), d.watt, d.turning)
        food = self.m.content.state == "food"
        if food and self.temperature is not None and self.temperature > self.c["steam"]["from_c"]:
            self.steam_g += self.c["steam"]["g_per_s"] * dt
        if food and d.is_at(d.cook, 5.0):
            if self.there_t is None:
                self.there_t = now
                self.meter.reset()
            s = self.io.sensors["ir"]
            s.hurry(0.5)
            if now - self.there_t > 1.8 and s.t > self.seen:
                self.seen = s.t
                self.meter.feed(s.t, s.value)
                v = self.meter.value
                if v is not None and self.meter.trouble() is None:
                    self.t_max = v if self.t_max is None else max(self.t_max, v)
        elif self.there_t is not None:
            self.there_t = None
            self.meter.reset()

    @property
    def temperature(self) -> float | None:
        return self.meter.value

    def new_dish(self) -> None:
        self.model.food, self.model.cap, self.model.energy = 5.0, 0.0, 0.0
        self.t_max, self.steam_g = None, 0.0
        self.meter.reset()

    def memory(self) -> dict:
        """What has to survive a power cut."""
        return {"wall": round(self.model.wall, 1), "food": round(self.model.food, 1), "cap": round(self.model.cap),
                "energy": round(self.model.energy), "t_max": self.t_max, "steam": round(self.steam_g, 1)}

    def restore(self, saved: dict, pause: float) -> None:
        """Go on with a dish after a break of `pause` seconds without heat."""
        if self.model.cap > 0:
            return                                  # the same program ran on all the time
        self.model.wall, self.model.food, self.model.cap = saved["wall"], saved["food"], saved["cap"]
        self.model.energy, self.t_max, self.steam_g = saved["energy"], saved["t_max"], saved["steam"]
        self.model.step(pause, 0.0, False)

    def after_wash(self) -> None:
        temps = self.io.sensors["temps"].value
        self.model.cap = 0.0
        self.model.wall = temps[2] if temps and temps[2] is not None else 55.0

    def add_food(self, grams: float, temp: float = 5.0) -> None:
        self.model.add(grams, CP_FOOD, temp)

    def add_liquid(self, name: str, grams: float, temp: float = 8.0) -> None:
        self.model.add(grams, CP.get(name, 3.5), temp)

    def add_cheese(self, grams: float, temp: float = 5.0) -> None:
        self.model.add(grams, CP_CHEESE, temp)

    # --- heating --------------------------------------------------------------------------------------

    def _check_sensor(self) -> bool:
        """False: no heat at this moment, because nobody can see whether the drum turns."""
        d = self.m.drum
        if not d.turning:
            d.heat_off()
            if d.turn_unseen:
                return False                    # comes back at once, or the supervisor reports the lost module
            raise StopFault("DRUM_NOT_TURNING")
        why = self.meter.trouble()
        if why:
            d.heat_off()
            raise DishFault("IR_BROKEN", why=why, stop=True)
        t = self.temperature
        if t is not None and t > self.model.food + 20.0 and self.clock.now() - self.there_t > 12.0:
            d.heat_off()
            raise DishFault("IR_BROKEN", why=f"shows {t:.0f} C, but the heat so far can only give "
                                             f"{self.model.food:.0f} C", stop=True)
        return True

    def _power(self, goal: float, extra: float, limit: float) -> float:
        """Heat stored in the wall keeps flowing into the food: aim with the temperature that will come anyway."""
        c, model = self.c, self.model
        t = self.temperature
        t = model.food if t is None else t
        cf, cw = max(model.cap, 300.0), c["wall_j_per_k"]
        ua = c["wall_to_food_w_per_k"] * min(1.3, (cf / 2100.0) ** 0.6)
        coming = t + self.meter.slope * cw * cf / (cw + cf) / ua
        watt = (goal + extra - coming) * limit / 8.0
        roof = (self.wall_max - model.wall) * 60.0 + ua * (self.wall_max - model.food)      # never overheat the wall
        return max(0.0, min(watt, limit, roof))

    async def heat_to(self, goal: float, hold_s: float, share: float) -> None:
        """Heat until sensor and heat balance both say `goal`, and stay there for hold_s."""
        d, c = self.m.drum, self.c
        limit = share * self.m.cfg.control["cook_head"]["power_max_w"]
        t0 = last = self.clock.now()
        planned = self.model.seconds_to(goal, limit)
        t_start = None
        model_start = self.model.food
        held = 0.0
        off_since = None
        try:
            while True:
                await TICK
                now = self.clock.now()
                dt, last = now - last, now
                if not self._check_sensor():
                    continue
                t = self.temperature
                if t is None:
                    d.heat(limit)
                    if now - t0 > 6.0:
                        raise DishFault("IR_BROKEN", why="does not answer", stop=True)
                    continue
                t_start = t if t_start is None else t_start
                watt = self._power(goal, c["overshoot_c"] if t < goal else 4.0, limit)
                if t > c["max_c"]:
                    watt = 0.0
                d.heat(watt)
                # Is the heater doing what it should?
                rise = self.model.food - model_start
                if now - t0 > 25.0 and rise > 18.0 and t - t_start < 0.3 * rise:
                    raise DishFault("HEATER_DEAD", stop=True)
                if d.watt == 0:
                    off_since = off_since or now
                    if now - off_since > 10.0 and t > goal + c["overshoot_c"] + 3 and self.meter.slope > 0.1:
                        raise StopFault("HEATER_STUCK")
                else:
                    off_since = None
                if t >= goal and self.model.food >= self.serve_min + c["model_margin_c"]:
                    held += dt
                    if held >= hold_s:
                        return
                elif t < goal - 1.5:
                    held = 0.0
                if now - t0 > planned * c["slowest"] + 40.0 + hold_s:
                    raise DishFault("HEATER_WEAK", stop=True)
        finally:
            d.heat_off()

    async def keep(self, seconds: float, until=None) -> float | None:
        """Mix for `seconds`, or until until() is true; add a little heat when the dish would get too cold.
        Returns the last temperature."""
        d = self.m.drum
        goal = self.need + 1.0
        end = self.clock.now() + seconds
        try:
            while self.clock.now() < end and not (until and until()):
                await TICK
                if not self._check_sensor():
                    continue
                t = self.temperature
                if t is None:
                    if self.there_t is not None and self.clock.now() - self.there_t > 6.0:
                        raise DishFault("IR_BROKEN", why="does not answer", stop=True)
                    continue
                d.heat(self._power(goal, 2.0, self.c["keep_power_w"]))
        finally:
            d.heat_off()
        return self.temperature

    @property
    def hot_enough(self) -> bool:
        """Both witnesses agree that the dish may be poured (rule 3)."""
        t = self.temperature
        return t is not None and self.meter.trouble() is None and t >= self.need \
            and self.model.food >= self.serve_min + self.c["model_margin_c"]
