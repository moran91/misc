"""One motor axis in mm or degrees, on top of a stepper drive."""

from .bus import ModbusError
from .devices import StepperDrive, StepperStatus
from .errors import StopFault
from .kernel import TICK, sleep, until


async def wake_drive(drive: StepperDrive, clock, timeout: float, label: str, blocked=None) -> StepperStatus:
    """Wait until the drive answers, tell it our settings (it may have forgotten them), clear old alarms, switch the
    motor on. blocked(): true while the drive cannot answer for a good reason; that time does not count."""
    end = clock.now() + timeout
    while True:
        try:
            drive.configure()
            if drive.read_status().fault:
                drive.clear_alarm()
            drive.enable()
            st = drive.read_status()
            if st.enabled and not st.fault:
                return st
        except ModbusError:
            pass
        await sleep(clock, 0.2)
        if blocked and blocked():
            end = clock.now() + timeout
        elif clock.now() > end:
            raise StopFault("DRIVE_SILENT", axis=label)


class Axis:
    """`home_at` is the axis coordinate at which the drive counts zero after homing."""

    def __init__(self, name: str, label: str, cfg: dict, drive: StepperDrive, clock, home_at: float, world_offset=0.0):
        self.name, self.label, self.drive, self.clock = name, label, drive, clock
        self.unit = cfg["unit_per_rev"]
        self.v, self.a = cfg["v"], cfg["a"]
        self.min, self.max = cfg.get("min"), cfg.get("max")
        self.home_at = home_at
        self.home_positive = cfg.get("home_dir") == "pos"
        self.world_offset = world_offset
        self.tol = 0.25
        self.pos: float | None = None                 # last reading
        self.status = StepperStatus()
        self.t = -1e9                                 # when it was read
        self.tried = -1e9
        self.known = False                            # does the drive know where it is?
        self.busy = False                             # a move is under way (as far as we know)
        self.target: float | None = None

    # world coordinates
    @property
    def world(self) -> float | None:
        return None if self.pos is None or not self.known else self.pos + self.world_offset

    @property
    def fresh(self) -> bool:
        return self.clock.now() - self.t < 0.6

    def poll(self, retries=0) -> bool:
        now = self.tried = self.clock.now()
        try:
            st = self.drive.read_status(retries)
            pos = self.home_at + self.drive.read_position(retries) * self.unit
        except ModbusError:
            return False
        self.status, self.pos, self.t = st, pos, now
        self._check_known()
        return True

    def _check_known(self) -> None:
        if not self.status.homed:
            self.known = False

    # --- waking up ------------------------------------------------------------------------------------

    async def wake(self, timeout: float) -> None:
        st = await wake_drive(self.drive, self.clock, timeout, self.label)
        self.busy = False
        self.known = st.homed
        self.poll(2)

    # --- moving ---------------------------------------------------------------------------------------

    cap = 1.0                                     # share of the full speed that is allowed at present (see Manual)

    def start(self, target: float, speed: float = 1.0) -> None:
        """Start a move and return. The caller has asked the guard before."""
        if self.min is not None and not self.min - 1e-6 <= target <= self.max + 1e-6:
            raise StopFault("BAD_TARGET", axis=self.label, value=round(target, 1))
        if not self.known:
            raise StopFault("POSITION_UNKNOWN", axis=self.label)
        speed = min(speed, self.cap)
        self.target, self.busy = target, True
        self._speed = speed
        self._send()
        d = abs(target - (self.pos if self.pos is not None else target))
        v, a = self.v * speed, self.a
        self.expected_s = d / v + v / a if d > v * v / a else 2 * (d / a) ** 0.5
        self.started = self.clock.now()

    def _send(self) -> None:
        try:
            self.drive.move_to((self.target - self.home_at) / self.unit, self.v * self._speed / self.unit * 60,
                               self.a / self.unit)
        except ModbusError:
            pass                              # `wait` notices that nothing moves and sends once more

    async def wait(self) -> None:
        """Until the axis stands at its target. Raises when the drive reports a fault or nothing happens."""
        try:
            await self._wait()
        except BaseException:                     # also when this activity is cancelled: never run on unattended
            if self.busy:
                self.stop(0)
            raise

    async def _wait(self) -> None:
        again = False
        idle_since = None
        while True:
            await TICK
            now = self.clock.now()
            if self.t >= self.started:
                st = self.status
                if st.fault:
                    self.busy = False
                    raise StopFault("AXIS_BLOCKED", axis=self.label, name=self.name, alarm=self._alarm())
                if abs(self.pos - self.target) <= self.tol and not st.running:
                    self.busy = False
                    return
                if not st.running:
                    idle_since = idle_since or now
                    if now - idle_since > 0.4:
                        if again:
                            self.busy = False
                            raise StopFault("AXIS_NOT_THERE", axis=self.label, name=self.name,
                                            off=round(self.pos - self.target, 1))
                        again, idle_since = True, None
                        self._send()                      # the start command got lost
                        self.started = now
                else:
                    idle_since = None
            if now - self.started > self.expected_s * 1.6 + 2.5:
                self.busy = False
                self.stop()
                raise StopFault("AXIS_BLOCKED", axis=self.label, name=self.name, alarm="too slow")

    async def creep(self, by: float, speed: float) -> None:
        """A few mm from wherever it stands, also when nobody knows where that is. Only for getting free after a stop."""
        while not self.poll(2):
            await sleep(self.clock, 0.2)
            if not self.fresh:
                raise StopFault("DRIVE_SILENT", axis=self.label)
        self.target, self.busy, self._speed = self.pos + by, True, speed
        self._send()
        self.expected_s = abs(by) / (self.v * speed) + 0.5
        self.started = self.clock.now()
        await self.wait()

    async def move(self, target: float, speed: float = 1.0) -> None:
        self.start(target, speed)
        await self.wait()

    def stop(self, retries=None) -> None:
        self.busy = False
        try:
            self.drive.quick_stop(retries)
        except ModbusError:
            pass

    def _alarm(self) -> str:
        try:
            return f"0x{self.drive.read_alarm():04X}"
        except ModbusError:
            return "?"

    # --- homing ---------------------------------------------------------------------------------------

    async def home(self, speed: float) -> None:
        rpm = self.v * speed / self.unit * 60
        self.known = False
        for attempt in range(5):
            try:
                self.drive.start_homing(self.home_positive, rpm, rpm / 5)
                break
            except ModbusError:
                await sleep(self.clock, 0.2)
        else:
            raise StopFault("DRIVE_SILENT", axis=self.label)
        t0 = self.clock.now()
        self.busy = True
        span = (self.max - self.min) if self.max is not None else 360.0
        limit = span / (self.v * speed) * 1.5 + 8.0
        try:
            while True:
                await TICK
                if self.t > t0 + 0.2:
                    if self.status.fault:
                        raise StopFault("AXIS_BLOCKED", axis=self.label, name=self.name, alarm=self._alarm())
                    if self.status.homed and not self.status.running:
                        self.known = True
                        return
                if self.clock.now() - t0 > limit:
                    self.stop()
                    raise StopFault("HOMING_FAILED", axis=self.label)
        finally:
            self.busy = False

    async def settle(self, timeout=1.0) -> bool:
        return await until(self.clock, lambda: not self.status.running and self.fresh, timeout)
