"""Washing the drum: hot water in, spin, tip into the trough, twice (rule 7)."""

from .errors import StopFault
from .kernel import TICK, sleep, until


class Wash:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.w = m.cfg.machine["wash"]
        self.c = m.cfg.control["wash"]
        self.closed_t = -1e9
        self.closed_l = 0.0
        self.leak_t = -1e9
        self.running_by_itself = False             # the valve is shut but the meter keeps counting
        self.last = {}

    # --- water ----------------------------------------------------------------------------------------

    def close(self) -> None:
        if self.io.on("water"):
            self.closed_t, self.closed_l = self.clock.now(), self.io.litres
        self.io.set("water", False)

    def watch(self) -> StopFault | None:
        """Does water run although the valve is shut?"""
        if self.io.on("water"):
            return None
        now, litres = self.clock.now(), self.io.litres
        if now - self.closed_t < 2.0:                              # the last drops
            self.closed_l = litres
            return None
        if litres - self.closed_l > self.c["leak_l"]:
            self.closed_l, self.closed_t = litres, now
            self.leak_t = now
            if not self.running_by_itself:
                self.running_by_itself = True
                return StopFault("WATER_RUNS")
        elif self.running_by_itself and now - self.leak_t > 6.0:
            self.running_by_itself = False
        return None

    async def fill(self, litres: float) -> float:
        """Spray `litres` into the drum, counted by the water meter."""
        temps = self.io.sensors["temps"].value
        hot = temps[2] if temps else None
        if hot is not None and hot > self.w["max_water_c"]:
            raise StopFault("WATER_TOO_HOT", temp=round(hot))
        await self._drain_free(15.0)
        self.m.guard.water()
        start = seen = self.io.litres
        t0 = flow_t = self.clock.now()
        got = 0.0
        self.io.set("water", True)
        try:
            while True:
                if "counter" in self.io.sensors:
                    self.io.sensors["counter"].hurry(0.5)
                await TICK
                now = self.clock.now()
                got = self.io.litres - start
                if got >= litres:
                    break
                if not self.io.get("trough_at_wash"):
                    raise StopFault("TROUGH_LOST")
                if self.io.get("drain_high"):
                    raise StopFault("DRAIN_BLOCKED")
                if self.io.litres > seen:
                    seen, flow_t = self.io.litres, now
                if now - t0 > self.c["max_fill_s"] or now - flow_t > self.c["no_flow_s"]:
                    break
        finally:
            self.close()
        return got

    async def _drain_free(self, seconds: float) -> None:
        if self.io.get("drain_high") and not await until(self.clock, lambda: not self.io.get("drain_high"), seconds):
            raise StopFault("DRAIN_BLOCKED")

    # --- the whole wash -------------------------------------------------------------------------------

    async def run(self, cycles: int | None = None) -> None:
        """Leaves the drum clean, at the washing angle. The journal says "dirty" until the last drop is out."""
        m, d = self.m, self.m.drum
        if m.content.state == "food":
            raise StopFault("INTERLOCK", why="washing with food in the drum")
        m.content.begin("wash")
        await m.trough.move("wash")
        cycles = cycles or (1 if m.cfg.machine["kitchen_tests"]["one_wash_cycle"] else self.w["cycles"])
        rpm = m.cfg.machine["drum"]["rpm_wash"]
        done = 0
        used = 0.0
        again = False
        while done < cycles:
            await d.tilt_to(d.wash_deg)
            await d.spin(rpm)
            got = await self.fill(self.w["water_l"])
            used += got
            if got >= self.c["min_litres"]:
                await sleep(self.clock, self.w["spin_s"])
                if done == cycles - 1 and not self._look_at_water(last=again) and not again:
                    again, cycles = True, cycles + 1             # perhaps only the wall was very hot: rinse once more and look again
                done += 1
                await self.empty()
            else:
                await self.empty()
                raise StopFault("NO_WATER")
        self.last = {"cycles": cycles, "water_l": round(used, 2)}
        d.stop_spin()
        m.content.set_clean()

    async def empty(self) -> None:
        """Tip the drum into the trough and bring it back."""
        d = self.m.drum
        await self._drain_free(15.0)
        await d.tilt_to(d.pour)
        await sleep(self.clock, self.w["drain_s"])
        await d.tilt_to(d.wash_deg)
        await self._drain_free(20.0)

    def _look_at_water(self, last: bool = True) -> bool:
        """The drum is full of water of known temperature: the best moment to check the food thermometer. False: it is
        wrong. That is told only when it was the last look."""
        ir, temps = self.io.sensors["ir"], self.io.sensors["temps"].value
        if ir.age > 2.0 or ir.value is None or not temps or temps[2] is None:
            return True
        off = ir.value - temps[2]
        usual = self.m.store.get("ir_usual", 0.0)
        self.m.store.put("ir_off", round(off, 1))
        good = abs(off - usual) <= self.m.cfg.control["thermal"]["wash_check_c"]
        if not good and not last:
            return False
        if not good:
            self.m.notes.show("IR_DOUBT", off=round(off - usual))
            self.m.store.put("ir_doubt", True)
        else:
            self.m.store.put("ir_usual", round(usual + 0.1 * (off - usual), 2))
            self.m.notes.clear("IR_DOUBT")
            self.m.store.put("ir_doubt", None)
        return good
