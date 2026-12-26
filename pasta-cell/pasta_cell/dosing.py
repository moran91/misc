"""Sauces: four pumps fill a jug that stands on its own scale, one liquid after the other, by weight.

The pumps are only "pushers": how much really arrived is what the scale says. So a worn hose, a thicker sauce or air in the
hose does not change the dish, it only takes another push. Every push is an absolute move of the drive with an end, so a
lost command or a dead program can never pump more than was planned.

About 0.7 m of every hose is outside the cold cabinet. After every dose the pump draws this part empty again, and the next
dose fills it first (journal key "hose:<name>": air = grams of air at its end, None = nobody knows; t = since when sauce
has been standing there). A film stays, so the hoses have to be rinsed every few hours ("lines").

Rule 14: the jug is weighed empty before every dose, every liquid must be inside its tolerance, a jug that is too old is
not used.
"""

from .axis import wake_drive
from .bus import ModbusError
from .devices import StepperDrive, StepperStatus
from .errors import DishFault, Refused, StopFault
from .kernel import TICK, sleep


class PumpStopped(Exception):
    why = "the pump does not work"


class _Blocked(PumpStopped):
    why = "the pump does not turn"


class _NoPower(PumpStopped):
    """Somebody has opened the door in front of the pumps: the hardware has taken their supply away."""
    why = "the door in front of the pumps is open"


