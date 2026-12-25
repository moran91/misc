"""Sauce pumps.

Book-keeping per pump is one number, the `gap`: how many grams of air stand between the nozzle and the liquid.
    after a dose      the pump turns back by suck_back_g so that nothing drips: gap = suck_back_g
    next dose of d    turn forward by gap + d: exactly d leaves the nozzle
    unknown           after a power cut: look for the liquid with the tube sensor (prime)
    in the cold       after a long break the line is pumped back into the chilled container: gap = whole line

The tube sensor ("liquid present") sits a little before the nozzle. Without it (tube_sensor: null) priming relies on
the volume of the line and an empty container shows up only in the weight of the finished dish.
"""

from .axis import wake_drive
from .bus import ModbusError
from .devices import StepperDrive, StepperStatus
from .errors import DishFault, StopFault
from .kernel import TICK, gather, sleep


class Pump:
    A = 8.0                                     # rev/s2

    def __init__(self, m, name, cfg, drive):
        self.m, self.name, self.cfg, self.drive = m, name, cfg, drive
        self.io, self.clock = m.io, m.clock
        self.suck_back = cfg["suck_back_g"]
        self.line = cfg["line_g"]
        ts = m.cfg.control.get("tube_sensor")
        self.sensor_no = ts["input"] if ts else None
        self.depth = self.suck_back * ts["depth_factor"] if ts else None
        self.pos = 0.0
        self.status = StepperStatus()
        self.wet: bool | None = None
        self.t = self.tried = -1e9
        self.awake = self.busy = False
        self.turned = 0.0                       # revolutions since the last start
        self.fill = 0.0                         # grams of these that only filled the gap

    @property
    def label(self) -> str:
        return self.name.replace("_", " ")

    @property
    def g_per_rev(self) -> float:
        """Calibrated value from the journal, otherwise the one from machine.yaml."""
        return self.m.store.get("cal:" + self.name, self.cfg["g_per_rev"])

    @property
    def gap(self) -> float | None:
        return (self.m.store["line:" + self.name] or {}).get("gap")

    def set_gap(self, gap: float | None) -> None:
        self.m.store.put("line:" + self.name, {"gap": None if gap is None else round(gap, 2),
                                               "t": round(self.clock.wall(), 1)})

    def poll(self) -> bool:
        self.tried = self.clock.now()
        try:
            st = self.drive.read_status(0)
            p = self.drive.read_position(0)
            wet = self.drive.read_input(self.sensor_no, 0) if self.sensor_no else None
        except ModbusError:
            return False
        self.status, self.pos, self.wet, self.t = st, p, wet, self.tried
        return True

    async def fresh(self) -> None:
        """Wait for a reading that was taken after now."""
        t = self.clock.now()
        self.busy = True
        try:
            while self.t < t:
                await TICK
                if self.clock.now() - t > 2.0:
                    raise StopFault("DEVICE_LOST", device=self.label + " pump")
        finally:
            self.busy = False

    async def wake(self) -> None:
        await wake_drive(self.drive, self.clock, self.m.cfg.control["timing"]["drive_boot_s"], self.label + " pump")
        self.awake = True

    async def check_memory(self) -> None:
        """A drive that restarted by itself has forgotten its settings: then nothing about the line is certain."""
        for _ in range(8):
            try:
                ok = self.drive.read("pulses_per_rev") == self.drive.ppr
                fault = self.drive.read_status().fault
                break
            except ModbusError:
                await TICK
        else:
            raise StopFault("DEVICE_LOST", device=self.label + " pump")
        if fault:
            await self.wake()
        if not ok:
            self.m.log(f"{self.label} pump drive has restarted, line has to be primed again")
            self.set_gap(None)
            await self.wake()

    async def turn(self, grams: float, share: float = 1.0, look=None) -> float:
        """Pump `grams` forward (negative: back), or until look() is true. Returns the grams really turned."""
        self.m.guard.pump()
        await self.fresh()
        start = self.pos
        target = start + grams / self.g_per_rev
        rpm = self.cfg["rpm"] * share
        limit = abs(target - start) / (rpm / 60) * 1.5 + 4.0
        self.busy = True
        first = began = self.clock.now()
        idle, sent = None, 1
        self._send(target, rpm)
        try:
            while True:
                await TICK
                now = self.clock.now()
                self.m.guard.motion()
                if self.t < began:
                    if now - max(self.t, began) > 2.5:
                        raise StopFault("DEVICE_LOST", device=self.label + " pump")
                    continue
                self.turned = self.pos - start
                if self.status.fault:
                    raise self._blocked()
                if look and look():
                    self.stop(None)
                    await self.fresh()
                    self.turned = self.pos - start
                    break
                if self.status.running:
                    idle = None
                elif abs(self.pos - target) < 0.02:
                    break
                else:
                    idle = idle or now
                    if now - idle > 0.8:
                        if sent > 2:
                            raise self._blocked()
                        sent, idle, began = sent + 1, None, now
                        self._send(target, rpm)
                if now - first > limit:
                    raise self._blocked()
        except BaseException:
            self.stop(0)
            raise
        finally:
            self.busy = False
        return self.turned * self.g_per_rev

    def _blocked(self) -> DishFault:
        return DishFault("PUMP_BLOCKED", liquid=self.name, label=self.label)

    def _send(self, target, rpm) -> None:
        try:
            self.drive.move_to(target, rpm, self.A)
        except ModbusError:
            pass

    def stop(self, retries=0) -> None:
        for _ in range(1 if retries == 0 else 3):
            try:
                self.drive.quick_stop(retries)
                return
            except ModbusError:
                pass

    # --- what the line needs --------------------------------------------------------------------------

    async def prime(self) -> None:
        """Bring the liquid to a known place just behind the nozzle. Nothing leaves the nozzle."""
        gap = self.gap
        if gap is not None and gap <= self.suck_back * 1.05:
            return
        slow = self.m.cfg.control["dose"]["prime_slow"]
        if self.sensor_no is None:
            if gap is None:
                await self.turn(-1.15 * self.line)
                gap = self.line
            self.set_gap(None)
            await self.turn(gap - self.suck_back)
            self.set_gap(self.suck_back)
            return
        await self.fresh()
        self.set_gap(None)
        if self.wet:                                                  # too far forward: back until the sensor is dry
            await self.turn(-3 * self.depth, slow, lambda: self.wet is False)
            await self.fresh()
            if self.wet:
                raise DishFault("TUBE_SENSOR", liquid=self.name, label=self.label)
        elif gap is not None and gap > 3 * self.depth:                # hurry the known part of the way
            await self.turn(gap - 2.5 * self.depth, 1.0, lambda: bool(self.wet))
        if not self.wet:
            await self.turn(1.35 * self.line, slow * 1.5, lambda: bool(self.wet))
            if not self.wet:
                raise DishFault("SAUCE_EMPTY", liquid=self.name, label=self.label)
            await self.turn(-1.5 * self.depth, slow, lambda: self.wet is False)     # same direction every time
        self.set_gap(self.depth)
        await self.turn(self.depth - self.suck_back, slow)
        self.set_gap(self.suck_back)

    async def dose(self, grams: float) -> float:
        """Pump `grams` into the drum. Returns what really left the nozzle."""
        await self.check_memory()
        await self.prime()
        gap = self.gap
        self.set_gap(None)
        dry = [0]

        def air():
            if self.sensor_no is None or self.turned * self.g_per_rev < gap * 0.5:
                return False
            dry[0] = dry[0] + 1 if self.wet is False else 0
            return dry[0] >= 2

        self.fill, self.turned = gap, 0.0
        got = await self.turn(gap + grams, 1.0, air)
        if dry[0] >= 2:
            # The rest between sensor and nozzle is not pumped out: what is missing would only be guessed.
            raise DishFault("SAUCE_EMPTY", liquid=self.name, label=self.label, got=round(max(0.0, got - gap), 1))
        await self.turn(-self.suck_back)
        self.set_gap(self.suck_back)
        return got - gap

    async def to_cold(self) -> None:
        """Pump the contents of the line back into the chilled container."""
        gap = self.gap
        if gap is not None and gap >= self.line:
            return
        await self.check_memory()
        self.set_gap(None)
        await self.turn(-1.05 * self.line)
        self.set_gap(self.line)


