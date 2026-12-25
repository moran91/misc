"""The loader: X, Y, Z, cup tilt and cup tool. Picks, weighs, tips and returns cups."""

from .axis import Axis
from .bus import ModbusError
from .devices import StepperDrive
from .errors import CupFault, StopFault
from .kernel import TICK, gather, sleep
from .planner import Geometry, plan


class Loader:
    def __init__(self, m, buses):
        cfg = m.cfg
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = cfg.control["loader"]
        self.pour = cfg.machine["pour"]
        self.geo = Geometry.from_config(cfg)
        labels = {"x": "left-right", "y": "front-back", "z": "up-down", "tilt": "cup tilt"}
        d = cfg.control["devices"]["axes"]

        def axis(name):
            a = cfg.machine["axes"][name]
            home = a["max"] if a["home_dir"] == "pos" else a["min"]
            drive = StepperDrive(name, buses[a["bus"]], a["addr"], cfg.maps[d["per_axis"].get(name, d["map"])])
            return Axis(name, labels[name], a, drive, m.clock, home, a["world_offset"])

        self.x, self.y, self.z, self.tilt = (axis(n) for n in ("x", "y", "z", "tilt"))
        g = cfg.control["devices"]["grip"]
        gcfg = {"unit_per_rev": self.c["grip_unit_per_rev"], "v": self.c["grip_v"], "a": self.c["grip_a"],
                "min": self.c["shut_mm"], "max": self.c["open_mm"], "home_dir": "pos"}
        self.grip = Axis("grip", "cup tool", gcfg, StepperDrive("grip", buses[g["bus"]], g["addr"], cfg.maps[g["map"]]),
                         m.clock, self.c["open_mm"])
        self.grip.tol = 0.1
        self.axes = [self.x, self.y, self.z, self.tilt, self.grip]
        self.brake_open = False
        self.zero = 0.0                     # wrist scale reading with the empty tool
        self.carrying = False               # a cup hangs in the tool (weight has confirmed it)
        self.light = 0                      # readings in a row that say the cup is gone
        self.moved_t = 0.0

    # --- where is it ----------------------------------------------------------------------------------

    @property
    def known(self) -> bool:
        return all(a.known for a in (self.x, self.y, self.z, self.tilt))

    @property
    def here(self) -> tuple:
        return self.x.world, self.y.world, self.z.world

    @property
    def surely_outside(self) -> bool:
        """True only when we know for certain that the loader is not above the cook head and not on its way there."""
        x = self.x
        if not x.known or x.world is None or not x.fresh:
            return False
        if x.busy and x.target is not None and x.target + x.world_offset > self.geo.zone_x:
            return False
        return x.world <= self.geo.zone_x

    @property
    def inside(self) -> bool:
        return not self.surely_outside

    @property
    def moving(self) -> bool:
        return any(a.busy for a in self.axes)

    # --- single moves, each one asked for at the guard ------------------------------------------------

    def set_brake(self, open_: bool) -> None:
        self.brake_open = open_
        self.io.set("brake_release", open_)

    async def ready_z(self) -> None:
        """The motor must hold before the brake lets go."""
        if self.brake_open:
            return
        if not self.z.status.enabled or self.z.status.fault:
            raise StopFault("DRIVE_SILENT", axis=self.z.label)
        self.set_brake(True)
        await sleep(self.clock, 0.25)

    async def z_to(self, z: float, speed: float = 1.0) -> None:
        self.m.guard.loader_z(z)
        await self.ready_z()
        await self.z.move(z - self.z.world_offset, speed)
        self.moved_t = self.clock.now()

    async def xy_to(self, x: float, y: float, speed: float = 1.0) -> None:
        self.m.guard.loader_xy(x, y)
        entering = x > self.geo.zone_x
        if entering and not self.m.store["zone"]:
            self.m.store.put("zone", True)
        self.x.start(x - self.x.world_offset, speed)
        self.y.start(y - self.y.world_offset, speed)
        await gather(self.x.wait(), self.y.wait())
        self.moved_t = self.clock.now()
        if not entering and self.m.store["zone"]:
            self.m.store.put("zone", False)

    async def tilt_to(self, deg: float, speed: float = 1.0) -> None:
        self.m.guard.cup_tilt(deg)
        await self.tilt.move(deg, speed)
        self.moved_t = self.clock.now()

    async def go(self, x: float, y: float, z: float) -> None:
        for step in plan(self.geo, self.here, (x, y, z)):
            if step[0] == "z":
                await self.z_to(step[1])
            else:
                await self.xy_to(step[1], step[2])

    async def to_slot(self, slot: str) -> None:
        x, y = self.geo.slots[slot]
        await self.go(x, y, self.geo.hover_z)

    async def to_gate(self) -> None:
        await self.go(self.geo.gate_x, self.geo.pour_y, self.geo.travel_z)

    def stop(self, retries=0) -> None:
        for a in self.axes:
            if a.busy:
                a.stop(retries)
        self.set_brake(False)

    # --- cup tool -------------------------------------------------------------------------------------

    async def open_tool(self) -> None:
        self.m.guard.tool_open()
        if self.grip.known:
            await self.grip.move(self.c["open_mm"])
        else:                                     # after a power loss with a cup in the tool: fully open is its home position
            await self.grip.home(0.5)

    async def close_tool(self) -> float:
        """Close until something stops the paddles. Returns the opening per side at which that happened."""
        g = self.grip
        if not g.known:
            raise StopFault("POSITION_UNKNOWN", axis=g.label)
        begin = g.pos
        self._current(self.c["close_current_a"])
        g.start(self.c["shut_mm"])
        last, since, t_seen = None, self.clock.now(), self.clock.now()
        sent, end = 1, self.clock.now() + 6.0
        while True:
            await TICK
            now = self.clock.now()
            if g.t > t_seen:
                t_seen = g.t
                if g.status.fault:                       # pushed too hard: expected with some drives
                    try:
                        g.drive.clear_alarm()
                        g.drive.enable()
                    except ModbusError:
                        pass
                    break
                if last is None or abs(g.pos - last) > 0.03:
                    last, since = g.pos, now
                elif now - since > 0.3:
                    if abs(g.pos - begin) > 0.5:
                        break
                    if sent >= 3:
                        raise StopFault("AXIS_BLOCKED", axis=g.label, name="grip", alarm="does not move")
                    sent, since = sent + 1, now              # the start command got lost
                    g.start(self.c["shut_mm"])
            if now > end:
                raise StopFault("AXIS_BLOCKED", axis=g.label, name="grip", alarm="too slow")
        g.stop()
        self._current(self.c["normal_current_a"])
        return g.pos

    def _current(self, ampere) -> None:
        try:
            self.grip.drive.set_peak_current(ampere)
        except ModbusError:
            pass

    @property
    def tool_is_open(self) -> bool:
        g = self.grip
        return g.known and g.pos is not None and g.pos > self.c["open_mm"] - 0.5 and not g.busy

    # --- weighing -------------------------------------------------------------------------------------

    async def weigh(self) -> float:
        """Grams hanging in the tool. The loader must stand still."""
        return await self.m.scales.steady("wrist", since=self.moved_t) - self.zero

    async def take_zero(self) -> None:
        z = await self.m.scales.steady("wrist", since=self.moved_t)
        old = self.m.store["wrist_zero"]
        if old is not None and abs(z - old) > self.c["cup_min_g"] * 0.75:
            raise StopFault("WRIST_ZERO", off=round(z - old))
        self.zero = z
        if old is None or abs(z - old) > 1.0:
            self.m.store.put("wrist_zero", round(z, 1))

    # --- cups -----------------------------------------------------------------------------------------

    async def pick(self, slot: str, cup: dict) -> float:
        """Take the cup out of the slot and return its weight. CupFault when there is none."""
        await self.to_slot(slot)
        if abs(self.tilt.pos) > 0.5:
            await self.tilt_to(0)
        await self.open_tool()
        await self.take_zero()
        held = {"slot": slot, "kind": cup["kind"], "type": cup["type"], "phase": "picking", "then": "ok",
                "since": self.clock.wall()}
        for attempt in (1, 2):
            await self.z_to(self.geo.pick_z)
            self.m.store.put("held", held)
            at = await self.close_tool()
            lo, hi = self.c["cup_mm"]
            if lo <= at <= hi:
                await self.z_to(self.geo.hover_z)
                g = await self.weigh()
                if g > self.c["cup_min_g"]:
                    self.m.store.put("held", {**held, "phase": "lifted", "gross_g": round(g, 1)})
                    self.carrying, self.light = True, 0
                    return g
                self.m.log(f"tool closed at {slot} but nothing hangs in it ({g:.0f} g), try {attempt}")
                await self.open_tool()
            else:
                self.m.log(f"no cup felt at {slot}: tool closed to {at:.2f} mm, try {attempt}")
                await self.open_tool()
                await self.z_to(self.geo.hover_z)
        self.m.store.put("held", None)
        raise CupFault("CUP_NOT_FOUND", slot=slot)

    async def place(self, slot: str) -> None:
        """Put the cup back into its slot."""
        if abs(self.tilt.pos) > 0.5:
            await self.tilt_to(0)
        await self.to_slot(slot)
        held = self.m.store["held"] or {"slot": slot}
        held = {**held, "tries": held.get("tries", 0) + 1}
        self.m.store.put("held", held)
        for attempt in (1, 2):
            await self.z_to(self.geo.pick_z)
            self.m.store.put("held", {**held, "phase": "placing"})
            self.carrying = False
            await self.open_tool()
            await self.z_to(self.geo.hover_z)
            g = await self.weigh()
            if g < self.c["cup_min_g"]:
                self.m.store.put("held", None)
                return
            self.m.log(f"the cup did not stay in {slot} ({g:.0f} g still in the tool), try {attempt}")
            await self.close_tool()
        raise StopFault("CUP_STUCK_IN_TOOL", slot=slot)

    async def tip(self, tare: float, rest_ok: float) -> tuple[float, int]:
        """Over the drum: tip the cup, shake until it is empty. Returns (rest in the cup, number of shakings)."""
        p = self.pour
        await self.tilt_to(p["tilt_deg"])
        await sleep(self.clock, 0.6)
        shakings = 0
        rest = await self.weigh() - tare
        while rest > rest_ok and shakings < p["max_retries"]:
            shakings += 1
            for _ in range(p["shakes"]):
                await self.tilt_to(p["tilt_deg"] - p["shake_deg"])
                await self.tilt_to(p["tilt_deg"] + p["shake_deg"] / 2)
            await self.tilt_to(p["tilt_deg"])
            await sleep(self.clock, 0.4)
            before, rest = rest, await self.weigh() - tare
            if before - rest < 1.0 and rest < 2 * rest_ok:           # nothing moves any more: a heavy cup, not food
                break
        await self.tilt_to(0)
        return rest, shakings

    def watch_cup(self) -> StopFault | None:
        """Called every scan: does the cup still hang in the tool?"""
        s = self.io.sensors["wrist"]
        if self.moving:
            s.hurry(0.5)
        if not self.carrying:
            return None
        w = s.value
        if w is None or not w.ok or s.t <= getattr(self, "_seen", -1):
            return None
        self._seen = s.t
        self.light = self.light + 1 if w.grams - self.zero < self.c["cup_min_g"] * 0.75 else 0
        if self.light >= 4:
            self.carrying = False
            held = self.m.store["held"] or {}
            where = "above the drum" if self.inside else "near slot " + str(held.get("slot", "?"))
            return StopFault("CUP_LOST", where=where, inside=self.inside)
        return None

    # --- reference ------------------------------------------------------------------------------------

    async def home(self, keep_tool: bool, upright_first: bool = False) -> None:
        """Find the end positions again. Upwards first, then out of the cook-head zone, then forward.

        keep_tool: a cup may be in the tool, so the tool must not be opened here.
        """
        v = self.c["home_speed"]
        self.m.guard.homing()

        async def upright():
            await self.tilt.home(v)
            await self.tilt_to(0)

        if upright_first:
            await upright()
        await self.ready_z()
        await self.z.home(v)
        if not upright_first:
            await upright()
        await self.x.home(v)
        self.m.store.put("zone", False)
        await self.y.home(v)
        if not keep_tool:
            await self.grip.home(0.5)
        self.moved_t = self.clock.now()