class Pump:
    A = 8.0                                     # rev/s2

    def __init__(self, m, name, cfg, drive):
        self.m, self.name, self.cfg, self.drive = m, name, cfg, drive
        self.io, self.clock = m.io, m.clock
        self.gear = cfg.get("gear", 1)              # motor turns for one turn of the pump head
        self.pos = 0.0                              # turns of the pump head, like everything here
        self.status = StepperStatus()
        self.t = self.tried = self.ran_t = -1e9
        self.awake = self.busy = False
        self.learned = 0                            # doses since the program started
        self.warm = cfg["warm_hose_g"]              # contents of the hose outside the cold cabinet, and of the whole hose
        self.hose = cfg["hose_g"]

    @property
    def label(self) -> str:
        return self.name.replace("_", " ")

    @property
    def g_per_rev(self) -> float:
        """What the pump has delivered lately; at the beginning the value from machine.yaml."""
        return self.m.store.get("cal:" + self.name, self.cfg["g_per_rev"])

    # --- what is in the hose --------------------------------------------------------------------------

    @property
    def air(self) -> float | None:
        """Grams of air at the end of the hose. After an interrupted movement nobody knows: None."""
        return (self.m.store["hose:" + self.name] or {"air": self.hose})["air"]

    @property
    def warm_since(self) -> float | None:
        return (self.m.store["hose:" + self.name] or {}).get("t")

    def _hose(self, air: float | None) -> None:
        empty = air is not None and air > 0.9 * self.warm
        t = None if empty else self.warm_since or round(self.clock.wall(), 1)
        self.m.store.put("hose:" + self.name, {"air": None if air is None else round(air, 1), "t": t})

    def learn(self, revs: float, grams: float) -> None:
        if revs < 1.0 or revs * self.cfg["g_per_rev"] < 8:
            return                                       # too little: a hose pump delivers in strokes, one per roller
        new = grams / revs
        if not 0.6 < new / self.cfg["g_per_rev"] < 1.6:
            return                                       # air in the hose, or something is wrong: not a calibration
        self.learned += 1
        self.m.store.put("cal:" + self.name, round(self.g_per_rev + (0.7 if revs > 5 else 0.5) * (new - self.g_per_rev), 4))

    def poll(self) -> bool:
        self.tried = self.clock.now()
        try:
            st = self.drive.read_status(0)
            p = self.drive.read_position(0) / self.gear
        except ModbusError:
            return False
        self.status, self.pos, self.t = st, p, self.tried
        return True

    async def fresh(self) -> None:
        """Wait for a reading that was taken after now."""
        t = self.clock.now()
        self.busy = True
        try:
            while self.t < t:
                await TICK
                if not self.awake:
                    raise _NoPower
                if self.clock.now() - t > 2.0:
                    raise StopFault("DEVICE_LOST", device=self.label + " pump")
        finally:
            self.busy = False

    async def wake(self) -> None:
        await wake_drive(self.drive, self.clock, self.m.cfg.control["timing"]["drive_boot_s"], self.label + " pump")
        self.awake = True

    async def check_memory(self) -> None:
        """A drive that restarted by itself has forgotten its settings."""
        for _ in range(8):
            if not self.awake:
                raise _NoPower
            try:
                ok = self.drive.read("pulses_per_rev") == self.drive.ppr
                fault = self.drive.read_status().fault
                break
            except ModbusError:
                await TICK
        else:
            raise StopFault("DEVICE_LOST", device=self.label + " pump")
        if fault or not ok:
            await self.wake()

    async def turn(self, revs: float, rpm: float, look=None) -> float:
        """Turn by `revs` (negative: draw back), or until look() is true. Returns the revolutions really turned."""
        back = revs < 0
        if not self.awake:
            raise _NoPower
        self.m.guard.pump(back)
        await self.fresh()
        start, air = self.pos, self.air
        self._hose(None)                            # if this program dies now, nobody knows how far the sauce has come
        target = start + revs
        limit = abs(revs) / (rpm / 60) * 1.5 + 4.0
        self.busy = True
        first = began = self.clock.now()
        idle, sent = None, 1
        self._send(target, rpm)
        try:
            while True:
                await TICK
                if not self.awake:
                    raise _NoPower
                now = self.clock.now()
                self.m.guard.pump(back)
                if self.t < began:
                    if now - max(self.t, began) > 2.5:
                        raise StopFault("DEVICE_LOST", device=self.label + " pump")
                    continue
                if self.status.fault:
                    raise _Blocked
                if look and look():
                    self.stop(None)
                    await self.fresh()
                    break
                if self.status.running:
                    idle = None
                elif abs(self.pos - target) < 0.02 / self.gear:
                    break
                else:
                    idle = idle or now
                    if now - idle > 0.8:
                        if sent > 2:
                            raise _Blocked
                        sent, idle, began = sent + 1, None, now
                        self._send(target, rpm)
                if now - first > limit:
                    raise _Blocked
        except BaseException:
            self.stop(0)
            raise
        finally:
            self.busy, self.ran_t = False, self.clock.now()
        turned = self.pos - start
        if air is not None or back:
            self._hose(min(max((air or 0.0) - turned * self.g_per_rev, 0.0), float(self.hose)))
        return turned

    async def draw_back(self) -> None:
        """Bring the sauce back behind the wall of the cold cabinet."""
        want = self.warm * self.m.cfg.control["jug"]["draw_share"]
        if (self.air or 0.0) < want - 0.5:
            await self.check_memory()
            await self.turn(-(want - (self.air or 0.0)) / self.g_per_rev, self.cfg["rpm"])

    def _send(self, target, rpm) -> None:
        try:
            self.drive.move_to(target * self.gear, rpm * self.gear, self.A)
        except ModbusError:
            pass

    def stop(self, retries=0) -> None:
        for _ in range(1 if retries == 0 else 3):
            try:
                self.drive.quick_stop(retries)
                return
            except ModbusError:
                pass


