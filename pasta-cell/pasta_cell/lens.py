"""Every morning: do the two infrared sensors above the drum see enough, and does the air that keeps their lenses clean work?

A lens that lets only half of the radiation through shows a warm drum almost right and a hot one far too cold: the limit
relay would then cut at about 365 C instead of 230 C. Boiling water is a temperature that everybody has at hand, and far
enough from the room to show a dirty lens. The food thermometer is read by this program, the display of the limit relay by
a person: this program cannot see it.
"""

import time as _time

from .errors import StopFault
from .kernel import TICK, sleep

DAY = 86400.0


class LensCheck:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = m.cfg.control["lens_check"]
        self.air_test = False               # the opened input is not a fault now: somebody presses the button

    def _day(self, t: float) -> int:
        """Number of the working day; it begins at `day_starts_h`, so a late evening still belongs to the day before."""
        return int((t + (_time.localtime(t).tm_gmtoff or 0) - self.c["day_starts_h"] * 3600.0) // DAY)

    @property
    def passed(self) -> bool:
        """Has the check been passed today? Without that no dish starts."""
        t, now = self.m.store["lens_t"], self.clock.wall()
        return t is not None and t <= now and self._day(t) == self._day(now)

    async def run(self) -> None:
        m = self.m
        if self.passed or m.content.state != "clean":
            return
        await self.air()
        m.say("Warm rinse")
        await m.wash.run()
        m.cooking.after_wash()
        await self.boil()
        m.store.put("lens_t", round(self.clock.wall(), 1))
        m.log("the two infrared sensors and their air have been checked")

    # --- the air --------------------------------------------------------------------------------------

    def _loop(self) -> bool | None:
        """Input 21.6 as it was read just now; None when the module does not answer."""
        if self.clock.now() - self.io.read_t[self.io.in_wire["thermostat_ok"][0]] > 0.5:
            return None
        return self.io.get("thermostat_ok")

    async def air(self) -> None:
        """A person stops the air for a moment with the spring-return button. This program looks itself whether the heat gets blocked."""
        m, c = self.m, self.c
        done = m.store["lens_air_t"]
        if done is not None and 0 <= self.clock.wall() - done < c["air_again_min"] * 60:
            return                                               # done a moment ago, and then something else stopped the machine
        m.say("Test of the lens air")
        since = [None]

        def dropped() -> bool:
            if self._loop() is not False:
                since[0] = None
                return False
            since[0] = since[0] or self.clock.now()
            return self.clock.now() - since[0] >= c["air_drop_s"]
        self.air_test = True
        try:
            if await m.ask("LENS_AIR", {"no": "I have pressed it, and nothing happened"}, until=dropped) is not None:
                raise StopFault("LENS_AIR_FAILED")
            end = self.clock.now() + c["air_back_s"]
            while self._loop() is not True:                      # let go, and the pressure is back
                await TICK
                if self.clock.now() > end:
                    if await m.ask("LENS_RESET", {"no": "It does not come back"}, until=lambda: self._loop() is True) is not None:
                        raise StopFault("THERMOSTAT")
        finally:
            self.air_test = False
        m.store.put("lens_air_t", round(self.clock.wall(), 1))
        m.log("test of the lens air: the heat was blocked while the button was pressed")
        await sleep(self.clock, m.cfg.control["cook_head"]["boot_s"])        # the cook head had lost its supply

    # --- boiling water --------------------------------------------------------------------------------

    async def boil(self) -> None:
        m, d, c, cook = self.m, self.m.drum, self.c, self.m.cooking
        m.say("Checking the infrared sensors with boiling water")
        await m.trough.move("wash")
        await d.tilt_to(d.wash_deg)
        await d.spin(m.cfg.machine["drum"]["rpm_gentle"])
        m.content.set_water(c["water_g"])                        # first the books, then the water
        got = await m.wash.fill(c["water_g"] / 1000.0) * 1000.0
        if got < 0.9 * c["water_g"]:
            raise StopFault("NO_WATER")
        m.content.set_water(got)
        cook.new_dish()
        cook.model.ua_x = c["water_x"]
        temps = self.io.sensors["temps"].value
        cook.add_liquid("water", got, temps[2] if temps and temps[2] is not None else 40.0)
        await d.tilt_to(d.cook)
        low, high = c["low_c"], c["high_c"]
        try:
            t = await self._until_it_boils()
            m.log(f"boiling water: the food thermometer shows {t:.1f} C")
            if not low <= t <= high:
                raise StopFault("LENS_IR", temp=round(t), low=low, high=high)
            end = self.clock.now() + c["answer_max_s"]

            def keep() -> bool:                                  # the person has to walk to the relay and to look
                self._simmer()
                return self.clock.now() > end
            answer = await m.ask("LENS_CHECK", {"yes": f"Yes, between {low} and {high} C", "no": "No, it shows something else"}, until=keep,
                                 temp=round(t), low=low, high=high)
        finally:
            d.heat_off()
        if answer is None:
            raise StopFault("LENS_LATE", seconds=c["answer_max_s"])
        if answer != "yes":
            raise StopFault("LENS_DOUBT", low=low, high=high)
        await m.wash.empty()
        d.stop_spin()
        m.content.set_clean()
        cook.after_wash()
        await d.tilt_to(d.load)

    def _simmer(self) -> None:
        """Just enough heat to replace what the steam takes; the wall is then hardly hotter than the water."""
        if self.m.cooking._check_sensor():
            self.m.drum.heat(self.c["simmer_w"])

    async def _until_it_boils(self) -> float:
        """Full power until the water does not get any warmer, then only what keeps it boiling. Returns what the food thermometer
        shows. The calculated wall temperature stays below its limit as always."""
        c, d, cook = self.c, self.m.drum, self.m.cooking
        limit = self.m.cfg.control["cook_head"]["power_max_w"]
        t0 = self.clock.now()
        start = flat = None
        food0, joule0 = cook.model.food, cook.model.energy
        while True:
            await TICK
            now, t = self.clock.now(), cook.temperature
            if now - t0 > c["time_max_s"] or cook.model.energy - joule0 > c["energy_max_kj"] * 1000.0:
                raise StopFault("LENS_NO_BOIL", temp="?" if t is None else round(t), seconds=round(now - t0))
            if not cook._check_sensor():
                flat = None
                continue
            if t is None:
                d.heat(limit if now - t0 < 6.0 else 0.0)         # just begun, or single answers are missing
                continue
            start = t if start is None else start
            d.heat(cook._power(200.0, 0.0, limit))
            if cook.model.food < 99.0 or cook.meter.slope > 0.15:
                flat = None
                continue
            flat = flat or now
            if now - flat > 5.0:
                break
        if t - start < 0.5 * (cook.model.food - food0):          # hardly any warmer: no heat, or a thermometer that sees nothing
            raise StopFault("LENS_NO_BOIL", temp=round(t), seconds=round(self.clock.now() - t0))
        end = self.clock.now() + c["settle_s"]
        while self.clock.now() < end or cook.temperature is None:
            await TICK
            self._simmer()
            if self.clock.now() > end + 5.0:
                raise StopFault("IR_BROKEN")
        return cook.temperature