class Dosing:
    def __init__(self, m, buses):
        cfg = m.cfg
        d = cfg.control["devices"]["pumps"]
        self.m = m
        self.pumps = {n: Pump(m, n, p, StepperDrive(n, buses[d["bus"]], p["addr"], cfg.maps[d["map"]]))
                      for n, p in cfg.machine["pumps"].items()}
        self.last_used = m.clock.now()
        self.active: set = set()
        self.given: dict = {}

    async def wake(self) -> None:
        for p in self.pumps.values():
            await p.wake()
            await TICK
            p.set_gap(None if p.gap is None or p.gap < p.line else p.gap)      # a line in the cold stays there

    def lost_power(self) -> None:
        for p in self.pumps.values():
            p.awake = p.busy = False

    @property
    def flowing(self) -> float:
        """Grams that have left the nozzles since the present doses began."""
        return sum(self.given.values()) + sum(max(0.0, self.pumps[n].turned * self.pumps[n].g_per_rev - self.pumps[n].fill)
                                              for n in self.active)

    async def dose(self, wanted: dict) -> dict:
        """Several liquids at the same time. Returns what was given. The caller has journaled the intention."""
        self.last_used = self.m.clock.now()
        self.active, self.given = set(), {}

        async def one(n):
            p = self.pumps[n]
            p.fill, p.turned = 1e9, 0.0                     # nothing counts until priming is over
            self.active.add(n)
            g = await p.dose(wanted[n])
            self.active.discard(n)
            self.given[n] = round(g, 2)

        await gather(*(one(n) for n in wanted))
        out = dict(self.given)
        for n, g in out.items():
            if abs(g - wanted[n]) > max(0.5, wanted[n] * self.m.cfg.control["dose"]["tol_pct"] / 100):
                raise self.pumps[n]._blocked()
        self.last_used = self.m.clock.now()
        return out

    async def all_to_cold(self) -> None:
        async def one(p, wait):
            await sleep(self.m.clock, wait)
            await p.to_cold()
        await gather(*(one(p, i * 0.3) for i, p in enumerate(self.pumps.values())))

    @property
    def lines_warm(self) -> bool:
        return any(p.gap is None or p.gap < p.line for p in self.pumps.values())
