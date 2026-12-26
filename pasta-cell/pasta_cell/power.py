"""Power for everything that moves or heats: permit relays, safety chain, waking the drives, sticking contactors."""

from .bus import ModbusError
from .errors import StopFault
from .kernel import TICK, sleep, until


class Lock:
    """For a part that two activities want to use. Owners give it back in a `finally`."""

    def __init__(self, clock):
        self.clock = clock
        self.owner = None
        self.since = 0.0

    def free(self) -> bool:
        return self.owner is None

    def grab(self, who: str) -> None:
        assert self.owner is None
        self.owner, self.since = who, self.clock.now()

    def give(self, who: str) -> None:
        if self.owner == who:
            self.owner = None


class Power:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.motors = False                 # contactors closed and drives awake
        self.off_t = m.clock.now()          # since when the 24 V branch should be dead
        self.asked_t = -1e9
        # A stop: first the drives brake, then their supply goes. `braking_t`: since when they brake, `cut_t`: since when the
        # contactors K3 and K4 have been ordered open, `stood`: all drives had reported standstill before.
        self.braking_t: float | None = None
        self.cut_t: float | None = None
        self.stood = self.wheel_on = self.pumped = False
        self.track: dict = {}               # axis -> [(time, position)] while it brakes
        self.answers = 0                    # how often a drive has answered that should have no supply

    async def on(self) -> None:
        """Called only after a person has pressed Start."""
        m = self.m
        self.braking_t = self.cut_t = None
        self.stood = False
        self.io.set("motion_permit", True)
        self.io.set("heat_permit", True)                   # K1/K2: supply of the whole cook head
        if not await until(self.clock, lambda: self.io.get("safety_ok"), 2.0):
            raise StopFault("CHAIN_OPEN")
        head_t = self.clock.now()
        await sleep(self.clock, 0.3)
        boot = m.cfg.control["timing"]["drive_boot_s"]
        for axis in m.loader.axes:
            await axis.wake(boot)
            await TICK
        await m.jug.wake()
        await until(self.clock, lambda: self.clock.now() - head_t > m.cfg.control["cook_head"]["boot_s"], 30.0)
        self.motors = True

    def off(self) -> None:
        """Everything that moves or heats is stopped: heat, pumps and relays at once, the axes brake and lose their power a moment
        later (see scan). Safe to call at any time, any number of times."""
        m = self.m
        if self.motors or self.io.on("motion_permit"):
            self.braking_t, self.cut_t, self.stood = self.clock.now(), None, False
            self.wheel_on = m.wheel.awake and m.flap.locked
            self.track = {}
            self.pumped = any(p.busy or self.clock.now() - p.ran_t < 1.0 for p in m.jug.pumps.values())
            # The pumps are not asked whether they stand: after them the doors wait the full time.
        self.motors = False
        m.drum.stop()
        m.trough.off()
        m.wash.close()
        m.lids.off()
        m.bath.off()
        m.loader.stop(0)
        for p in m.jug.pumps.values():
            if p.busy:
                p.stop(0)
        if m.wheel.busy:
            m.wheel.stop()
        self.io.set("heat_permit", False)
        for axis in m.loader.axes:
            axis.known = axis.busy = False
        m.jug.lost_power()
        m.wheel.lost_power()

    # Without its supply the loader is not braked by anything (X and Y have no brake) and would run on for one or two seconds.

    def scan(self) -> None:
        """Every scan while the machine is stopped: watch the drives brake, then cut their supply."""
        now = self.clock.now()
        if self.motors or self.m.task is not None:
            return
        if self.braking_t is None:
            self.io.set("motion_permit", False)
            if self.cut_t is None or "motion_permit" in self.io.unsure:
                self.cut_t = now
            return
        self.stood = self._all_stand()
        if not self.stood and now - self.braking_t >= self.m.cfg.control["stop"]["brake_s"]:
            self._who_does_not_brake()
        if self.stood or now - self.braking_t >= self.m.cfg.control["stop"]["brake_s"]:
            self.braking_t, self.cut_t = None, now
            self.io.set("motion_permit", False)

    def _all_stand(self) -> bool:
        """Ask every drive. One that still runs gets its stop command again; one that does not answer counts as moving."""
        still, now = True, self.clock.now()
        for a in (*self.m.loader.axes, self.m.wheel):
            try:
                if a.drive.read_status(0).running:
                    still = False
                    a.drive.quick_stop(0)
                    self.track.setdefault(a, []).append((now, a.drive.read_position(0) * a.unit))
            except ModbusError:
                still = still and a is self.m.wheel and not self.wheel_on      # an unlocked window takes its supply away
        return still

    def _who_does_not_brake(self) -> None:
        """Still fast at the end of the time for braking: the quick stop of this drive does not work. Nobody would notice
        that before the day when it matters, so the next Start says it (see Recovery)."""
        for a, seen in self.track.items():
            if len(seen) > 1 and seen[-1][0] > seen[-2][0]:
                v = abs(seen[-1][1] - seen[-2][1]) / (seen[-1][0] - seen[-2][0])
                if v > 0.25 * a.v:
                    self.m.log(f"{a.label} does not brake: still {v:.0f} mm/s at the end of the stop")
                    self.m.store.put("no_brake", a.label)

    @property
    def at_rest(self) -> bool:
        """May a door be unlocked? Only when nothing can move any more. A timer in the hardware watches over the same time."""
        if self.motors or self.braking_t is not None or self.cut_t is None or self.io.on("motion_permit") \
                or "motion_permit" in self.io.unsure:
            return False
        return self.stood and not self.pumped or self.clock.now() - self.cut_t >= self.m.cfg.control["stop"]["unlock_s"]

    def watch_contactor(self) -> bool:
        """While the machine is stopped: the tilt drive sits on the 24 V branch and has no other supply. If it still
        answers, contactor K5 sticks, and the emergency stop would not stop everything any more. True = it sticks.
        (K3 and K4 are in series: that one of them sticks can only be seen by the safety relay itself.)"""
        now, io = self.clock.now(), self.io
        if self.m.cfg.control["drive_logic_supply"] != "shared":
            return False
        dark = not io.get("safety_ok") or io.fitted_relay("motion_permit") and not io.on("motion_permit")
        if self.motors or self.m.task is not None or not dark or now - io.read_t["relay_a"] > 0.6:
            self.off_t, self.answers = now, 0
            return False
        if now - self.off_t < 4.0 or now - self.asked_t < 3.0:
            return self.answers >= 3
        self.asked_t = now
        try:
            self.m.loader.tilt.drive.read_status(0)
            self.answers += 1
        except ModbusError:
            self.answers = 0
        return self.answers >= 3
