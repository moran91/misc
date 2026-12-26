"""Overheat test (test S4a in the build guide): does the overheating protection really cut an empty, dry drum?

A service function for the electrician. It is the only way to heat an empty drum, it can be reached only from the service page
while nothing at all is going on, and it always ends with everything switched off. Afterwards the drum has to cool down
before the machine does anything else.
"""

import time as _time
from math import exp

from .errors import StopFault
from .kernel import TICK, sleep


class OverheatTest:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = m.cfg.control["overheat_test"]
        self.active = False                 # an empty drum may be heated (see Guard.heat): only while _heat() runs

    def refuse(self) -> str | None:
        """Why the test cannot begin now."""
        m, io = self.m, self.io
        if m.mode not in ("ready", "overheat"):
            return "First the machine must be started and ready."
        if m.mode == "ready" and m.want:
            return "The machine is about to do something else."
        if not m.paused:
            return "Press \"No new dishes\" first."
        if m.orders.waiting() or self.clock.now() - m.till_t < self.c["till_quiet_s"]:
            return "There are orders, or the till is still connected. Cancel the orders and log the till out first."
        if m.line.dish or m.line.next or m.line.todo or m.bath.baskets() or m.store["held"] or m.content.state != "clean":
            return "Something is still in progress."
        if m.window_state != "none":
            return "A bowl stands in the window."
        if not io.get("door_closed") or not io.get("safety_ok") or not io.get("pump_door_closed") or m.flap.opened:
            return "All doors, the window and the door in front of the pumps must be closed."
        if not io.fitted("heater_on"):
            return "The current sensor of the cooker is not connected."
        if not io.get("thermostat_ok"):
            return "The overheating protection has already cut."
        return None

    async def run(self) -> None:
        m = self.m
        m.mode = "overheat"
        for code, yes in (("OVERHEAT_EMPTY", "The drum is empty and dry"),
                          ("OVERHEAT_PEOPLE", "The electrician with the extinguisher is here, and one person stands at the stop button")):
            end = self.clock.now() + self.c["answer_max_s"]
            if await m.ask(code, {"no": "Do not test", "yes": yes}, until=lambda: self.clock.now() > end) != "yes":
                m.log("overheat test: not confirmed, nothing was heated")
                return
        why = self.refuse()
        if why:
            await m.ask("OVERHEAT_NOT_NOW", {"ok": "All right"}, why=why)
            return
        d = m.drum
        m.say("Overheat test")
        m.lids.close_all()
        await m.trough.move("wash")
        await d.tilt_to(self.c["deg"])
        await d.spin(m.cfg.machine["drum"]["rpm_gentle"])
        result = self.result = {"passed": False, "why": "The test was broken off before the protection had cut"}
        # Until it is passed the protection counts as broken, also when the test is broken off by the stop button or a power cut.
        self.m.store.put("locked", {"code": "OVERHEAT_FAILED", "info": {"why": result["why"]}})
        try:
            result = await self._heat()
        finally:
            d.heat_off()
            self._note(result)
        if result["passed"]:
            m.store.put("locked", None)
            raise StopFault("OVERHEAT_PASSED", seconds=result["cut_s"], current=result["current_s"])
        raise StopFault("OVERHEAT_FAILED", why=result["why"])

    async def _heat(self) -> dict:
        """Full power until input 21.6 opens."""
        d, io, c = self.m.drum, self.io, self.c
        module = io.in_wire["thermostat_ok"][0]
        t0 = self.clock.now()
        self._hot()
        self.m.content.set_dirty()                               # whatever is left on the wall burns: it is washed afterwards
        self.active = True
        try:
            while True:
                await TICK
                now = self.clock.now()
                if not io.get("thermostat_ok") and now - io.read_t[module] < 0.3:
                    break
                if now - t0 >= c["time_max_s"]:
                    return {"passed": False, "why": f"No cut within {c['time_max_s']} s"}
                if d.turning:
                    d.heat(self.m.cfg.control["cook_head"]["power_max_w"])
                elif now - t0 > 5.0 and not d.turn_unseen:
                    raise StopFault("DRUM_NOT_TURNING")
        finally:
            self.active = False
            d.heat_off()
            self._hot()
        cut = self.clock.now()
        self.result.update(why="The protection has cut, but the cooker went on taking current", cut_s=round(cut - t0))
        self.m.say(f"The protection has cut after {cut - t0:.0f} s")
        while io.get("heater_on") or self.clock.now() - io.read_t[io.in_wire["heater_on"][0]] > 0.3:
            await TICK
            if self.clock.now() - cut > c["current_max_s"]:
                return {"passed": False, "why": f"The cooker still took current {c['current_max_s']:.0f} s after the cut", "cut_s": round(cut - t0)}
        return {"passed": True, "cut_s": round(cut - t0), "current_s": round(self.clock.now() - cut, 1)}

    def _note(self, result: dict) -> None:
        m, now = self.m, self.clock.wall()
        m.log(f"overheat test: {'passed' if result['passed'] else 'FAILED'}, {result}")
        m.records.append(_time.strftime("%Y-%m", _time.localtime(now)),
                         {"event": "overheat test", "at": _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(now)), **result})

    # --- the hot drum afterwards ----------------------------------------------------------------------

    def _hot(self) -> None:
        self.m.store.put("hot", {"wall": self.c["cut_c"] + 30.0, "t": round(self.clock.wall(), 1)})       # also after a power cut

    @property
    def wall(self) -> float:
        """Calculated from the time since the test. Bare steel looks colder to an infrared sensor than it is, so the sensor alone
        is not believed."""
        hot, th = self.m.store["hot"], self.m.cfg.control["thermal"]
        if not hot:
            return 25.0
        age = max(0.0, self.clock.wall() - hot["t"])
        return 25.0 + (hot["wall"] - 25.0) * exp(-age * th["loss_w_per_k"] / th["wall_j_per_k"])

    @property
    def hot(self) -> bool:
        """The doors stay locked so long."""
        return bool(self.m.store["hot"]) and self.wall >= self.c["cool_c"]

    async def cool(self) -> None:
        """After the test, also after a restart in between: turn without heat until the drum is no longer hot."""
        m, c = self.m, self.c
        if not m.store["hot"]:
            return
        d, ir, t0 = m.drum, self.io.sensors["ir"], self.clock.now()
        await d.tilt_to(d.cook)
        await d.spin(m.cfg.machine["drum"]["rpm_gentle"])
        await sleep(self.clock, 3.0)
        cold = None
        while True:
            await TICK
            now = m.calm_t = self.clock.now()                    # this takes its time, nothing is stuck
            ir.hurry(0.5)
            if now - t0 > c["cool_max_s"]:
                raise StopFault("IR_BROKEN", why="does not get colder")
            shown = ir.value if ir.value is not None and ir.age < 2.0 else 999.0
            m.say(f"The drum cools down after the overheat test, about {max(shown, self.wall):.0f} C" if shown < 900 else "The drum cools down")
            if max(shown, self.wall) >= c["cool_c"]:
                cold = None
                continue
            cold = cold or now
            if now - cold > 5.0:
                break
        d.stop_spin()
        m.store.put("hot", None)
        m.cooking.model.wall = c["cool_c"]
        m.log("the drum has cooled down after the overheat test")