class Jug:
    """Journal key "jug": s = clean (empty, may be used), dosing, full, waste (to be thrown away), dirty (the person has to
    bring a clean one), unknown; clean_t = when it was put there clean; tare; in = grams per liquid; pending = the liquid
    that is being pumped."""

    def __init__(self, m, buses):
        cfg = m.cfg
        d = cfg.control["devices"]["pumps"]
        self.m, self.io, self.clock = m, m.io, m.clock
        self.j, self.c = cfg.machine["jug"], cfg.control["jug"]
        self.max_age = self.j["max_age_min"] * 60.0
        self.pumps = {n: Pump(m, n, p, StepperDrive(n, buses[d["bus"]], p["addr"], cfg.maps[d["map"]]))
                      for n, p in cfg.machine["pumps"].items()}
        self.part_t = 0.0                         # when the present liquid was begun
        self.moved_t = 0.0                        # when something on the scale last moved
        self.lines, self.door_t = cfg.control["lines"], None      # door_t: since when the door in front of the pumps is open

    # --- what is known --------------------------------------------------------------------------------

    @property
    def d(self) -> dict:
        return self.m.store["jug"] or {"s": "unknown"}

    @property
    def state(self) -> str:
        return self.d["s"]

    @property
    def parts(self) -> dict:
        return self.d.get("in") or {}

    @property
    def contents(self) -> float:
        """What is in the jug, also when a dose was broken off before it was noted."""
        there = self.reading - self.d["tare"] if self.reading is not None and self.d.get("tare") and not self.held else 0.0
        return max(self.grams, there)

    @property
    def grams(self) -> float:
        return sum(self.parts.values())

    def _put(self, **change) -> None:
        self.m.store.put("jug", {**self.d, **change})

    def fresh_one(self) -> None:
        """A person has put a clean, empty jug on the scale."""
        self.m.store.put("jug", {"s": "clean", "clean_t": round(self.clock.wall(), 1), "in": {}, "film": {},
                                 "wrong": self.d.get("wrong", 0) + 1})

    def _wrong(self, grams: float) -> str | None:
        """Does the empty jug weigh what an empty jug weighs?"""
        lo, hi = self.j["tare_ok_g"]
        return None if lo <= grams <= hi else "JUG_NOT_EMPTY" if grams > hi else "JUG_WRONG"

    def check_scale(self) -> None:
        """One clean jug after the other has the wrong weight, or seems not to be there at all: then it is the scale."""
        r = self.reading
        if self.state == "clean" and self.d.get("wrong", 0) >= 3 and not self.held and r is not None \
                and (r < self.c["present_g"] or self._wrong(r)):
            self._put(wrong=1)
            raise StopFault("JUG_SCALE_WRONG", grams=round(r))

    def emptied(self, ok: bool, rest: float | None = None, learn: bool = True) -> None:
        """rest: what the loader still weighed in it. A film always stays, and it is a mixture of everything that was in."""
        d, film = self.d, {}
        mix = {k: self.parts.get(k, 0.0) + (d.get("film") or {}).get(k, 0.0) for k in {**self.parts, **(d.get("film") or {})}}
        if ok and rest is not None and sum(mix.values()) > 0:
            stays = max(rest, 0.0)
            film = {k: round(g * stays / sum(mix.values()), 1) for k, g in mix.items()}
            key = "jug_film:" + self._sort(self.parts)
            old = self.m.store.get(key)
            if learn:                                          # not from two scales that disagree
                self.m.store.put(key, round(stays if old is None else old + 0.5 * (stays - old), 1))
        self._put(s="clean" if ok else "dirty", dish=None, pending=None, film=film, **{"in": {}})

    def _sort(self, liquids) -> str:
        """A tomato sauce leaves much more in the jug than a cream sauce."""
        return "thick" if any(self.pumps[k].cfg.get("jug_rest_g") for k in liquids) else "thin"

    def rest_ok(self, liquids) -> float:
        """So much may stay in the jug after it has been tipped."""
        return max([self.m.cfg.machine["pour"]["residue_ok_jug_g"]] + [self.pumps[k].cfg.get("jug_rest_g", 0) for k in liquids])

    @property
    def clean_g(self) -> float:
        """Weight of the jug itself."""
        return self.d.get("clean_g", self.d.get("tare", 260.0))

    @property
    def odd(self) -> bool:
        """Its own scale and the loader do not agree about what is left in it: another jug, or a scale that has changed."""
        film, r = self.d.get("film"), self.reading
        if not film or not self.d.get("clean_g") or not self.standing:
            return False
        return abs(r - self.d["clean_g"] - sum(film.values())) > self.c["film_off_g"]

    def foreign(self, want: dict) -> float:
        """Grams of the last sauce in the jug that do not belong into a dish with these liquids."""
        return sum(g for k, g in (self.d.get("film") or {}).items() if k not in want)

    def aim(self, k: str, want: dict) -> float:
        """What is left of the last sauce comes out with this one, and some of this one stays in the jug: dose that much more
        or less, so that the right amount arrives in the drum."""
        sort = self._sort(want)
        stays = self.m.store.get("jug_film:" + sort, self.c["film_thick_g" if sort == "thick" else "film_g"])
        return max(want[k] * (1 + stays / sum(want.values())) - (self.d.get("film") or {}).get(k, 0.0), 0.0)

    def set_waste(self) -> None:
        self._put(s="waste", pending=None)

    def set_unknown(self, touched: int | None = None) -> None:
        """touched: so many grams more or less than before the doors were opened."""
        self._put(s="unknown", pending=None, touched=touched)

    def set_dirty(self) -> None:
        self._put(s="dirty", pending=None)

    @property
    def held(self) -> bool:
        h = self.m.store["held"]
        return bool(h and h["kind"] == "jug")

    @property
    def reading(self) -> float | None:
        """Grams on the scale, without waiting for it to settle."""
        s = self.io.sensors["jug"]
        if s.value is None or s.age > 3.0 or not s.value.ok:
            return None
        return s.value.grams - self.zero

    @property
    def zero(self) -> float:
        return self.m.store.get("jug_zero", 0.0)

    @property
    def standing(self) -> bool:
        r = self.reading
        return not self.held and r is not None and r > self.c["present_g"]

    @property
    def age(self) -> float:
        return self.clock.wall() - self.d.get("clean_t", -1e9)

    def trouble(self) -> tuple[str, dict] | None:
        """Why the next dose cannot start, as a message for the person. None = it can."""
        if self.held:
            return None
        s, r = self.state, self.reading
        if s in ("unknown", "dirty"):
            return ("JUG_TOUCHED", {"off": self.d["touched"]}) if self.d.get("touched") else ("JUG_CHANGE", {})
        if not 0 <= self.age < self.max_age - 600:
            return "JUG_OLD", {"minutes": self.j["max_age_min"]}
        if r is None:
            return None                                          # the supervisor reports the lost scale
        if r < self.c["present_g"]:
            return "JUG_MISSING", {}
        if s == "clean" and self._wrong(r):
            return self._wrong(r), {"grams": round(r)}
        return None

    @property
    def usable(self) -> bool:
        return self.state == "clean" and not self.held and self.trouble() is None and self.reading is not None

    async def wake(self) -> None:
        """At the start of the machine. With an open door the pumps stay dark and are woken when they are needed."""
        for p in self.pumps.values():
            if not self.door_shut:
                return
            await p.wake()
            await TICK

    # --- the door in front of the pumps ---------------------------------------------------------------

    @property
    def door_shut(self) -> bool:
        return self.io.get("pump_door_closed")

    def watch_door(self) -> None:
        """Every scan. The hardware has cut the supply of the pumps already; they forget where they were."""
        if self.door_shut:
            self.door_t = None
            return
        self.door_t = self.door_t or self.clock.now()
        self.lost_power()

    async def powered(self, limit_s: float | None = None) -> bool:
        """Wait until the pumps can be used. Returns False when the door has been open for longer than limit_s."""
        end = None if limit_s is None else self.clock.now() + limit_s
        while not self.door_shut or self.io.since("pump_door_closed") < 0.5:
            if end is not None and self.clock.now() > end:
                return False
            await TICK
        for p in self.pumps.values():
            if not p.awake:
                await wake_drive(p.drive, self.clock, self.m.cfg.control["timing"]["drive_boot_s"], p.label + " pump",
                                 lambda: not self.door_shut)
                p.awake = True
        return True

    def door_trouble(self) -> tuple[str, dict] | None:
        return ("PUMP_DOOR", {}) if self.door_t is not None and self.clock.now() - self.door_t > 5.0 else None

    # --- the hoses ------------------------------------------------------------------------------------

    def wet_hoses(self) -> list:
        """Pumps with sauce in the warm part of their hose that can and may draw it back."""
        if self.lines_spoiled:
            return []
        return [p for p in self.pumps.values() if p.warm_since is not None and self.m.inventory.liquid(p.name).get("why") != "PUMP_BLOCKED"]

    async def draw_back(self) -> None:
        """All of them. What has stood there for too long (after a stop) must not get back to the cold sauce: rinse."""
        for p in self.wet_hoses():
            if not 0 <= self.clock.wall() - p.warm_since <= self.lines["warm_max_min"] * 60:
                self.spoil_lines("HOSE_WARM", p)
            if self.lines_spoiled:
                return
            try:
                await p.draw_back()
            except _Blocked:
                self.m.inventory.block_liquid(p.name, "PUMP_BLOCKED")

    @property
    def lines_spoiled(self) -> bool:
        return bool((self.m.store["lines"] or {}).get("why"))

    def spoil_lines(self, why: str, p=None) -> None:
        if not self.lines_spoiled:
            self.m.log(f"the sauce hoses have to be rinsed: {why} {p.label if p else ''}")
            self.m.store.put("lines", {**(self.m.store["lines"] or {}), "why": why})

    @property
    def lines_left_min(self) -> int:
        """Minutes until the hoses have to be rinsed; counted from the first sauce after the last rinse."""
        q = self.m.store["lines"] or {}
        if q.get("why"):
            return 0
        if q.get("t") is None:
            return self.lines["rinse_every_min"]
        used = (self.clock.wall() - q["t"]) / 60
        return max(0, int(self.lines["rinse_every_min"] - used)) if used >= -1 else 0       # -1: the clock was put back

    @property
    def lines_due(self) -> bool:
        return self.lines_left_min <= 0

    def lines_trouble(self) -> tuple[str, dict] | None:
        left = self.lines_left_min
        if left <= 0:
            return "LINES_DUE", {"reason": self.m.notes.text((self.m.store["lines"] or {}).get("why") or "HOSE_TIME",
                                                             {"minutes": self.lines["rinse_every_min"]})["title"]}
        return ("LINES_SOON", {"minutes": left}) if left <= self.lines["warn_min"] else None

    async def rinse_lines(self, tell) -> None:
        """The person has hung the suction hoses into hot water: pump it through into the jug, then draw the hoses empty."""
        self.spoil_lines("RINSE_BROKEN_OFF")                     # until it is finished
        self.set_dirty()
        for p in self.pumps.values():
            tell(p.label)
            await p.check_memory()
            await p.turn(self.lines["rinse_x"] * p.hose / p.g_per_rev, p.cfg["rpm"],
                         lambda: self.reading is not None and self.reading > self.lines["jug_full_g"])
            if self.reading is not None and self.reading > self.lines["jug_full_g"]:
                raise Refused("the jug is full. Empty it and begin again")
            await p.turn(-1.25 * p.hose / p.g_per_rev, p.cfg["rpm"])
        self.moved_t = self.clock.now()

    def lines_clean(self) -> None:
        for p in self.pumps.values():
            self.m.store.put("hose:" + p.name, {"air": p.hose, "t": None})
        self.m.store.put("lines", {"t": None, "rinsed": round(self.clock.wall(), 1)})
        self.m.log("the sauce hoses are rinsed")

    def lost_power(self) -> None:
        for p in self.pumps.values():
            p.awake = p.busy = False

    # --- weighing -------------------------------------------------------------------------------------

    async def weigh(self) -> float:
        g = await self.m.scales.steady("jug", since=self.moved_t + self.j["settle_s"] - 0.35, spread=1.2) - self.zero
        if not self.held and g < self.c["present_g"]:
            raise StopFault("JUG_MISSING")
        return g

    async def take_zero(self) -> None:
        """While the jug is in the tool."""
        z = await self.m.scales.steady("jug", since=self.moved_t, spread=1.2)
        if abs(z - self.zero) > self.c["zero_max_g"]:
            raise StopFault("JUG_SCALE", off=round(z - self.zero))
        if abs(z - self.zero) > 0.3:
            off, z = self.zero - round(z, 1), round(z, 1)
            d = self.d
            if d.get("clean_at") != "old" and d.get("clean_g"):      # the clean jug was weighed before this zero was known
                d = {**d, "clean_g": round(d["clean_g"] + off, 1)}
            self.m.store.update({"jug_zero": z, "jug": {**d, "clean_at": "old"}})
        elif self.d.get("clean_at") != "old":
            self._put(clean_at="old")

    # --- filling --------------------------------------------------------------------------------------

    async def fill(self, dish) -> None:
        """All liquids of the recipe. Also continues after an interruption: the scale shows what is in already."""
        want = dish.recipe["jug_g"]
        rec = dish.r.setdefault("jug", {})
        await self._pumps_ready()
        if self.state == "clean":
            tare = await self.weigh()
            if self._wrong(tare):
                raise DishFault(self._wrong(tare), grams=round(tare))
            film = self.d.get("film") or {}
            if not film:
                self._put(clean_g=round(tare, 1), clean_at="new")
            elif self.d.get("clean_g"):                          # its own scale knows better than the loader how much is left
                k = max(tare - self.d["clean_g"], 0.0) / max(sum(film.values()), 0.1)
                film = {n: round(g * k, 1) for n, g in film.items()}
                self._put(film=film)
            rec["film_before_g"] = film
            self._put(s="dosing", wrong=0, dish=dish.n, tare=round(tare, 1), pending=None, t=round(self.clock.wall(), 1), **{"in": {}})
        rec.update(tare_g=self.d["tare"], age_min=round(self.age / 60), wanted_g=dict(want))
        for k in want:
            if k not in self.parts:
                aim = rec.setdefault("aimed_g", {})[k] = round(self.aim(k, want), 1)
                self.part_t = self.clock.now()
                await self._one(k, aim)
                rec["doses_g"] = dict(self.parts)
                dish.save()
                await self._back(k)
        rec["doses_g"] = dict(self.parts)                        # it may have been interrupted right after the last liquid
        gross = await self.weigh()
        rec["gross_g"] = round(gross, 1)
        if abs(gross - self.d["tare"] - self.grams) > 4.0:
            raise DishFault("JUG_WEIGHT", off=round(gross - self.d["tare"] - self.grams))
        self._put(s="full", gross=round(gross, 1))

    def _first_use(self) -> None:
        q = self.m.store["lines"] or {}
        if q.get("t") is None:
            self.m.store.put("lines", {**q, "t": round(self.clock.wall(), 1)})

    async def try_out(self, k: str, grams: float) -> tuple[float, float]:
        """Service page: fill the hose, pump `grams`, weigh. Returns (grams weighed, grams per revolution)."""
        p = self.pumps[k]
        await self.powered(5.0)
        self._first_use()
        start = await self.weigh()
        await p.turn((p.hose + 5.0) / p.g_per_rev, p.cfg["slow_rpm"], lambda: self.reading is not None and self.reading > start + 1.5)
        p._hose(0.0)
        self.moved_t = self.clock.now()
        before = await self.weigh()
        revs = await p.turn(grams / p.g_per_rev, p.cfg["rpm" if grams > 30 else "slow_rpm"])
        self.moved_t = self.clock.now()
        got = await self.weigh() - before
        await p.draw_back()
        self.moved_t = self.clock.now()
        return got, got / revs

    def seconds_left(self, dish) -> float:
        """About how long it takes until the sauce of this dish is ready in the jug."""
        dose_s = self.m.cfg.control["dose_s"]
        mine = self.d.get("dish") == dish.n and self.state == "dosing"
        left = sum(dose_s[k] for k in dish.recipe["jug_g"] if not mine or k not in self.parts)
        return max(5.0, left - (self.clock.now() - self.part_t if mine else 0.0))

    async def _pumps_ready(self) -> None:
        if not await self.powered(self.c["refill_wait_s"]):
            raise DishFault("PUMP_DOOR_OPEN")

    async def _back(self, k: str) -> None:
        """The warm part of the hose empty again, before the next liquid is weighed."""
        p = self.pumps[k]
        while True:
            try:
                await p.draw_back()
                break
            except _NoPower:
                await self._pumps_ready()
            except _Blocked:
                await self._wait_for_person(k, "PUMP_BLOCKED")
        self.moved_t = self.clock.now()

    async def _one(self, k: str, aim: float) -> None:
        """One liquid: fill the hose, then fast up to slow_below_g before the end, the rest slowly, then top up."""
        p, cfg, tol, last = self.pumps[k], self.pumps[k].cfg, self.pumps[k].cfg["tol_g"], self.pumps[k].cfg["slow_below_g"]
        base = self.d["tare"] + self.grams                       # what the scale shows without this liquid
        now = await self.weigh()
        if self.d.get("pending") != k:
            if abs(now - base) > 4.0:
                raise DishFault("JUG_WEIGHT", off=round(now - base))
            base = now
            self.m.inventory.take(k, aim)                        # first the books, then the pump
            self._put(pending=k)
        elif p.warm_since is not None and not 0 <= self.clock.wall() - p.warm_since <= self.lines["warm_max_min"] * 60:
            self.spoil_lines("HOSE_WARM", p)                     # interrupted, and the sauce has got warm in the hose
            raise DishFault("HOSE_WARM", label=p.label)
        self._first_use()
        got = now - base
        most = p.hose * self.c["empty_share"] + 5.0              # after so much there must be liquid
        dry = 0.0                                                # grams pumped without any weight
        nothing = 0.0                                            # the same in small pushes near the end of the dose
        filled = False                                           # the empty part of the hose was filled at full speed
        corrections = 0
        while True:
            missing = aim - got
            if got > aim + tol:
                raise DishFault("DOSE_OVER", liquid=k, label=p.label, grams=round(got, 1), wanted=round(aim))
            if missing <= tol * 0.45 or corrections > self.c["top_ups"] and got >= aim - tol:
                break
            if p.air is None and missing <= tol * 0.8:           # broken off near the end: good enough. To look for the liquid again costs more
                break
            if corrections > self.c["top_ups"] + 3:
                raise DishFault("DOSE_SHORT", liquid=k, label=p.label, grams=round(got, 1), wanted=round(aim))
            slow = missing <= last * 1.6
            push = missing if slow else (missing - last) * self.c["first_share"]
            if slow and missing > 2 * tol and p.learned < 3:         # its grams per revolution are still a guess
                push = max(missing - tol, 0.0) * 0.9
            arrived = [False]
            rpm = cfg["slow_rpm" if slow else "rpm"]
            air = p.air
            if air is None or air > 1.0:                         # nobody knows, or it is empty: first look for the liquid
                dry = dry or 0.01
            if dry:
                if air is not None and not filled and (fast := air * self.c["refill_share"] - 2.0) > 2.0:
                    push, rpm, filled = fast, cfg["rpm"], True
                else:                                            # slowly; when nothing comes for long, a little faster
                    push, rpm = min(most - dry + 5.0, 25.0), cfg["slow_rpm"] if dry < 1.3 * p.warm else (cfg["slow_rpm"] + cfg["rpm"]) / 3
            # A pump that brings more than expected must not run into the slow part.
            stop_at = base + (min(got + 1.2, aim + tol * 0.3) if dry else aim + tol * 0.3 if slow else aim - 0.4 * last)

            def look():
                s = self.io.sensors["jug"]
                s.hurry(0.4)
                r = self.reading
                if r is not None and r < self.c["present_g"]:
                    raise StopFault("JUG_MISSING")
                if r is not None and r > stop_at + min(0.5, 0.2 * tol):
                    arrived[0] = True
                return arrived[0]
            try:
                await p.check_memory()
                revs = await p.turn(push / p.g_per_rev, rpm, look)
            except _Blocked:
                self.moved_t = self.clock.now()
                await self._wait_for_person(k, "PUMP_BLOCKED")
                continue
            except _NoPower:                                     # the scale shows how much had arrived
                self.m.log(f"{k}: the pump door was opened in the middle of a dose")
                await self._pumps_ready()
                self.moved_t = self.clock.now()
                got = await self.weigh() - base
                continue
            self.moved_t = self.clock.now()
            new = await self.weigh() - base
            gain, planned = new - got, revs * p.g_per_rev
            got = new
            if not arrived[0] and gain < 0.35 * planned and gain < 2.0 and planned > 0.4:
                # A hose pump delivers in strokes: less than a turn or two without any weight does not mean that the hose is empty.
                if not dry and nothing + planned < 2.0 * p.g_per_rev:
                    nothing += planned
                    continue
                dry += planned
                if dry > most:
                    await self._wait_for_person(k, "SAUCE_EMPTY")
                    dry = 0.5
                    p._hose(float(p.hose))                       # the pump has run dry: there is only air in the hose
                    filled = False
                continue
            nothing = 0.0
            if dry:
                p._hose(0.0)                                     # it has arrived at the nozzle
                dry = 0.0
            else:
                p.learn(revs, gain)
                corrections += slow
        self._put(pending=None, **{"in": {**self.parts, k: round(got, 1)}})

    async def _wait_for_person(self, k: str, why: str) -> None:
        """Container empty or pump blocked in the middle of a dose. The half filled jug waits for a while."""
        m = self.m
        m.inventory.block_liquid(k, why)
        m.log(f"{k}: {why}, waiting for a refill")
        m.beep(4)
        end = self.clock.now() + self.c["refill_wait_s"]
        while m.inventory.liquid(k).get("why"):
            await TICK
            if self.clock.now() > end or m.want:
                raise DishFault(why, liquid=k, label=self.pumps[k].label)
        await sleep(self.clock, 1.0)
