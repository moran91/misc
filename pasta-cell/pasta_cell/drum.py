"""The cook head: tilt, turn, heat.

`CookHead` is what the rest of the program relies on. `RelayCookHead` is the implementation for a head with knobs
and buttons: two tilt relays, a run relay, a heat relay, two 0-10 V signals and our own inclinometer. A head with a
serial interface would get its own class and nothing else would change.
"""

from abc import ABC, abstractmethod

from .errors import StopFault
from .kernel import TICK, sleep, until


class CookHead(ABC):
    """Angles in degrees of the drum axis above horizontal; rpm; watt."""

    @property
    @abstractmethod
    def angle(self) -> float | None: ...

    @abstractmethod
    async def tilt_to(self, deg: float) -> None: ...

    @abstractmethod
    async def spin(self, rpm: float) -> None: ...

    @abstractmethod
    def stop_spin(self) -> None: ...

    @property
    @abstractmethod
    def turning(self) -> bool: ...

    @abstractmethod
    def heat(self, watt: float) -> None: ...

    @abstractmethod
    def heat_off(self) -> None: ...


class RelayCookHead(CookHead):
    def __init__(self, m):
        cfg = m.cfg
        self.m, self.io, self.clock = m, m.io, m.clock
        d = cfg.machine["drum"]
        self.c = cfg.control["cook_head"]
        self.load, self.cook, self.pour = d["load_deg"], d["cook_deg"], d["pour_deg"]
        self.wash_deg = self.c["wash_deg"]
        self.tol, self.timeout = d["tol_deg"], d["tilt_timeout_s"]
        self.fine = min(0.9, self.tol / 2)
        self.lead = {1: 0.3 * self.c["tilt_deg_s"], -1: 0.3 * self.c["tilt_deg_s"]}
        self.tilting = 0
        self.expected: float | None = None          # where it should be standing
        self.proven = False                         # the inclinometer followed the motor since the last start
        self.pulse_end = None
        self.corrections: list[float] = []
        self.rpm = 0.0
        self.spin_t = -1e9
        self.spin_edges = 0
        self.slower, self.slower_t = 0.0, -1e9
        self.heat_min = cfg.machine["safety"]["heat_min_deg"]
        self.watt = 0.0
        self.heat_t = -1e9
        self.cold_t = m.clock.now()                 # since when no heat has been ordered
        self.last_angle: tuple[float, float] | None = None      # (time, degrees)
        self.motor_t = m.clock.now()                # when the tilt motor was last on
        self.step: tuple[float, float] | None = None            # a sudden change of the angle that is not explained yet

    # --- tilt -----------------------------------------------------------------------------------------

    @property
    def angle(self) -> float | None:
        s = self.io.sensors["incl"]
        if s.value is None or s.age > 1.2 or not -75 <= s.value <= 95:
            return None
        return s.value

    def is_at(self, deg: float, tol: float | None = None) -> bool:
        a = self.angle
        return a is not None and not self.tilting and abs(a - deg) <= (self.tol if tol is None else tol)

    @property
    def at_load(self) -> bool:
        return self.is_at(self.load)

    def _drive(self, way: int) -> None:
        self.tilting = way
        self.motor_t = self.clock.now()
        self.io.set("drum_down" if way > 0 else "drum_up", False)
        self.io.set("drum_up" if way > 0 else "drum_down", True)

    def tilt_off(self) -> None:
        if self.tilting:
            self.motor_t = self.clock.now()
        self.tilting = 0
        self.pulse_end = None
        self.io.set("drum_up", False)
        self.io.set("drum_down", False)

    async def _read_angle(self) -> float:
        s = self.io.sensors["incl"]
        t = s.t
        s.hurry(1.0)
        if not await until(self.clock, lambda: s.t > t and self.angle is not None, 1.5):
            raise StopFault("ANGLE_UNKNOWN")
        return self.angle

    async def tilt_to(self, deg: float) -> None:
        a = await self._read_angle()
        if abs(a - deg) <= self.fine and not self.tilting:
            self.expected = deg
            return
        self.m.guard.drum_tilt(deg)
        self.expected = None
        end = self.clock.now() + self.timeout
        failed = 0
        try:
            while abs(deg - a) > self.fine:
                way = 1 if deg > a else -1
                self._not_blindly(a, way)
                ok = await self._run(way, deg, end)
                if not ok:
                    failed += 1
                    if failed > 1 or self.clock.now() > end:
                        self.proven = False
                        raise StopFault("TILT_STUCK", angle=round(a), wanted=deg)
                    await sleep(self.clock, 0.8)
                a = await self._read_angle()
                if self.clock.now() > end + 3:
                    raise StopFault("TILT_STUCK", angle=round(a), wanted=deg)
        finally:
            self.tilt_off()
        self.expected = deg

    async def _run(self, way: int, deg: float, end: float) -> bool:
        """Motor on until the drum will coast to `deg`. False when the angle does not follow."""
        s = self.io.sensors["incl"]
        a0 = a = self.angle
        t0 = self.clock.now()
        if abs(deg - a0) <= self.lead[way] + 0.3:                # small correction: a timed push
            self._drive(way)
            await sleep(self.clock, max(0.08, abs(deg - a0) / self.c["tilt_deg_s"] - 0.05))
            self.tilt_off()
            await sleep(self.clock, 0.45)
            return True
        self._drive(way)
        mark, mark_t = a0, t0
        while (deg - a) * way > self.lead[way]:
            s.hurry(0.5)
            await TICK
            now = self.clock.now()
            self.m.guard.drum_tilting(deg)
            a = self.angle
            if a is None:
                raise StopFault("ANGLE_UNKNOWN")
            if (a - mark) * way > 0.8:
                mark, mark_t = a, now
            if (a - a0) * way < -3.0:
                raise StopFault("TILT_WRONG_WAY")
            if now - mark_t > 1.4 or now > end:
                self.tilt_off()
                self.m.store.put("blind_deg", self.m.store.get("blind_deg", 0.0) + way * (now - mark_t) * self.c["tilt_deg_s"])
                return False
        self.tilt_off()
        self.proven = True
        if self.m.store.get("blind_deg"):
            self.m.store.put("blind_deg", 0.0)
        await sleep(self.clock, 0.45)
        over = (self.angle - deg) * way if self.angle is not None else 0.0
        self.lead[way] = min(max(self.lead[way] + 0.6 * over, 0.3), 6.0)
        return True

    def _not_blindly(self, a: float, way: int) -> None:
        """The motor ran and the angle did not follow. Is the drum stuck or the sensor? Nobody knows, so count as if the
        drum had moved every time, and stop before food could run out."""
        blind = self.m.store.get("blind_deg", 0.0)
        if blind and way < 0 and self.m.content.state == "food" and a + blind - 1.8 * self.c["tilt_deg_s"] < self.c["spill_deg"]:
            raise StopFault("TILT_BLIND", angle=round(a))

    async def prove(self) -> None:
        """Move the drum a little and see whether the inclinometer follows (after every start)."""
        if self.proven:
            return
        a = await self._read_angle()
        await self.tilt_to(a + 12 if a < 45 else a - 12)       # never towards the point where food runs out
        self.proven = True

    # --- turning --------------------------------------------------------------------------------------

    async def spin(self, rpm: float) -> None:
        """Turn the drum and make sure that it really turns."""
        self.start_spin(rpm)
        if not await until(self.clock, lambda: self.turning, 3.5):
            self.io.set("drum_run", False)                      # one more try: thermal switch, sticky contact
            await sleep(self.clock, 0.8)
            self.io.set("drum_run", True)
            self.spin_edges = self.io.edges.get("drum_turning", 0)
            if not await until(self.clock, lambda: self.turning, 3.5):
                self.stop_spin()
                raise StopFault("DRUM_NOT_TURNING")

    def start_spin(self, rpm: float) -> None:
        self.m.guard.motion()
        c = self.c
        if self.rpm == 0 or not self.io.on("drum_run"):
            self.spin_edges = self.io.edges.get("drum_turning", 0)
            self.spin_t = self.clock.now()
        if self.rpm < rpm:                                      # the drum needs a moment to become faster
            self.slower, self.slower_t = self.rpm or rpm, self.clock.now()
        self.rpm = rpm
        self.io.set_mv("drum_speed", (rpm - c["rpm_min"]) / (c["rpm_max"] - c["rpm_min"]) * 10000)
        self.io.set("drum_reverse", False)
        self.io.set("drum_run", True)

    def stop_spin(self) -> None:
        if self.watt:
            self.heat_off()
        self.rpm = 0.0
        self.io.set("drum_run", False)
        self.io.set("drum_reverse", False)

    @property
    def edge_limit(self) -> float:
        """Longest time between two changes of the turning sensor at the present speed."""
        rpm = min(self.rpm, self.slower) if self.clock.now() - self.slower_t < 3.0 else self.rpm
        return 1.7 * 60.0 / max(rpm, 1) / (2 * self.c["turn_marks"]) + 0.3

    @property
    def turn_unseen(self) -> bool:
        """The module with the turning sensor does not answer: "not turning" then means "nobody knows"."""
        if not self.io.fitted("drum_turning"):
            return False
        return self.clock.now() - self.io.read_t[self.io.in_wire["drum_turning"][0]] > 0.5

    @property
    def turning(self) -> bool:
        if not self.rpm or not self.io.on("drum_run"):
            return False
        if not self.io.fitted("drum_turning"):
            return self.clock.now() - self.spin_t > 1.0          # nobody can know
        if self.io.edges["drum_turning"] - self.spin_edges < 2:
            return False
        fresh = self.clock.now() - self.io.read_t[self.io.in_wire["drum_turning"][0]] < 0.8
        # 2.4 s: whatever the bus does, the heat goes off before the drum has stood still for 3 s (rule 4)
        return fresh and self.io.seen_since("drum_turning") < self.edge_limit and self.io.since("drum_turning") < 2.4

    # --- heat -----------------------------------------------------------------------------------------

    def heat(self, watt: float) -> None:
        """Set the heating power. Must be called again at least every 3 s, otherwise the heat goes off."""
        lo, hi = self.c["power_min_w"], self.c["power_max_w"]
        if self.step or self.too_low:                            # the angle has just jumped or sagged: watch() finds out why
            self.heat_off()
            return
        self.m.guard.heat()
        self.heat_t = self.clock.now()
        if watt < lo:                                            # below the smallest setting: switch on and off
            on = watt > 30 and self.clock.now() % 20.0 < 20.0 * watt / lo
            self.watt = float(lo) if on else 0.0
            self.io.set_mv("heat", 0)
            self.io.set("heat", on)
            return
        self.watt = min(watt, hi)
        self.io.set_mv("heat", (self.watt - lo) / (hi - lo) * 10000)
        self.io.set("heat", True)

    @property
    def too_low(self) -> bool:
        """Below this angle the infrared cut-out does not see the wall of the pot."""
        a = self.angle
        return a is None or a < self.heat_min

    def heat_off(self) -> None:
        """The heat only. The supply of the whole head (heat_permit) belongs to power.py: without it the drum could
        neither turn nor tilt."""
        self.watt = 0.0
        self.io.set("heat", False)
        self.io.set_mv("heat", 0)

    # --- every scan -----------------------------------------------------------------------------------

    def watch(self) -> StopFault | None:
        now = self.clock.now()
        if self.watt or self.io.on("heat"):
            if not self.turning or self.too_low:
                self.heat_off()
            if now - self.heat_t > 3.0:                          # nobody controls the heat any more
                self.heat_off()
            self.cold_t = now
        elif self.io.get("heater_on") and min(now - self.cold_t, self.io.since("heater_on")) > self.c["heater_off_s"]:
            return StopFault("HEATER_STUCK")
        if self.pulse_end is not None and now >= self.pulse_end:
            self.tilt_off()
        slipped = self._slipped()
        if slipped:
            self.expected = self.step = None
            if self.m.mode != "stopped" or now - self.m.stopped_t < 3.0:        # later it is somebody who works at it
                self.m.store.put("angle_slipped", True)
            return StopFault("ANGLE_SLIPPED", angle=round(self.last_angle[1]))
        if slipped is None:
            return None
        if self.expected is None or self.tilting:
            return None
        a = self.angle
        if a is None:
            return None
        off = a - self.expected
        if abs(off) <= self.tol:
            return None
        # The drum has moved although nobody told it to.
        if self.m.loader.inside:
            s = self.io.sensors["incl"].history
            rate = 0.0
            if len(s) > 4 and s[-1][0] > s[-5][0]:
                rate = (s[-1][1] - s[-5][1]) / (s[-1][0] - s[-5][0])
            self.expected = None
            return StopFault("DRUM_OFF_LOAD", angle=round(a), fast=abs(rate) > 3.0)
        self.corrections = [t for t in self.corrections if now - t < 60.0] + [now]
        if len(self.corrections) > 5 or abs(off) > 12:
            self.expected = None
            return StopFault("DRUM_DRIFTS", angle=round(a))
        self._drive(-1 if off > 0 else 1)
        self.pulse_end = now + max(0.08, abs(off) / self.c["tilt_deg_s"] - 0.05)
        return None

    def _slipped(self) -> bool | None:
        """The angle has made one step that no motor and no falling drum can make: the sensor itself has moved. From then
        on its LOAD is not LOAD any more, and nothing else could tell (rule 11). None = a step, wait for the next values."""
        s = self.io.sensors["incl"]
        if s.value is None or self.last_angle and s.t <= self.last_angle[0]:
            return None if self.step else False
        old, self.last_angle = self.last_angle, (s.t, s.value)
        if self.tilting:
            self.motor_t = s.t
        if self.step:                                            # a drum that really moves goes on moving
            t, a = self.step
            if abs(s.value - a) > 1.0:
                self.step = None
                return False
            return True if s.t - t > 0.4 else None
        speed = self.c["slip_rest_deg_s"] if s.t - self.motor_t > 1.5 else 2.0 * self.c["tilt_deg_s"]
        if old is None or abs(s.value - old[1]) <= self.c["slip_deg"] + speed * (s.t - old[0]):
            return False
        self.step = (s.t, s.value)
        s.hurry(1.0)
        return None

    def stop(self) -> None:
        self.heat_off()
        self.tilt_off()
        self.stop_spin()
        self.expected = None
