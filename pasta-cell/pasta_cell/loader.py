"""The loader: X, Y, Z, cup tilt and cup tool. Picks, weighs, tips and returns cups, baskets, pans and the jug.

One trip at a time: whoever wants the loader takes `lock` first (see line.py).
"""

from .axis import Axis
from .bus import ModbusError
from .devices import StepperDrive
from .errors import CupFault, StopFault
from .kernel import TICK, gather, sleep
from .planner import Geometry, Place, plan
from .power import Lock


class Loader:
    def __init__(self, m, buses):
        cfg = m.cfg
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = cfg.control["loader"]
        self.pour = cfg.machine["pour"]
        self.vessels = cfg.control["vessels"]
        self.drain = cfg.machine["bath"]["drain"]
        self.lock = Lock(m.clock)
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
        self.landing = False                # on the way down to the used baskets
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
        if not x.known or x.world is None:
            return False
        # While it stands still a few lost answers do not matter: nothing moves it but a command from here.
        if not x.fresh and (x.busy or x.status.running or self.clock.now() - x.t > 1.5):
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
        self._leaves()
        await self.ready_z()
        await self.z.move(z - self.z.world_offset, speed)
        self.moved_t = self.clock.now()

    async def xy_to(self, x: float, y: float, speed: float = 1.0) -> None:
        self.m.guard.loader_xy(x, y)
        self._leaves()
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

    def pick_z(self, p: Place) -> float:
        """Tool height at which a cup stands in this place; on the stack of used baskets it depends on their number."""
        return self.m.used.z if p.area == "used" else p.pick_z

    @property
    def here_now(self) -> tuple:
        """Like `here`, for whoever has to calculate with it: a drive that has just forgotten its position is a stop with a
        clear message, not a mistake in the program."""
        lost = next((a for a in (self.x, self.y, self.z) if not a.known or a.world is None), None)
        if lost:
            raise StopFault("POSITION_UNKNOWN", axis=lost.label)
        return self.here

    async def go(self, x: float, y: float, z: float) -> None:
        wet = bool((self.m.store["held"] or {}).get("wet"))
        for step in plan(self.geo, self.here_now, (x, y, z), self._low, wet):
            if step[0] == "z":
                await self.z_to(step[1])
            else:
                await self.xy_to(step[1], step[2])

    def _low(self, x0: float, x1: float) -> bool:
        """May the loader go from x0 to x1 at hover height, below the open lids?"""
        lids = self.m.lids
        return all(lids.is_open(h) and lids.want[h] == "open" for h in {self.geo.half_at(x0), self.geo.half_at(x1)} if h)

    async def above(self, name: str) -> None:
        """Stand above a place, high enough to go on in any direction; over the rack with the lid open."""
        p = self.geo.places[name]
        if p.lid:
            self.m.lids.ask(p.lid, "open")                  # it opens while the loader is still on its way
        y = p.back_y if p.back_y is not None and self.m.store["held"] else p.y
        here = self.here_now
        low = p.lid and self._low(here[0], p.x) and here[2] < self.geo.travel_z - 1
        await self.go(p.x, y, p.free_z if low else self.geo.travel_z)
        if p.lid:
            await self.m.lids.opened(p.lid)

    async def to_gate(self) -> None:
        await self.go(self.geo.gate_x, self.geo.pour_y, self.geo.travel_z)

    async def park(self, loading: str | None = None) -> None:
        """Before a door is unlocked: over the left side of the counter, or over the right side while people load the left half.
        Never above the place where somebody reaches in."""
        place = "right" if loading == "left" else "left"
        if self.m.store["aside"] != place:
            await self.go(self.c["park"][place]["x"], self.c["park"][place]["y"], self.geo.travel_z)
        self.m.store.update({"aside": place, "arm": None})

    @property
    def aside(self) -> bool:
        """It stands in its parking place, also after a restart: written down on arrival, crossed out before it leaves."""
        return bool(self.m.store["aside"])

    def _leaves(self) -> None:
        if self.m.store["aside"]:
            self.m.store.put("aside", None)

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
                    if abs(g.pos - begin) < 0.5 and begin > self.c["cup_mm"][1] + 1:
                        raise StopFault("AXIS_BLOCKED", axis=g.label, name="grip", alarm="does not move")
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

    async def pick(self, name: str, kind: str, home: str, on_lift=None, **info) -> float:
        """Take the cup out of a place, lift it until it is free and return its weight. CupFault when there is none.
        home: the slot (or J) where it belongs. on_lift: called just before it leaves its place. Leaves the loader where it can be weighed: at travel height, or at the
        draining height above the bath."""
        p = self.geo.places[name]
        await self.above(name)
        if abs(self.tilt.pos) > 0.5:
            await self.tilt_to(0)
        await self.open_tool()
        await self.take_zero()
        held = {"kind": kind, "from": name, "home": home, "phase": "picking", "then": "ok", "why": None,
                "since": self.clock.wall(), "below": "seat" if p.back_y is not None else None, "wet": p.area == "bath", **info}
        up = p.pick_z + self.drain["lift_mm"] if p.area == "bath" else self.geo.travel_z
        for attempt in (1, 2):
            await self.z_to(p.pick_z)
            self.m.store.put("held", held)
            at = await self.close_tool()
            lo, hi = self.c["cup_mm"]
            if lo <= at <= hi:
                if on_lift:
                    on_lift()
                if p.back_y is not None:                     # from below the nozzles: a little up, back, then up
                    await self.z_to(p.pick_z + p.lift)
                    self.m.store.put("held", {**held, "below": "lifted"})
                    await self.xy_to(p.x, p.back_y)
                    self.m.store.put("held", {**held, "below": None})
                if p.lid:
                    self.m.lids.ask(p.lid, "closed")              # it begins to close as soon as the tool is high enough
                await self.z_to(up)
                g = await self.weigh()
                if g > self.c["cup_min_g"]:
                    self.m.store.put("held", {**held, "phase": "lifted", "gross_g": round(g, 1), "below": None})
                    self.carrying, self.light = True, 0
                    return g
                self.m.log(f"tool closed at {name} but nothing hangs in it ({g:.0f} g), try {attempt}")
                self.m.store.put("held", None)
                if p.back_y is not None or attempt == 1 and p.lid:
                    await self.above(name)
                await self.open_tool()
            else:
                self.m.log(f"no cup felt at {name}: tool closed to {at:.2f} mm, try {attempt}")
                await self.open_tool()
                self.m.store.put("held", None)
                if attempt == 2:
                    await self.z_to(self.geo.travel_z)
        self.m.store.put("held", None)
        if p.lid:
            self.m.lids.ask(p.lid, "closed")
        raise CupFault("CUP_NOT_FOUND", slot=name)

    async def place(self, name: str, keep_lid: bool = False, on_down=None) -> None:
        """Put down what is in the tool. keep_lid: the next cup comes from the same half. on_down: called when it stands
        in its place, before the tool opens."""
        p = self.geo.places[name]
        if abs(self.tilt.pos) > 0.5:
            await self.tilt_to(0)
        await self.above(name)
        if p.area == "used" and not self.m.used.room():
            raise StopFault("USED_BASKETS_NO_ROOM", n=self.m.used.n)
        held = self.m.store["held"] or {"home": name, "kind": "?", "phase": "lifted"}
        held = {**held, "to": name, "down": False}
        if p.area == "bath":                                 # from here on it counts as wet, however far it gets
            held["wet"] = True
        self.m.store.put("held", held)
        if p.area == "used":
            await self._on_the_stack(held, p)
            return
        held = self._goes_down(held)
        for attempt in (1, 2):
            if p.back_y is not None and abs(self.here[1] - p.y) > 0.5:
                await self.z_to(p.pick_z + p.lift)
                self.m.store.put("held", {**held, "below": "lifted"})
                await self.xy_to(p.x, p.y)
                self.m.store.put("held", {**held, "below": "seat"})
            await self.z_to(p.pick_z)
            if on_down:
                on_down()
                on_down = None
            self.m.store.put("held", {**held, "phase": "placing", "below": "seat" if p.back_y is not None else None})
            self.carrying = False
            await self.open_tool()
            if p.lid and not keep_lid:
                self.m.lids.ask(p.lid, "closed")
            await self.z_to(p.free_z if p.lid and keep_lid else self.geo.travel_z)
            g = await self.weigh()
            if g < self.c["cup_min_g"]:
                self.m.store.put("held", None)
                return
            self.m.log(f"the cup did not stay in {name} ({g:.0f} g still in the tool), try {attempt}")
            await self.close_tool()
            if p.back_y is not None:                         # pulled up below the nozzles: do not try that twice
                break
            if p.lid:
                await self.m.lids.opened(p.lid)
        raise StopFault("CUP_STUCK_IN_TOOL", slot=name)

    def _goes_down(self, held: dict) -> dict:
        """Counted from here on, and taken back when something else stops the machine (Machine._remember): after two tries the
        place is thought to be occupied."""
        held = {**held, "tries": held.get("tries", 0) + 1, "down": True}
        self.m.store.put("held", held)
        return held

    async def _on_the_stack(self, held: dict, p: Place) -> None:
        """A used basket onto the others. Nobody can see how high they really stand: the last part goes slowly."""
        used = self.m.used
        self.m.lids.ask(p.shut, "closed")
        while not self.m.lids.is_closed(p.shut):             # `watch` of the lids reports one that does not move
            await TICK
        held = self._goes_down(held)
        await self.z_to(p.free_z)
        full = await self.weigh() > self.vessels["basket"]["tare_g"] + 60
        self.landing = True
        try:
            await self.z_to(used.z, 0.4)
        except StopFault as f:
            raise used.blocked() if f.code in ("AXIS_BLOCKED", "AXIS_NOT_THERE") else f from None
        finally:
            self.landing = False
        self.m.store.put("held", {**held, "phase": "placing", "full": full})
        self.carrying = False
        await self.open_tool()
        await self.z_to(self.geo.travel_z)
        if await self.weigh() > self.c["cup_min_g"]:
            raise StopFault("CUP_STUCK_IN_TOOL", slot=p.name)
        self.m.store.update({"held": None, "used": used.with_one_more(full)})

    async def swim(self, name: str, lift_mm: float) -> None:
        """Lift a basket in the bath a little and lower it again, so that hot water gets between the pasta."""
        p = self.geo.places[name]
        b = self.m.bath.basket(name)
        await self.above(name)
        if abs(self.tilt.pos) > 0.5:
            await self.tilt_to(0)
        await self.open_tool()
        held = {"kind": "basket", "from": name, "to": name, "home": "E", "slot": b["slot"], "phase": "picking", "then": "blocked",
                "why": "HOT_BASKET", "since": self.clock.wall(), "below": None, "wet": True, "part": "swim", "dish": b["dish"]}
        await self.z_to(p.pick_z)
        self.m.store.put("held", held)
        at = await self.close_tool()
        lo, hi = self.c["cup_mm"]
        there = lo <= at <= hi
        if there:
            await self.z_to(p.pick_z + lift_mm, 0.5)
            least = self.c["swim_min_g"]
            there = not least or await self.weigh() > least         # slipped out? Then never go down onto it with a closed tool
            if there:
                await self.z_to(p.pick_z, 0.5)
        self.m.store.put("held", {**held, "phase": "placing"})
        await self.open_tool()
        await self.z_to(self.geo.travel_z)
        self.m.store.put("held", None)
        if not there:
            raise self.m.bath.lost(name)

    async def drip_off(self) -> float:
        """The basket hangs above the bath: let it drain, tilt and shake it. Returns its weight afterwards."""
        d = self.drain
        await sleep(self.clock, d["hold_s"])
        for _ in range(d["shakes"]):
            await self.tilt_to(d["tilt_deg"])
            await self.tilt_to(0)
        g = await self.weigh()
        self.m.store.put("held", {**self.m.store["held"], "gross_g": round(g, 1), "drained_t": round(self.clock.wall(), 1)})
        return g

    async def tip(self, tare: float, rest_ok: float, speed: float = 1.0, hold_s: float = 0.6) -> tuple[float, int]:
        """Over the drum: tip the cup, shake until it is empty. Returns (rest in the cup, number of shakings)."""
        p = self.pour
        await self.tilt_to(p["tilt_deg"], speed)
        await sleep(self.clock, hold_s)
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
        if self.light == 1:
            self.light_z = self.z.world or 1e9
        if self.light >= 4:
            self.carrying = False
            if self.landing:
                if self.light_z - self.m.used.z > 3.0:           # it stands on something: the stack is higher than counted
                    return self.m.used.blocked()
                return None                                      # just arrived, and the work waits for a moment (old inputs)
            x = self.x.world or 0.0
            where = "above the drum" if self.inside else "above the cups" if x < self.geo.rack_x_max else "between cups and cooker"
            return StopFault("CUP_LOST", where=where, inside=self.inside)
        return None

    # --- reference ------------------------------------------------------------------------------------

    async def from_below_nozzles(self, held: dict) -> None:
        """Stopped with the tool below the sauce nozzles. A jug in the tool must go back before it can go up, and nobody
        knows where the axes are: a little up to be free of its seat, then forward to the end position of Y (that is
        where the jug stands), and from there the known way back."""
        self.m.guard.homing()
        self._leaves()
        p = self.geo.places["J"]
        await self.ready_z()
        if held["below"] == "seat":
            await self.z.creep(p.lift, 0.1)
            self.m.store.put("held", {**held, "below": "lifted"})
        self.moved_t = self.clock.now()
        self.zero = self.m.store.get("wrist_zero", 0.0)
        if await self.weigh() > self.c["cup_min_g"]:                # otherwise the empty tool can go straight up
            await self.y.home(self.c["home_speed"])
            await self.y.move(p.back_y - self.y.world_offset, 0.3)
        self.m.store.put("held", {**held, "below": None})

    async def home(self, keep_tool: bool, upright_first: bool = False) -> None:
        """Find the end positions again. Upwards first (then the lids can close), then out of the cook-head zone, then
        forward. keep_tool: a cup may be in the tool, so the tool must not be opened here."""
        v = self.c["home_speed"]
        self.m.guard.homing()
        self._leaves()

        async def upright():
            await self.tilt.home(v)
            await self.tilt_to(0)

        if upright_first:
            await upright()
        await self.ready_z()
        await self.z.home(v)
        self.m.lids.close_all()
        if not upright_first:
            await upright()
        await self.x.home(v)
        self.m.store.put("zone", False)
        await self.y.home(v)
        if not keep_tool:
            await self.grip.home(0.5)
        self.moved_t = self.clock.now()
