"""Heating one dish to the right temperature and being sure about it (rules 3 and 4)."""

from math import log1p

from .errors import DishFault, StopFault
from .kernel import TICK
from .thermal import CP, CP_CHEESE, CP_FOOD, HeatModel, Thermometer, steam_w


class Cooking:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = {**m.cfg.control["thermal"], "steam": m.cfg.control["evaporation"]}
        self.serve_min = m.cfg.machine["safety"]["serve_min_c"]
        self.wall_max = m.cfg.machine["safety"]["wall_max_c"]      # compared with the calculated wall temperature, nothing measures it
        self.need = self.serve_min + self.c["serve_margin_c"]        # last reading before pouring
        self.model = HeatModel(self.c, 25.0)
        self.meter = Thermometer(self.c, m.clock)
        self.t = m.clock.now()
        self.there_t = None                  # since when the drum has been standing at COOK
        self.seen = -1e9
        self.t_max = None
        self.steam_g = 0.0
        self.unseen_g = 0.0                  # that part of it which was only guessed, because the program did not run

    # --- every scan -----------------------------------------------------------------------------------

    def scan(self) -> None:
        now = self.clock.now()
        dt, self.t = now - self.t, now
        d = self.m.drum
        if dt > 0:
            self.model.step(min(dt, 60.0), d.watt, d.turning)
        food = self.m.content.heatable
        if food:
            t = self.temperature
            self.steam_g += self._steam(self.model.food if t is None and self.model.cap else t, dt)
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

    def _steam(self, t: float | None, dt: float) -> float:
        """Water that the dish loses in dt seconds."""
        return self.c["steam"]["share"] * steam_w(t) / 2260.0 * dt if t is not None and t > self.c["steam"]["from_c"] else 0.0

    @property
    def temperature(self) -> float | None:
        return self.meter.value

    def new_dish(self) -> None:
        self.model.food, self.model.cap, self.model.energy, self.model.ua_x = 5.0, 0.0, 0.0, 1.0
        self.t_max, self.steam_g, self.unseen_g = None, 0.0, 0.0
        self.meter.reset()

    def memory(self) -> dict:
        """What has to survive a power cut."""
        return {"wall": round(self.model.wall, 1), "food": round(self.model.food, 1), "cap": round(self.model.cap),
                "energy": round(self.model.energy), "t_max": self.t_max, "steam": round(self.steam_g, 1), "unseen": round(self.unseen_g, 1)}

    def restore(self, saved: dict, pause: float) -> None:
        """Go on with a dish after a break of `pause` seconds without heat."""
        if self.model.cap > 0:
            return                                  # the same program ran on all the time
        self.model.wall, self.model.food, self.model.cap = saved["wall"], saved["food"], saved["cap"]
        self.model.energy, self.t_max, self.steam_g = saved["energy"], saved["t_max"], saved["steam"]
        self.unseen_g = saved.get("unseen", 0.0) - self.steam_g
        while pause > 0:                                # it went on steaming, and that weight will be missing in the bowl
            dt = min(pause, 5.0)
            self.steam_g += self._steam(self.model.food, dt)
            self.model.step(dt, 0.0, False)
            pause -= dt
        self.unseen_g += self.steam_g

    def after_wash(self) -> None:
        """The wall is still hot from the last dish. Count only part of that: the model must never promise too much."""
        m, wall = self.m, self.model.wall
        self.model.cap, self.model.ua_x = 0.0, 1.0
        self.model.wall = min(wall, 40.0 + 0.75 * max(0.0, min(wall, 105.0) - 40.0))
        # After a restart the model knows nothing about the wall. The water just used has warmed it at least this far:
        temps, low = self.io.sensors["temps"].value, min(wall, 25.0)
        if temps and temps[2] is not None and m.wash.last:
            water = m.wash.last["water_l"] / m.wash.last["cycles"] * 4180.0
            for _ in range(m.wash.last["cycles"]):
                low += 0.6 * (temps[2] - low) * water / (water + self.c["wall_j_per_k"])      # 0.6: it does not touch all of the wall
            self.model.wall = max(self.model.wall, low)

    def add_food(self, grams: float, temp: float = 5.0) -> None:
        self.model.add(grams, CP_FOOD, temp)

    def seconds_left(self, goal: float, hold_s: float, share: float) -> float:
        """How long heat_to() will still need, by the heat model."""
        limit = share * self.m.cfg.control["cook_head"]["power_max_w"]
        t = self.temperature
        settling = 0.0
        if t is None or t < goal:                    # the last degrees come slowly; how slowly depends on this thermometer
            settling = 4.0 + self.m.store.get("heat_late_s", 5.0) * (1.0 if t is None else min(1.0, (goal - t) / 8.0))
        return self.model.seconds_to(goal, limit, t) * 1.05 + settling + hold_s

    def add_liquid(self, name: str, grams: float, temp: float = 8.0) -> None:
        self.model.add(grams, CP.get(name, 3.5), temp)

    def add_cheese(self, grams: float, temp: float = 5.0) -> None:
        self.model.add(grams, CP_CHEESE, temp)

    # --- heating --------------------------------------------------------------------------------------

    still_t = None                              # since when no turning mark has been seen

    def _check_sensor(self) -> bool:
        """False: no heat at this moment, because nobody can see whether the drum turns."""
        d = self.m.drum
        now = self.clock.now()
        if not d.turning:
            d.heat_off()
            if d.turn_unseen:
                return False                    # comes back at once, or the supervisor reports the lost module
            if self.still_t is None:
                self.still_t = now
            # The heat is off. After a pause on the bus two marks may have passed unseen: wait for the next one before the
            # whole machine stops. But not when the cooker goes on taking current: then its supply has to go at once.
            if now - self.still_t < (0.5 if self.m.io.get("heater_on") else 1.5):
                return False
            self.still_t = None
            raise StopFault("DRUM_NOT_TURNING")
        self.still_t = None
        why = self.meter.trouble()
        if why:
            d.heat_off()
            if self.meter.silent < 4.0 and why == "does not answer":
                return False                    # a few lost telegrams are no broken sensor
            raise DishFault("IR_BROKEN", why=why, stop=True)
        there = self.m.content.grams
        if there and there - self.steam_g < self.c["dry_share"] * there:
            d.heat_off()
            raise DishFault("DRIED_OUT")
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
        ua = c["wall_to_food_w_per_k"] * min(1.3, (cf / 2100.0) ** 0.6) * model.ua_x
        s, steam = self.meter.slope, steam_w(min(t + 5.0, 95.0)) if t > 55 else 1.0
        rise = max(s, 0.0) - steam / cf * log1p(max(s, 0.0) * cf / steam)       # until the wall gives no more than the steam takes
        coming = t + min(s, 0.0) * 8.0 + rise * cw * cf / (cw + cf) / ua
        watt = (goal + extra - coming) * limit / 8.0
        if t > 60 and coming < goal + extra:                     # what the steam takes at that temperature has to come on top
            watt += steam_w(min(goal, 95.0)) + c["loss_w_per_k"] * (model.wall - 25.0)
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
        off_since = blind = None
        mark = None                                  # (time, seconds the model still needed) 8 degrees before the goal
        try:
            while True:
                await TICK
                now = self.clock.now()
                dt, last = now - last, now
                if not self._check_sensor():
                    continue
                t = self.temperature
                if t is None:                                         # just begun, or single answers are missing
                    blind = blind or now
                    d.heat(limit if now - t0 < 6.0 else 0.0)
                    if now - blind > 6.0:
                        raise DishFault("IR_BROKEN", why="does not answer", stop=True)
                    continue
                blind = None
                t_start = t if t_start is None else t_start
                if goal - 8.0 <= t < goal - 5.0 and mark is None:
                    mark = now, self.model.seconds_to(goal, limit, t) * 1.05 + 4.0
                elif t >= goal and mark and held == 0.0:
                    late, old = now - mark[0] - mark[1], self.m.store.get("heat_late_s", 5.0)
                    self.m.store.put("heat_late_s", round(min(max(old + 0.6 * (late - old), -20.0), 35.0), 1))
                    mark = None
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

    async def keep(self, seconds: float, until=None, goal=None) -> float | None:
        """Mix for `seconds`, or until until() is true; add a little heat when the dish would get too cold.
        goal: degrees, or a function that says them. Returns the last temperature."""
        d = self.m.drum
        goal = goal or self.need + 1.0
        now_goal = goal if callable(goal) else lambda: goal
        end, blind = self.clock.now() + seconds, None
        try:
            while self.clock.now() < end and not (until and until()):
                await TICK
                if not self._check_sensor():
                    continue
                t = self.temperature
                if t is None:
                    blind = blind or self.clock.now()
                    if self.there_t is not None and self.clock.now() - blind > 6.0:
                        raise DishFault("IR_BROKEN", why="does not answer", stop=True)
                    continue
                blind = None
                d.heat(self._power(now_goal(), 2.0, self.c["keep_power_w"]))
        finally:
            d.heat_off()
        return self.temperature

    @property
    def hot_enough(self) -> bool:
        """Both witnesses agree that the dish may be poured (rule 3)."""
        t = self.temperature
        return t is not None and self.meter.trouble() is None and t >= self.need \
            and self.model.food >= self.serve_min + self.c["model_margin_c"]
