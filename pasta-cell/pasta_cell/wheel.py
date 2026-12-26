"""The bowl wheel: five pockets, the pour point with the bowl scale (station 0) and the hand-off window (station 1).

What makes it difficult is the flap in front of the window: unlocked, it cuts the wheel's motor power (rule 6), and a drive
without a separate logic supply then forgets its position. So whenever the flap was unlocked the wheel looks for its home mark
again before anything is poured, and it finds out what the person did by weighing: there is no other sensor for bowls.
"""

from .axis import wake_drive
from .bus import ModbusError
from .devices import StepperDrive, StepperStatus
from .errors import StopFault
from .kernel import TICK, sleep

POUR, WINDOW = 0, 1


class _Interrupted(Exception):
    """The flap was opened, or the drive lost its memory."""


class Wheel:
    cap = 1.0                             # like Axis.cap

    def __init__(self, m, buses):
        cfg = m.cfg
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = c = cfg.machine["axes"]["wheel"]
        w = cfg.machine["wheel"]
        self.n, self.step = w["stations"], w["station_deg"]
        self.bowl_min, self.bowl_max = w["bowl_g"]
        self.b = cfg.control["bowl"]
        self.shared_supply = cfg.control["wheel_supply"] == "shared"
        d = cfg.control["devices"]["axes"]
        self.drive = StepperDrive("wheel", buses[c["bus"]], c["addr"], cfg.maps[d["per_axis"].get("wheel", d["map"])])
        self.unit = c["unit_per_rev"]
        self.pos = 0.0                    # deg, as the drive counts
        self.status = StepperStatus()
        self.t = self.tried = -1e9
        self.zero: float | None = None    # drive angle at which pocket 0 stands at the pour point; None = lost
        self.last_angle = None            # where the wheel stood when it got lost
        self.awake = False
        self.busy = False
        self.moved_t = 0.0
        self.empty = None                 # reading of the empty bowl scale, taken between two pockets on the last turn
        self.weighed = None               # (pocket, scale reading) of the empty bowl standing at the pour point
        # Pockets somebody may have changed since they were last weighed. After a start of the program: all of them.
        self.doubt: set[int] = set(range(self.n))
        self.window_since = 0.0           # when the pocket in the window arrived there

    # --- pockets: none, bowl (one empty bowl), double, dish, waste ("do not serve"), unknown --------------

    def pocket(self, i: int) -> dict:
        return self.m.store[f"pocket:{i % self.n}"] or {"s": "unknown"}

    def set_pocket(self, i: int, state: str, **info) -> None:
        self.m.store.put(f"pocket:{i % self.n}", {"s": state, "t": round(self.clock.wall(), 1), **info})

    def pocket_at(self, station: int) -> int | None:
        """Which pocket stands at this station (None while turning or lost)."""
        if self.zero is None or self.busy:
            return None
        k = station - (self.pos - self.zero) / self.step
        return round(k) % self.n if abs(k - round(k)) < 0.12 else None

    @property
    def bowl_ready(self) -> bool:
        """An empty bowl stands at the pour point and has been weighed since the wheel last moved (rule 2)."""
        return self.weighed is not None and not self.busy and self.pocket_at(POUR) == self.weighed[0]

    @property
    def bowls(self) -> int:
        return sum(self.pocket(i)["s"] == "bowl" for i in range(self.n))

    @property
    def shown(self) -> int | None:
        """The pocket standing in the window. Remembered over a restart; stays valid while the flap is open."""
        return self.m.store["window"]

    @shown.setter
    def shown(self, pocket) -> None:
        self.m.store.put("window", pocket)

    @property
    def waiting(self) -> bool:
        """Something for a person stands in the window."""
        return self.shown is not None and self.pocket(self.shown)["s"] in ("dish", "waste")

    # --- every scan -----------------------------------------------------------------------------------

    def poll(self) -> bool:
        self.tried = self.clock.now()
        try:
            st = self.drive.read_status(0)
            p = self.drive.read_position(0) * self.unit
        except ModbusError:
            return False
        self.status, self.pos, self.t = st, p, self.tried
        if self.zero is not None:
            self.last_angle = (p - self.zero) % 360.0
        return True

    def watch(self) -> None:
        if not self.m.flap.locked:        # which bowls are in doubt says flap.py
            self.weighed = None
            if self.busy:
                self.stop()
            if self.shared_supply:
                self.awake, self.zero = False, None
        if self.busy:
            self.io.sensors["bowl"].hurry(0.3)

    def stop(self) -> None:
        self.busy = False
        try:
            self.drive.quick_stop(0)
        except ModbusError:
            pass

    def lost_power(self) -> None:
        self.awake = self.busy = False
        self.zero = self.weighed = None

    # --- turning --------------------------------------------------------------------------------------

    async def _wake(self) -> None:
        await wake_drive(self.drive, self.clock, self.m.cfg.control["timing"]["drive_boot_s"], "bowl wheel",
                         lambda: not self.m.flap.locked)
        t = self.clock.now()
        while not self.poll():
            await TICK
            if self.clock.now() - t > 2.0:
                raise StopFault("DRIVE_SILENT", axis="bowl wheel")
        self.awake = True

    async def _check_memory(self) -> None:
        """A drive that was without supply for a moment nobody saw has forgotten its settings: it would turn too far and too fast."""
        for _ in range(8):
            try:
                if self.drive.read("pulses_per_rev") == self.drive.ppr:
                    return
                self.lost_power()
                self.m.log("the wheel drive had lost its settings")
                raise _Interrupted
            except ModbusError:
                await TICK
        raise StopFault("DEVICE_LOST", device="bowl wheel drive")

    async def _turn(self, target: float, speed: float, look=None) -> None:
        """One absolute move in drive degrees, or until look() is true. Raises _Interrupted when the flap opens."""
        await self._check_memory()
        self.m.guard.wheel()
        speed = min(speed, self.cap)
        self.weighed = self.shown = None
        self.busy = True
        self.empty = None
        v, a = self.c["v"] * speed, self.c["a"]
        limit = abs(target - self.pos) / v * 1.6 + v / a + 3.0
        first = self.clock.now()
        idle, sent = None, 1
        self._send(target, v, a)
        try:
            while True:
                await TICK
                now = self.moved_t = self.clock.now()
                if not self.m.flap.locked or not self.awake:
                    raise _Interrupted
                if self.t < self.started:
                    if now - self.t > 1.5:
                        raise StopFault("DEVICE_LOST", device="bowl wheel drive")
                    continue
                if self.status.fault:
                    raise StopFault("WHEEL_BLOCKED")
                if look and look():
                    self._stop_now()
                    return
                if self.status.running:
                    idle = None
                elif abs(self.pos - target) < 0.8:
                    return
                else:
                    idle = idle or now
                    if now - idle > 0.4:
                        if sent > 2:
                            raise StopFault("WHEEL_BLOCKED")
                        sent, idle = sent + 1, None
                        self._send(target, v, a)
                if now - first > limit + 3 * sent:
                    raise StopFault("WHEEL_BLOCKED")
        except BaseException:
            self.stop()
            raise
        finally:
            self.busy = False

    def _send(self, target, v, a) -> None:
        self.started = self.clock.now()
        try:
            self.drive.move_to(target / self.unit, v / self.unit * 60, a / self.unit)
        except ModbusError:
            pass                                    # _turn notices that nothing happens and sends again

    def _stop_now(self) -> None:
        for _ in range(3):
            try:
                self.drive.quick_stop()
                return
            except ModbusError:
                pass

    async def home(self) -> None:
        """Turn until the home mark has passed the switch and take its middle as zero."""
        self.zero = None
        tries = 0
        while tries < 3:
            await self.m.flap.lock(drum=self.m.trough.place != "wash")
            try:
                if not self.awake:
                    await self._wake()
                if self.last_angle is not None and not tries:         # hurry to just before the mark
                    ahead = (360.0 - self.last_angle - 25.0) % 360.0
                    self.last_angle = None
                    if ahead > 30:
                        await self._turn(self.pos + ahead, 1.0)
                if self.io.get("wheel_home"):
                    await self._turn(self.pos - 15.0, 0.5)
                if await self._seek(0.5 if not tries else 0.2):
                    return
                tries += 1
            except _Interrupted:
                continue
        raise StopFault("WHEEL_HOME")

    async def _seek(self, speed) -> bool:
        edges = []
        last = [self.io.get("wheel_home")]
        v = self.c["v"] * min(speed, self.cap)
        module = self.io.in_wire["wheel_home"][0]

        def look():
            now = self.io.get("wheel_home")
            if now != last[0]:
                last[0] = now
                edges.append(self.pos - v * (self.t - self.io.read_t[module]))      # where it was when the input was read
            return len(edges) >= 2

        await self._turn(self.pos + 390.0, speed, look)
        await self._still(0.3)
        if len(edges) < 2 or not 1.0 < edges[1] - edges[0] < 14.0:
            return False
        self.zero = sum(edges) / 2 - v * self.m.scan_s / 2
        return True

    async def _still(self, seconds: float) -> None:
        """Let the wheel come to rest and read its position once more."""
        await sleep(self.clock, seconds)
        t = begin = self.clock.now()
        while self.t < t:
            await TICK
            if not self.m.flap.locked or not self.awake:
                raise _Interrupted
            if self.clock.now() - begin > 2.0:
                raise StopFault("DEVICE_LOST", device="bowl wheel drive")

    async def _turn_weighing(self, target: float) -> None:
        """Like _turn, but stand still once between two pockets and read the empty scale. That makes the weights
        independent of zero drift."""
        way = 1 if target > self.pos else -1
        empty = None
        if abs(target - self.pos) > 0.75 * self.step:
            await self._turn(target - way * self.step / 2, 1.0)
            empty = await self.m.scales.steady("bowl", since=self.moved_t)
            if not self.m.flap.locked or self.zero is None or not self.awake or self.io.since("flap_locked") < 1.0:
                raise _Interrupted
        await self._turn(target, 1.0)
        self.empty = empty

    async def go(self, pocket: int, station: int, weigh: bool = False) -> None:
        """Bring a pocket to a station by the shorter way. Locks the flap first, looks for home when lost.
        weigh: what stands at the pour point afterwards is to be weighed with judge()."""
        off = 0
        while True:
            await self.m.flap.lock(drum=self.m.trough.place != "wash")
            if self.zero is None or not self.awake:
                await self.home()
            want = self.zero + (station - pocket) * self.step
            turn = self.step * self.n
            want += round((self.pos - want) / turn) * turn
            if abs(self.pos - want) > 0.8:
                try:
                    await (self._turn_weighing(want) if weigh else self._turn(want, 1.0))
                except _Interrupted:
                    self.m.log("the wheel was interrupted, it starts again")
                    continue
            if (pocket - station) % self.n == 0:                     # pocket 0 at the pour point: the mark must be there
                await sleep(self.clock, 0.15)
                if not self.io.get("wheel_home") and self.m.flap.locked:
                    off += 1
                    if off > 2:
                        raise StopFault("WHEEL_HOME")
                    self.m.log("the wheel is not where it should be, looking for the mark again")
                    self.zero = None
                    continue
            self.shown, self.window_since = self.pocket_at(WINDOW), self.clock.now()
            return

    # --- weighing bowls -------------------------------------------------------------------------------

    async def judge(self) -> str:
        """Weigh what stands at the pour point after go(..., weigh=True)."""
        i = self.pocket_at(POUR)
        if i is None or self.empty is None:
            return "unknown"
        empty = self.empty
        total = await self.m.scales.steady("bowl", since=self.moved_t)
        if self.pocket_at(POUR) != i:                                # the flap was opened meanwhile
            return "unknown"
        g = total - empty
        old = self.pocket(i)["s"]
        known = self.m.store["bowl_typical"]
        typical = known or (g if self.bowl_min < g < self.bowl_max else self.b["nominal_g"])
        if g < 8:
            state = "none"
        elif g < max(self.bowl_min, 0.88 * typical):
            state = "askew"                                          # too light: half on the scale, or something else
        elif old in ("dish", "waste") and (i not in self.doubt or g > typical + self.b["clean_within_g"]):
            state = old                                              # poured into, even if it is almost empty
        elif g <= min(self.bowl_max, typical * self.b["double_factor"]):
            state = "bowl"
        elif g < 100:
            state = "double"
        else:
            state = old if old in ("dish", "waste") else "waste"
        if state == "bowl":
            self.weighed = (i, total)
            self.m.store.put("bowl_typical", round(typical + 0.1 * (g - typical), 2))
        if state != old and state != "askew":
            self.set_pocket(i, state, **({"why": "FOUND_ON_WHEEL"} if state == "waste" else {}))
        self.doubt.discard(i)
        self.m.log(f"pocket {i + 1}: {g:.0f} g, {state}", quiet=True)
        return state

    async def inspect(self, pocket: int) -> str:
        """Bring a pocket to the pour point and find out what is in it."""
        pocket %= self.n
        expected = self.pocket(pocket)["s"]
        odd = 0
        for _ in range(6):
            if self.pocket_at(POUR) in (pocket, None):               # start from its neighbour
                await self.go(pocket + 1, POUR)
            await self.go(pocket, POUR, weigh=True)
            state = await self.judge()
            if state == "unknown":
                continue
            if state == "askew" or state == "none" and expected == "bowl":
                odd += 1
                if odd == 1:                                         # is the wheel where it believes to be?
                    self.zero = None
                    continue
                if state == "askew":
                    state = "double"                                 # not one normal bowl; never poured into
                    self.set_pocket(pocket, state)
            return state
        raise StopFault("SCALE_RESTLESS", scale="bowl scale")

    async def fetch_bowl(self) -> bool:
        """An empty, weighed bowl at the pour point. False when there is none on the wheel.
        Must not be called while something waits in the window."""
        if self.bowl_ready:
            return True
        here = self.pocket_at(POUR) or 0
        order = [(here - k) % self.n for k in range(self.n)]
        order.sort(key=lambda i: {"bowl": 0, "unknown": 1, "none": 2, "double": 3}.get(self.pocket(i)["s"], 9))
        for i in order:
            if self.pocket(i)["s"] not in ("dish", "waste") and await self.inspect(i) == "bowl":
                return True
        return False
