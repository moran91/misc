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
        self.answers = 0                    # how often a drive has answered that should have no supply

    async def on(self) -> None:
        """Called only after a person has pressed Start."""
        m = self.m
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
        await m.dosing.wake()
        await until(self.clock, lambda: self.clock.now() - head_t > m.cfg.control["cook_head"]["boot_s"], 30.0)
        self.motors = True

    def off(self) -> None:
        """Everything that moves or heats loses its power. Safe to call at any time, any number of times."""
        m = self.m
        self.motors = False
        m.drum.stop()
        m.trough.off()
        m.wash.close()
        m.loader.stop(0)
        for p in m.dosing.pumps.values():
            if p.busy:
                p.stop(0)
        if m.wheel.busy:
            m.wheel.stop()
        self.io.set("heat_permit", False)
        self.io.set("motion_permit", False)
        for axis in m.loader.axes:
            axis.known = axis.busy = False
        m.dosing.lost_power()
        m.wheel.lost_power()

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
