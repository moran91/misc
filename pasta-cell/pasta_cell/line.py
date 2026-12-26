"""The dish line: makes one dish after the other and overlaps work where that is safe.

Two dishes at most are under way: `dish` owns the drum, `next` is being prepared (sauce in the jug, pasta in the bath).

    pumps   | jug n+1                       |        | jug n+2 ...
    bath    |        basket n | basket n+1           |
    loader  | extras, jug | dip | lift, pasta, cheese | dip |      | extras, jug |
    drum    | filled      | heat sauce      | pasta   | mix | pour | wash | filled ...
    trough  |                                         | park       | back |
    wheel   |                                         | bowl ready |  present  |

When cups are missing for the next dish, or somebody wants to load, its sauce is weighed all the same while the drum is busy, and
waits in the jug ("parked"). The loading comes when the drum is washed; no pasta goes into the bath before all cups are there.

Three activities run side by side: _drum_side (the dish in the drum), _prepare_side (the jug) and _bath_side (baskets in
and out in time). They share one loader; whoever wants it takes loader.lock. When a basket goes in is worked out from
forecasts, see schedule.py.
"""

from .dish import Dish
from .dosing import PumpStopped
from .errors import CupFault, DishFault, Refused, StopFault
from .guard import SPILL_DEG
from .kernel import TICK, gather, sleep, until
from .schedule import Forecast
from .thermal import CP_FOOD
from .wheel import WINDOW

SAUCE_C = {"extras": 6.0, "jug": 12.0}          # how cold they come into the drum, for the heat model


class _Use:
    """async with _Use(line, "drum"): ...   the loader is ours. The drum side comes first."""

    def __init__(self, line, who: str, first: bool = False):
        self.line, self.lock, self.who, self.first = line, line.m.loader.lock, who, first

    async def __aenter__(self):
        try:
            self.line.wanted += self.first
            while not self.lock.free():
                await TICK
            self.lock.grab(self.who)
        finally:
            self.line.wanted -= self.first

    async def __aexit__(self, *exc):
        self.lock.give(self.who)


class Line:
    def __init__(self, m):
        self.m = m
        self.c = m.cfg.control
        self.dish: Dish | None = None           # owns the drum
        self.next: Dish | None = None           # its sauce and pasta are being prepared
        self.missed = 0                         # cups in a row that were not where they should be
        self.wanted = 0                         # the drum side waits for the loader
        self.need_bowl = False
        self.poured_at = 0.0                    # wall clock when the last bowl was filled
        self.todo = None                        # what the recovery left to do: (dish, stage)
        self.stage_t = 0.0                      # when the present stage of `dish` began
        self.sauce_hot = False                  # the sauce in the drum has had its time
        self.forecast = Forecast(self)
        self.rest_in_drum: StopFault | None = None
        self.finished = False                   # the drum side has gone home, the others follow
        self.free_t = 0.0                       # since when the drum has had no dish
        self.looked_t = -9.0                    # when the cups of a parked dish were looked for
        self.changed_bowls = 0                  # how often in a row the bowl weighed differently just before pouring

    # --- the loop -------------------------------------------------------------------------------------

    @property
    def over(self) -> bool:
        """The machine is wanted for something else, and nothing is under way any more."""
        m = self.m
        return self.finished or bool(m.want) and self.dish is None and (self.next is None or m.want == "loading" and self._can_stay(self.next)) \
            and self.todo is None and not m.bath.baskets() and m.loader.lock.free() and m.wheel_lock.free()

    def _can_stay(self, d: Dish) -> bool:
        """Its sauce stands weighed on the jug scale and nothing else of it has been touched: the doors may be opened."""
        jug = self.m.jug
        return d.parked and not d.fault and jug.state == "full" and jug.d.get("dish") == d.n and jug.standing and not jug.wet_hoses()

    async def run(self) -> None:
        self.finished = False
        await gather(self._drum_side(), self._prepare_side(), self._bath_side())

    def reserved(self) -> list[str]:
        """Slots whose cups are meant for the two dishes under way."""
        return [s for d in (self.dish, self.next) if d for s in d.r.get("slots", {}).values()]

    def enter(self, dish: Dish, stage: str) -> None:
        dish.enter(stage)
        self.stage_t = self.m.clock.now()

    # --- the drum -------------------------------------------------------------------------------------

    async def _drum_side(self) -> None:
        m = self.m
        if self.todo:
            dish, stage = self.todo
            self.dish, self.todo = dish, None
            await self.carry_on(dish, stage)
        while not self.over:
            await TICK
            d = self.next
            if d is not None and self.is_prepared(d) and (d.fault or not d.parked) and self._may_start(d) and m.content.state == "clean" \
                    and not self.forecast.dip_first(d):
                self.check_cups(d)
                await self.make(d)
        self.finished = True

    def check_cups(self, d: Dish) -> None:
        """Are the other cups of this dish still good? Their time or the openings of their lid may be over since it was planned.
        Better to give the dish up now than when it is cooked."""
        inv = self.m.inventory
        others = [s for o in (self.dish, self.next) if o and o is not d for s in o.r.get("slots", {}).values()]
        for part, code in (("extras", "NO_CUP"), ("finish", "NO_FINISH")):
            type_ = d.recipe.get(part)
            if type_ and part not in d.r and not d.fault and not inv.cups(type_, others, last_chance=True):
                d.fault = DishFault(code, label=inv.label(type_))

    def is_prepared(self, d: Dish) -> bool:
        """Sauce weighed, or lost: then it has to be thrown away."""
        j = self.m.jug
        return d.fault is not None or j.state == "full" and j.d.get("dish") == d.n

    def _may_start(self, dish: Dish) -> bool:
        """Before food goes into the drum: is there a bowl, will the window be free?"""
        m = self.m
        if m.store["ir_doubt"]:
            raise StopFault("IR_DOUBT", off="?")
        jammed = m.wheel.waiting and m.clock.now() - m.wheel.window_since > self.c["waits"]["window_grace_s"]
        bowls = m.wheel.bowl_ready or m.wheel.bowls > 0
        self.need_bowl = not bowls
        return bowls and not jammed

    async def make(self, dish: Dish) -> None:
        """From a full jug to a clean drum."""
        m = self.m
        self.dish, self.next, self.sauce_hot = dish, None, False
        dish.own_drum()
        m.content.start_dish(dish.n)
        m.cooking.new_dish()
        await self._see_through(dish, "FILL")

    async def carry_on(self, dish: Dish, stage: str) -> None:
        """A dish that was interrupted: finish it when the recovery says so, otherwise throw it away."""
        await self._see_through(dish, stage)

    async def _see_through(self, dish: Dish, stage: str) -> None:
        stop = None
        try:
            if stage == "DISCARD":
                raise DishFault("INTERRUPTED")
            if stage == "FILL":
                self.enter(dish, "FILL")
                with dish.step("fill"):
                    await self.fill_drum(dish)
                stage = "COOK"
            await self.finish_from(dish, stage)
        except DishFault as f:
            stop = await self.discard(dish, f)
        await self.clean_up(dish, stop)

    async def fill_drum(self, dish: Dish) -> None:
        """Extras and sauce. Ends with the empty jug in the tool, outside the cook-head zone."""
        m = self.m
        async with _Use(self, "drum", True):
            if dish.fault:                                             # get rid of the sauce, the rest is not needed
                held = m.store["held"]
                if held and held["kind"] != "jug":
                    await self.put_back()
                if m.jug.state in ("waste", "full", "dosing"):
                    if m.jug.contents > 8:
                        if not m.store["held"]:                        # else it was lifted while the drum was being washed
                            await self.lift_jug(dish)
                        await self.tip(dish, "jug")
                    else:
                        m.jug.set_dirty()
                raise dish.fault
            for part in ("extras", "jug"):
                if part in m.content.parts or part == "extras" and not dish.recipe.get("extras"):
                    continue
                await self.first_load(dish, part)
                if part == "extras":
                    with dish.step("extras"):
                        await self.tip(dish, part)
                        await self.put_back()
                    self.check_empty(dish, part)
                else:
                    with dish.step("jug"):
                        await self.tip(dish, part)
                    self.check_empty(dish, part)

    async def first_load(self, dish: Dish, part: str) -> None:
        """The next thing for the drum into the tool, if it is not there already."""
        held = self.m.store["held"]
        if held and held.get("part") == part and held["phase"] == "lifted":
            return
        if held:
            await self.put_back()
        if part == "jug":
            await self.lift_jug(dish)
            return
        try:
            await self.fetch(dish, part)
        except CupFault as f:
            raise DishFault(f.code, **f.info) from None

    async def finish_from(self, dish: Dish, stage: str) -> None:
        """Cook, add pasta and cheese, mix, pour. Also the entry for a dish that was interrupted (see recovery.py)."""
        m = self.m
        if stage == "COOK":
            self.enter(dish, "COOK")
            await self.cook(dish)
            stage = "SERVE"
        if stage == "SERVE":
            self.enter(dish, "SERVE")
            with dish.step("serve"):
                await self.serve(dish)
        self.enter(dish, "MIX")
        await self.mix(dish)
        while True:                                              # here the wheel is ours, the bowl weighed, the trough parked
            try:
                self.enter(dish, "POUR")
                if await self.pour(dish):
                    return
            finally:
                m.wheel_lock.give("line")
            self.enter(dish, "HOLD")
            await self.get_ready(dish)

    # --- cups -----------------------------------------------------------------------------------------

    def judge_cup(self, type_: str, net: float) -> tuple[str, dict] | None:
        """Does the weight fit what is supposed to be in the cup? None = yes."""
        inv = self.m.inventory
        loads, vessel = inv.loads, inv.vessels
        want = loads[type_]
        slack = vessel[want["cup"]]["tare_tol_g"]
        if abs(net - want["net_g"]) <= want["tol_g"] + slack:
            return None
        if net < min(0.15 * want["net_g"], 25):
            return "CUP_EMPTY", {}
        group = [t for t in loads if vessel[loads[t]["cup"]]["place"] == vessel[want["cup"]]["place"] and t != type_]
        best = min(group, key=lambda t: abs(net - loads[t]["net_g"]))
        if abs(net - loads[best]["net_g"]) <= loads[best]["tol_g"] + slack:
            return "WRONG_CUP", {"looks_like": inv.label(best)}
        return ("CUP_PARTLY_FULL" if net < want["net_g"] else "CUP_TOO_FULL"), {}

    async def fetch(self, dish: Dish, part: str) -> None:
        """Take the right cup out of the counter and weigh it. Tries the next one when it is no good."""
        m, inv = self.m, self.m.inventory
        type_ = dish.recipe[part]
        kind = inv.loads[type_]["cup"]
        slots = dish.r.setdefault("slots", {})
        while True:
            slot = slots.get(part)
            if slot is None or not inv.usable(slot, inv.needs(type_)) or inv.slot(slot).get("type") != type_:
                slots.pop(part, None)
                others = inv.cups(type_, tuple(self.reserved()), last_chance=True)
                if not others:
                    raise CupFault("NO_CUP", label=inv.label(type_))
                slot = slots[part] = others[0]
            dish.save()
            try:
                gross = await m.loader.pick(slot, kind, slot, type=type_, dish=dish.n, part=part)
            except CupFault:
                inv.set_slot(slot, "gone", why="CUP_NOT_FOUND")
                m.notes.show("CUP_NOT_FOUND", slot, slot=slot)
                slots.pop(part)
                self.missed += 1
                if self.missed >= 3:
                    self.missed = 0
                    raise StopFault("CUPS_NOT_FOUND") from None
                continue
            self.missed = 0
            net = gross - self.c["vessels"][kind]["tare_g"]
            wrong = self.judge_cup(type_, net)
            slots.pop(part)
            if wrong:
                code, info = wrong
                m.log(f"cup from {slot}: {net:.0f} g instead of {inv.label(type_)}: {code}")
                self._after_return("used" if code == "CUP_EMPTY" else "blocked", code)
                await self.put_back()
                m.notes.show(code, slot, slot=slot, label=inv.label(type_), grams=round(net), **info)
                continue
            dish.r[part] = {"slot": slot, "type": type_, "loaded": inv.slot(slot)["t"], "gross_g": round(gross, 1),
                            "net_g": round(net, 1)}
            self._after_return("ok", None)
            dish.save()
            return

    def _after_return(self, state: str, why: str | None) -> None:
        """Remember what the cup in the tool will be once it is back in its slot (also needed after a power cut)."""
        self.m.store.put("held", {**self.m.store["held"], "then": state, "why": why})

    async def put_back(self, keep_lid: bool = False) -> None:
        """Bring what is in the tool back to where it belongs: a cup into its slot, the jug onto its scale."""
        m = self.m
        held = m.store["held"]
        await m.loader.place(held["home"], keep_lid)
        if held["kind"] == "jug":
            m.jug.moved_t = m.clock.now()
        elif held["home"] != "E":
            self.cup_is_back(held, m.clock.wall() - held["since"])

    def cup_is_back(self, held: dict, out: float) -> None:
        inv, state, why = self.m.inventory, held.get("then", "blocked"), held.get("why")
        out += inv.slot(held["home"]).get("out_s", 0.0)
        if state == "ok" and out > self.c["loader"]["out_of_cold_max_s"]:
            state, why = "blocked", "OUT_TOO_LONG"
            self.m.notes.show("OUT_TOO_LONG", held["home"], slot=held["home"])
        inv.set_slot(held["home"], state, why=why, out_s=round(out, 1))

    async def lift_jug(self, dish: Dish) -> None:
        """The full jug into the tool. Two scales have weighed it: do they agree?"""
        m, jug = self.m, self.m.jug
        said = await jug.weigh()
        try:
            gross = await m.loader.pick("J", "jug", "J", part="jug", dish=dish.n, type=None)
        except CupFault:
            await sleep(m.clock, 1.0)
            if jug.reading is not None and jug.reading < jug.c["present_g"]:
                m.jug.set_unknown()
                raise StopFault("CUP_LOST", where="at the place of the sauce jug", inside=False) from None
            raise StopFault("JUG_NOT_CAUGHT") from None                # the scale says that it still stands there
        jug.moved_t = m.clock.now()
        await gather(jug.take_zero(), m.loader.to_gate())
        rec = dish.r.setdefault("jug", {})
        rec["lifted_g"] = round(gross, 1)
        differ = abs(gross - said) > self.c["jug"]["cross_g"]
        times = m.store.get("scales_differ", 0) + 1 if differ else 0
        m.store.put("scales_differ", times)
        if differ and not dish.fault:                                 # once can be a splash or a knock, twice is a scale
            dish.fault = DishFault("SCALES_DIFFER", off=round(gross - said), stop="SCALES_DIFFER_AGAIN" if times >= 2 else None)

    async def tip(self, dish: Dish, part: str) -> None:
        """What is in the tool -> into the drum. Leaves with the loader outside the cook-head zone."""
        m, lo, rec = self.m, self.m.loader, dish.r.setdefault(part, {})
        g = lo.geo
        held = m.store["held"]
        kind, gross = held["kind"], held["gross_g"]
        await lo.to_gate()
        m.drum.heat_off()
        await m.drum.tilt_to(m.drum.load)
        await lo.go(g.pour_x, g.pour_y, g.pour_z)
        m.content.begin(part, full_g=gross, home=held["home"])
        m.store.put("held", {**held, "phase": "tipping", "then": "blocked", "why": "CUP_INTERRUPTED"})
        p, v = m.cfg.machine["pour"], self.c["vessels"][kind]
        jug = kind == "jug"
        tare = m.jug.clean_g if jug else v["tare_g"]
        rest_ok = m.jug.rest_ok(m.jug.parts) if jug else v.get("rest_ok_g", p["residue_ok_g"])
        try:
            rest, shakings = await lo.tip(tare, rest_ok, p["jug_deg_s"] / lo.tilt.v if jug else 1.0,
                                           p["jug_hold_s"] if jug else 0.6)
        except StopFault as f:
            if f.code == "DRUM_OFF_LOAD" and not f.info.get("fast"):
                await self._retreat()
            raise
        added = gross - tare - rest                      # the difference of two weighings: the true tare drops out
        rec.update(added_g=round(added, 1), rest_g=round(rest, 1), shakings=shakings)
        m.content.add({part: added})
        if part in SAUCE_C:
            m.cooking.add_food(added, SAUCE_C[part])
        m.store.put("held", {**m.store["held"], "phase": "emptied", "then": "used", "why": None})
        if jug:
            m.jug.emptied(rest <= rest_ok + 10, rest, learn=not m.store.get("scales_differ"))
        elif held["home"] != "E":
            m.inventory.set_slot(held["home"], "used", why=None)
        dish.save()
        await lo.to_gate()

    def check_empty(self, dish: Dish, part: str) -> None:
        """Did enough of it come out?"""
        rec = dish.r[part]
        if part == "jug":
            much = self.m.jug.rest_ok(rec.get("doses_g") or {}) + 10
            if dish.fault:
                raise dish.fault
        else:
            tol = self.m.inventory.loads[rec["type"]]["tol_g"]
            much = tol if self.c["vessels"][self.m.inventory.loads[rec["type"]]["cup"]]["place"] == "small" \
                else max(tol, 0.04 * self.m.content.grams) + 4
        if rec["rest_g"] > much:
            raise DishFault("FOOD_STUCK_IN_CUP", rest=round(rec["rest_g"]))
        if part == "jug" and not self.sauce_amount_ok(dish):
            raise DishFault("SAUCE_AMOUNT", off=round(rec["added_g"] - sum(dish.recipe["jug_g"].values())))

    def sauce_amount_ok(self, dish: Dish) -> bool:
        """What stays in the jug varies. Did the right amount of sauce arrive in the drum, and of every liquid in it? The rest in
        the jug is a mixture of all that was in it."""
        rec, c = dish.r["jug"], self.c["jug"]
        want, pumps = dish.recipe["jug_g"], self.m.cfg.machine["pumps"]
        total, came = sum(want.values()), rec.get("added_g", 0.0)
        if abs(came - total) > total * c["amount_pct"] / 100 + c["amount_g"]:
            return False
        film = rec.get("film_before_g") or {}
        there = {k: rec.get("doses_g", {}).get(k, 0.0) + film.get(k, 0.0) for k in {**want, **film}}
        share = came / max(sum(there.values()), 1.0)
        return all(abs(there[k] * share - g) <= max(0.04 * g, pumps[k]["tol_g"]) + 0.02 * g for k, g in want.items())

    async def _retreat(self) -> None:
        """The drum moves under the loader: cup upright and out, then stop."""
        lo = self.m.loader
        self.m.log("drum leaves the loading position, loader gets out")
        await lo.tilt_to(0)
        await lo.to_gate()

    # --- sauce and jug --------------------------------------------------------------------------------

    async def _prepare_side(self) -> None:
        """Starts the next dish and fills the jug for it."""
        m = self.m
        while True:
            await TICK
            if self.over:
                return
            if self.next is None:
                self._begin_next()
            d, jug = self.next, m.jug
            if d is not None and not d.fault:
                self._look_after(d)
            mine = d is not None and jug.d.get("dish") == d.n and jug.state == "dosing"
            if jug.wet_hoses() and not (mine and not d.fault):         # left over from a dose that was given up
                await self._empty_hoses()
            if d is None or self.is_prepared(d):
                continue
            if not mine and not jug.usable:
                if m.want or m.paused:
                    self.drop(d)
                continue
            if jug.held or not jug.standing:
                continue
            try:
                with d.step("prepare"):
                    await jug.fill(d)
            except DishFault as f:
                if jug.state == "clean":                              # wrong jug, and nothing has been pumped yet
                    m.log(f"sauce for dish {d.n}: {f}")
                    jug.set_dirty()
                    if m.bath.place_of(d.n) is None:
                        self.drop(d)
                    continue
                m.log(f"sauce for dish {d.n} is lost: {f}")
                if jug.state == "dosing":
                    jug.set_waste()
                d.fault = f

    async def _empty_hoses(self) -> None:
        jug = self.m.jug
        try:
            if jug.door_shut and not jug.lines_spoiled and await jug.powered(1.0):
                await jug.draw_back()
        except PumpStopped as p:
            self.m.log(f"a sauce hose could not be emptied: {p.why}")
            await sleep(self.m.clock, 5.0)

    def _look_after(self, d: Dish) -> None:
        """The dish that is being prepared: is its sauce still fresh? And if it is parked: may it go on, or is it to be given up?"""
        m, now = self.m, self.m.clock.now()
        if now - self.looked_t < 1.0:                                  # once per second is enough
            return
        self.looked_t = now
        jug, order = m.jug, m.orders.get(d.r["order"])
        age = m.clock.wall() - jug.d.get("t", 0.0) if jug.d.get("dish") == d.n and jug.state in ("dosing", "full") else 0.0
        if not 0 <= age < jug.c["full_max_s"] or age and jug.age > jug.max_age - 60:
            d.fault = DishFault("SAUCE_STOOD", minutes=round(age / 60))
        elif not d.parked:
            return
        elif order is None or order["s"] != "making":
            d.fault = DishFault("CANCELLED")
        elif m.want and m.want != "loading" or age > jug.c["cups_max_s"]:
            d.fault = DishFault("CUPS_LATE")
        elif self.dish is None and now - max(self.free_t, m.started_t) > self.c["waits"]["no_cups_s"] and m.orders.next() is not None:
            d.fault = DishFault("CUPS_LATE")                           # the others are not to wait for these cups any longer
        elif not m.want and m.used.room(self.baskets_under_way() + 1):
            slots, missing = m.inventory.plan(d.r["dish"], tuple(self.reserved()), now=self.dish is not None)
            if not missing:
                m.log(f"all cups for dish {d.n} are there")
                d.r.pop("parked")
                d.r["slots"] = slots
                d.save()
        if d.fault:
            m.log(f"the sauce of dish {d.n} is thrown away: {d.fault}")

    def _time_to_park(self, order: dict) -> bool:
        """Weigh the sauce of an order that cannot go on yet? Only while the drum is busy for longer than that takes: the loading
        must not wait for it. And not when the jug is so old that it should be changed at this loading."""
        jug, free = self.m.jug, self.forecast.drum_free_at() if self.dish is not None else None
        need = sum(self.c["dose_s"][k] for k in self.m.cfg.recipes["dishes"][order["dish"]]["jug_g"])
        return free is not None and free - self.m.clock.now() > need and jug.age < jug.c["soon_min"] * 60

    def _begin_next(self) -> None:
        """At most one dish may be ahead, and nothing is begun that the machine cannot finish."""
        m = self.m
        m.jug.check_scale()
        if m.want not in (None, "loading") or m.paused or not m.lens.passed or not m.jug.usable or not m.bath.ready or self.todo:
            return
        if m.jug.lines_due or m.jug.door_t is not None:                # hoses must be rinsed; somebody works at the pumps
            return
        if m.wheel.bowls + bool(m.wheel.bowl_ready) == 0:
            self.need_bowl = self.dish is None
            return
        order, complete = m.orders.turn(tuple(self.reserved()), now=True, jug_fits=self._jug_fits)
        if order is None:
            return
        if m.jug.odd:
            m.log("the jug does not weigh what it should weigh with the rest of the last sauce in it: a clean one is needed")
            m.jug.set_dirty()
            return
        foreign = self._foreign(order["dish"])
        if not self._jug_fits(order["dish"]):                           # too much of another sauce in it for this dish
            m.log(f"{foreign:.0f} g of the last sauce are still in the jug: a clean one is needed for order {order['id']}")
            m.jug.set_dirty()                                          # now, so that it is changed at the next loading, whatever that is for
            return
        # Cups missing, somebody about to load, or nowhere to put its basket afterwards: only its sauce for now.
        slots = m.inventory.plan(order["dish"], tuple(self.reserved()), now=True)[0] if complete else {}
        park = not complete or m.want == "loading" or not m.used.room(self.baskets_under_way() + 1)
        if park and not self._time_to_park(order) or not complete and m.inventory.no_new_cups:      # nobody can bring cups now
            return
        d = Dish.new(m, order)
        if park:
            d.r.update(parked=True, slots={})
            m.log(f"dish {d.n}: its sauce is weighed, then it waits for the loading of cups")
        else:
            d.r["slots"] = slots
        m.orders.goes_ahead(order)
        self.next = d
        d.prepare()
        d.enter("PREPARE")
        m.orders.set(order["id"], "making", tries=order["tries"] + 1)

    def _jug_fits(self, dish: str) -> bool:
        return self._foreign(dish) <= self.c["jug"]["foreign_max_g"]

    def _foreign(self, dish: str) -> float:
        """Grams of another sauce that would get into this dish from the jug."""
        return self.m.jug.foreign(self.m.cfg.recipes["dishes"][dish]["jug_g"])

    def baskets_under_way(self) -> int:
        """Baskets that will still come to the stack of used ones."""
        held = self.m.store["held"] or {}
        return len(self.m.bath.baskets()) + (held.get("home") == "E" and held.get("part") != "swim") \
            + sum(self.wants_basket(d) or held.get("part") == "basket" and held.get("dish") == d.n and held["home"] != "E"
                  for d in (self.dish, self.next) if d)

    def drop(self, d: Dish) -> None:
        """Nothing has been used up yet: the order goes back into the queue."""
        o = self.m.orders.get(d.r["order"])
        if o and o["s"] == "making":
            self.m.orders.set(o["id"], "waiting", tries=max(0, o["tries"] - 1))
        d.enter("DROPPED")
        d.forget()
        if self.next is d:
            self.next = None

    # --- the bath -------------------------------------------------------------------------------------

    def _owner(self, b: dict) -> Dish | None:
        return next((d for d in (self.dish, self.next) if d and d.n == b["dish"] and not b.get("bad")), None)

    def wants_basket(self, d: Dish) -> bool:
        held = self.m.store["held"]
        return d.fault is None and not d.parked and (d.stage == "PREPARE" or self._waits_for_basket(d)) and self.m.bath.place_of(d.n) is None \
            and not (held and held.get("part") == "basket")

    def _waits_for_basket(self, d: Dish) -> bool:
        return d.stage in ("FILL", "COOK", "SERVE") and (d is not self.dish or "basket" not in self.m.content.parts)

    async def _bath_side(self) -> None:
        """Baskets into the water at the right moment, and out again when nobody can use them any more."""
        m, bath, lock = self.m, self.m.bath, self.m.loader.lock
        while True:
            await TICK
            if self.over:
                return
            if not lock.free() or self.wanted:
                continue
            for p, b in bath.baskets():
                d = self._owner(b)
                if d is None or bath.left(p) < 0 or d is not self.dish and bath.left(p) < bath.c["lift_early_s"] + 6 \
                        or d is self.dish and not self._waits_for_basket(d):
                    why = "BATH_TOO_LONG" if d or bath.left(p) < 30 else "DISH_GIVEN_UP"
                    async with _Use(self, "bath"):
                        if m.store["held"]:                            # the first load of the next dish waits in the tool
                            await self.put_back()
                        await self.throw_basket(p, why)
                    break
            else:
                p = next((p for p, _ in bath.baskets() if self._time_to_swim(p)), None)
                if p is not None:
                    async with _Use(self, "bath"):
                        with m.step("stroke", bath.basket(p)["dish"]):
                            await m.loader.swim(p, bath.b["strokes"]["lift_mm"])
                        bath.lifted(p)
                    continue
                for d in (self.dish, self.next):
                    if d and not m.store["held"] and self.wants_basket(d) and self.forecast.time_to_dip(d):
                        async with _Use(self, "bath"):
                            await self.dip(d)
                        break

    def _time_to_swim(self, place: str) -> bool:
        """Lift and lower the basket now? When it is due and nobody else needs the loader; when it is late, in any case."""
        m, bath = self.m, self.m.bath
        if not bath.lifts_missing(place) or m.store["held"] or bath.left(place) < 40.0:
            return False
        due, now, trip = bath.lift_due(place), m.clock.now(), self.forecast.typical("stroke") + 4.0
        if due > 0:
            return False
        return due < -bath.c["stroke_late_s"] or not any(a < now + trip and b > now for a, b in self.forecast.busy())

    async def dip(self, d: Dish) -> None:
        """Basket from the counter into the bath."""
        m, bath = self.m, self.m.bath
        try:
            with d.step("dip"):
                await self.fetch(d, "basket")
                place = bath.free_place()
                rec = d.r["basket"]
                await m.loader.place(place, on_down=lambda: bath.put(
                    place, dish=d.n, slot=rec["slot"], type=rec["type"], net_g=rec["net_g"], gross_g=rec["gross_g"]))
        except CupFault as f:
            d.fault = DishFault(f.code, **f.info)

    async def lift_basket(self, place: str) -> dict:
        """Basket out of the water, drained and weighed; it hangs above the bath. Returns what the bath knows."""
        m, bath = self.m, self.m.bath
        b = bath.basket(place)
        try:
            await m.loader.pick(place, "basket", "E", on_lift=lambda: bath.leaving(place), type=b["type"],
                                dish=b["dish"], part="basket", slot=b["slot"])
        except CupFault:
            raise bath.lost(place) from None
        info = bath.taken(place)
        self._after_return("blocked", "BATH_TOO_LONG")
        await m.loader.drip_off()
        return info

    async def throw_basket(self, place: str, why: str) -> None:
        """A basket that will not be used: drained, and with its pasta onto the stack of used baskets."""
        b = self.m.bath.basket(place)
        self.m.log(f"basket in {place} is not used: {why}")
        await self.lift_basket(place)
        self._after_return("blocked", why)
        await self.put_back()
        self.m.notes.show("HOT_BASKET", label=self.m.inventory.label(b["type"]))

    async def basket_to_gate(self, d: Dish) -> None:
        """Wait for the right moment, then bring the drained basket in front of the cook head. The loader stays ours."""
        m, bath, clock = self.m, self.m.bath, self.m.clock
        waste = 0
        while True:
            await TICK
            if d.fault:
                raise d.fault
            place = bath.place_of(d.n)
            if place is None or m.store["held"]:
                continue
            lift = self.forecast.typical("lift")
            begin = max(self.forecast.hot_at(d) - lift, clock.now() + bath.ready_in(place) - 7.0)
            if clock.now() < begin and bath.left(place) > bath.c["lift_early_s"]:
                continue
            async with _Use(self, "serve", True):
                with d.step("lift"):
                    if bath.place_of(d.n) != place or bath.left(place) < 1.5:      # gone while we waited for the loader
                        continue
                    await m.loader.above(place)
                    await until(clock, lambda: bath.ready_in(place) <= 0 or bath.left(place) < 6.0, 600.0)
                    alive = bath.thermometer_alive(place)
                    info = await self.lift_basket(place)
                load = m.inventory.loads[info["type"]]
                rec = d.r["basket"]
                held = m.store["held"]
                lifts_ok = info.get("lifts", 0) >= bath.lifts_needed(info["type"])
                rec.update(dip_s=round(info["hot_s"], 1), in_bath_s=info["in_s"], water_min_c=info["min_c"], lifts=info.get("lifts", 0),
                           water_max_c=info["max_c"], drained_g=held["gross_g"])
                d.save()
                if not alive:
                    raise DishFault("BATH_SENSOR_DEAD", stop=True)
                lo_g, hi_g = bath.c["water_g"]
                if not lo_g <= held["gross_g"] - info["gross_g"] <= hi_g:
                    raise DishFault("BASKET_WEIGHT", off=round(held["gross_g"] - info["gross_g"]))
                late = info["in_s"] > load["dip_max_s"]
                full = info["hot_s"] >= load["dip_s"] and lifts_ok
                if not late and full and await until(
                        clock, lambda: self.sauce_hot or self.forecast.hot_at(d) - clock.now() < 4.0,
                        bath.c["wait_drained_max_s"]):
                    self._after_return("used", None)
                    await m.loader.to_gate()
                    m.loader.lock.owner = "drum"                       # goes on in serve()
                    return
                m.log("the basket could not be used in time" if late or full
                      else "the basket had to come out before its time was full")
                await self.put_back()
                m.notes.show("HOT_BASKET", label=m.inventory.label(info["type"]))
                waste += 1
                if waste > 1:
                    raise DishFault("BATH_TOO_LONG")

    # --- one dish -------------------------------------------------------------------------------------

    async def cook(self, dish: Dish) -> None:
        """Sauce and extras to their temperature, while the loader brings the basket."""
        m, d, r = self.m, self.m.drum, dish.recipe
        cook = r["cook"]
        there = [False]
        self.sauce_hot = False

        def waiting() -> float:
            """How hot the sauce has to be while it waits for its basket."""
            w, place = self.c["waits"], m.bath.place_of(dish.n)
            soon = (m.store["held"] or {}).get("part") == "basket" or place and m.bath.ready_in(place) < w["sauce_rest_s"]
            return self.goal(dish) - 1.0 if soon else w["sauce_rest_c"]

        async def heat():
            await d.tilt_to(d.cook)
            await d.spin(m.cfg.machine["drum"]["rpm_gentle" if cook.get("gentle") else "rpm_cook"])
            known = m.cooking.model.cap / CP_FOOD                     # after a restart the heat model knows less than the journal
            missing = sum(m.content.parts.values()) - known
            if missing > 0.05 * known + 5:
                m.cooking.add_food(missing, 6.0)
            with dish.step("heat"):
                await m.cooking.heat_to(self.goal(dish), cook["sauce_hold_s"], self.share(dish))
            dish.r["sauce"] = {**(dish.r.get("sauce") or {}), "c": round(m.cooking.temperature, 1), "hold_s": cook["sauce_hold_s"]}
            dish.save()
            self.sauce_hot = True
            if not there[0]:
                with dish.step("sauce waits"):
                    # The limit counts from the first time the sauce was hot, also over stops: it dries up meanwhile.
                    dish.r["sauce"].setdefault("t", round(m.clock.wall()))
                    waited = m.clock.wall() - dish.r["sauce"]["t"]
                    await m.cooking.keep(self.c["waits"]["sauce_max_s"] - waited, lambda: there[0], goal=waiting)
                if not there[0]:
                    raise DishFault("NO_BASKET")

        async def loader():
            if m.store["held"]:
                async with _Use(self, "drum", True):
                    with dish.step("return jug"):
                        await self.put_back()
            if self.cheese_first(dish):
                while self.forecast.hot_at(dish) - m.clock.now() > self.forecast.typical("lift"):
                    await TICK
                async with _Use(self, "serve", True):                  # the basket comes later, see serve()
                    if m.store["held"]:
                        await self.put_back()
                    await self.fetch_cheese(dish)
                    m.loader.lock.owner = "drum"
            else:
                await self.basket_to_gate(dish)
            there[0] = True

        try:
            await gather(heat(), loader())
        except BaseException:
            for who in ("serve", "drum"):
                m.loader.lock.give(who)
            raise

    def cheese_first(self, dish: Dish) -> bool:
        """Kitchen test: small cup into the hot sauce, then the pasta."""
        return self.m.cfg.machine["kitchen_tests"]["cheese_before_pasta"] and bool(dish.recipe.get("finish")) \
            and not {"finish", "basket"} & set(self.m.content.parts)

    async def fetch_cheese(self, dish: Dish) -> None:
        """The small cup from the counter to the gate."""
        if (self.m.store["held"] or {}).get("part") != "finish":
            try:
                await self.fetch(dish, "finish")
            except CupFault as f:
                raise DishFault("NO_FINISH", **f.info) from None
        await self.m.loader.to_gate()

    def goal(self, dish: Dish) -> float:
        return float(dish.recipe["cook"]["sauce_c"])

    def share(self, dish: Dish) -> float:
        return self.c["thermal"]["power_share"][dish.recipe["cook"]["power"]]

    async def serve(self, dish: Dish) -> None:
        """Pasta into the drum, and right after it the cheese. In between the drum goes on mixing and stays warm."""
        m, d = self.m, self.m.drum
        gentle = m.cfg.machine["drum"]["rpm_gentle"]
        while m.loader.lock.owner != "drum":                     # after an interruption the loader may be busy elsewhere
            if m.loader.lock.free():
                m.loader.lock.grab("drum")
            else:
                await TICK
        try:
            if self.cheese_first(dish):
                await self.fetch_cheese(dish)
                await self.tip(dish, "finish")
                m.cooking.add_cheese(dish.r["finish"]["added_g"])
                self.check_empty(dish, "finish")
                there = [False]

                async def basket():
                    await self.put_back()
                    m.loader.lock.give("drum")
                    await self.basket_to_gate(dish)
                    there[0] = True

                async def warm():
                    await d.tilt_to(d.cook)
                    await d.spin(m.cfg.machine["drum"]["rpm_gentle"])
                    await m.cooking.keep(self.c["waits"]["sauce_max_s"], lambda: there[0], goal=m.cooking.need + 4.0)
                    if not there[0]:
                        raise DishFault("NO_BASKET")
                await gather(basket(), warm())
            if "basket" not in m.content.parts:
                await self.tip(dish, "basket")
                m.cooking.add_food(dish.r["basket"]["added_g"], (m.bath.temp or 92.0) - 8.0)
                self.check_empty(dish, "basket")
            if not dish.recipe.get("finish") or "finish" in m.content.parts:
                return
            back = [False]

            async def fetch():
                held = m.store["held"]
                if held and held.get("part") != "finish":
                    slot = dish.r.get("slots", {}).get("finish")
                    await self.put_back(bool(slot) and m.lids.half_of(slot) == m.loader.geo.places[held["home"]].lid)
                await self.fetch_cheese(dish)
                back[0] = True

            async def stir():
                await d.tilt_to(d.cook)
                await d.spin(gentle)
                await m.cooking.keep(300.0, lambda: back[0], goal=m.cooking.need + 4.0)

            await gather(fetch(), stir())
            await self.tip(dish, "finish")
            m.cooking.add_cheese(dish.r["finish"]["added_g"])
            self.check_empty(dish, "finish")
        except BaseException:
            for who in ("serve", "drum"):
                m.loader.lock.give(who)
            raise

    async def mix(self, dish: Dish) -> None:
        m, d, r = self.m, self.m.drum, dish.recipe

        async def cup():
            try:
                if m.store["held"]:
                    await self.put_back()
            finally:
                m.loader.lock.give("drum")

        async def drum():
            await d.tilt_to(d.cook)
            await d.spin(m.cfg.machine["drum"]["rpm_gentle" if r["cook"].get("gentle") else "rpm_cook"])

        await gather(self.get_ready(dish, r["cook"]["mix_s"], drum()), cup())

    # --- bowl -----------------------------------------------------------------------------------------

    async def get_ready(self, dish: Dish, mix_s: float = 0.0, start=None) -> None:
        """Keep the dish mixed and warm until a weighed bowl stands at the pour point and the trough is parked. `start`
        brings the drum into the mixing position. Returns holding the wheel."""
        m, cooking = self.m, self.m.cooking
        ready = [False]

        async def bowl_and_trough():
            while True:
                await self._bowl_for(waste=False)
                with dish.step("park trough"):
                    await m.trough.move("park")
                if m.wheel.bowl_ready:
                    return
                await m.trough.move("wash")                       # the window was opened meanwhile: start again
                m.wheel_lock.give("line")

        async def side_work():
            await bowl_and_trough()
            ready[0] = True

        async def warm():
            if start:
                await start
            if mix_s:
                with dish.step("mix"):
                    await cooking.keep(mix_s)
            if not ready[0] or not cooking.hot_enough:
                if dish.stage != "HOLD":
                    self.enter(dish, "HOLD")
                with dish.step("keep warm"):
                    t = m.clock.now()
                    try:
                        await cooking.keep(self.c["waits"]["hold_max_s"] - dish.waited, lambda: ready[0])
                    finally:
                        dish.waited += m.clock.now() - t               # counts on when the pouring is called off
                    if not ready[0]:
                        raise DishFault("NOBODY_TAKES")
                    if not cooking.hot_enough:
                        await cooking.heat_to(cooking.need + 2.0, 0.0, self.c["thermal"]["reheat_share"])

        try:
            await gather(side_work(), warm())
        except BaseException:
            m.wheel_lock.give("line")
            raise

    async def _bowl_for(self, waste: bool) -> None:
        """Take the wheel and bring an empty bowl to the pour point. Returns holding the lock."""
        m = self.m
        while True:
            # First the keeper has to look what a person has changed, otherwise the screen goes on asking for a bowl
            # that was taken long ago.
            if m.wheel_lock.free() and not m.wheel.doubt and (waste or not m.wheel.waiting) and not m.flap.opened:
                m.wheel_lock.grab("line")
                try:
                    if await m.wheel.fetch_bowl():
                        self.need_bowl = False
                        return
                    self.need_bowl = True                      # the wheel keeper now asks for bowls
                    m.wheel_lock.give("line")
                    await until(m.clock, lambda: m.wheel.bowls > 0, 600.0)
                except BaseException:
                    m.wheel_lock.give("line")
                    raise
            await TICK

    async def pour(self, dish: Dish) -> bool:
        """Drum -> bowl. Decides whether the dish may be served (rule 3). False: the window was opened before
        anything had left the drum, so nothing has happened yet."""
        m, r = self.m, dish.r
        cook = m.cooking
        temp = cook.temperature
        expected = m.content.grams - cook.steam_g - self.c["drum_film_g"]
        with dish.step("pour"):
            got = await self._empty_into_bowl(expected)
        if got is None:
            return False
        r.update(temp_final_c=round(temp, 1), temp_max_c=round(cook.t_max or temp, 1), expected_g=round(expected, 1),
                 heat_kj=round(cook.model.energy / 1000), steam_g=round(cook.steam_g, 1),
                 poured_g=round(got, 1), poured=self.poured_at)
        light, heavy = (self.c["bowl"][k] / 100 * expected for k in ("light_pct", "heavy_pct"))
        # After a power cut part of the steam is a guess: as much as that may be missing in addition, but never more than heavy_pct.
        slack = min(cook.unseen_g, heavy - light)
        why = None
        if temp < cook.need:
            why = "TOO_COLD"
        elif not -light - slack <= got - expected <= heavy:
            why = "WEIGHT_OFF"
        elif not self.complete(dish):
            why = "NOT_COMPLETE"
        self._watch_trend(got / expected)
        self._look_for_rest(expected, got, slack)
        r["result"], r["why"] = ("do_not_serve", why) if why else ("ready", None)
        await self._bowl_done(dish)
        return True

    def _look_for_rest(self, expected: float, got: float, slack: float = 0.0) -> None:
        """The drum has turned once more and food is still missing: somebody has to look into the drum before it is washed."""
        if expected - got > self.c["bowl"]["light_pct"] / 100 * expected + slack:
            self.rest_in_drum = StopFault("FOOD_STUCK_IN_DRUM", grams=round(expected - got))

    def complete(self, dish: Dish) -> bool:
        """The last gate of rule 3: does the record itself prove everything that is needed?"""
        r, loads, parts = dish.r, self.m.inventory.loads, self.m.content.parts
        try:
            b = loads[dish.recipe["basket"]]
            bath_ok = b["dip_s"] <= r["basket"]["dip_s"] and r["basket"]["in_bath_s"] <= b["dip_max_s"] \
                and r["basket"]["lifts"] >= self.m.bath.lifts_needed(dish.recipe["basket"])
            sauce_ok = r["sauce"]["hold_s"] >= dish.recipe["cook"]["sauce_hold_s"] and r["sauce"]["c"] >= self.goal(dish) - 3
            doses, aimed = r["jug"]["doses_g"], r["jug"]["aimed_g"]
            pumps = self.m.cfg.machine["pumps"]
            jug_ok = self.sauce_amount_ok(dish) and all(abs(doses[k] - aimed[k]) <= pumps[k]["tol_g"] + 0.1
                                                        for k in dish.recipe["jug_g"])
            return bath_ok and sauce_ok and jug_ok and all(p in parts for p in (*dish.cups, "jug"))
        except (KeyError, TypeError):
            return False

    async def _empty_into_bowl(self, expected: float | None) -> float | None:
        """Tip the drum over the weighed bowl. Returns the grams in the bowl, or None when it was called off before
        anything had run out. The trough is parked and the wheel is ours."""
        m, d = self.m, self.m.drum
        if not m.wheel.bowl_ready:
            return None
        pocket, tare = m.wheel.weighed
        # It may have been weighed long ago. Does it still stand there, alone and empty?
        now = await m.scales.steady("bowl", since=m.clock.now(), spread=3.0, timeout=10.0)
        if not m.wheel.bowl_ready:                                         # the window has been opened meanwhile
            return None
        if abs(now - tare) > self.c["bowl"]["still_there_g"]:
            m.log(f"the bowl at the pour point has changed by {now - tare:.0f} g since it was weighed")
            m.wheel.doubt.add(pocket)
            m.wheel.weighed = None
            self.changed_bowls += 1
            if self.changed_bowls >= 3:                                    # it is not the bowl
                self.changed_bowls = 0
                raise StopFault("SCALE_RESTLESS", scale="bowl scale")
            return None
        self.changed_bowls = 0
        m.content.begin("pour", pocket=pocket)
        m.wheel.set_pocket(pocket, "waste", why="INTERRUPTED")             # until we know better
        self.pour_pocket = pocket
        try:
            d.stop_spin()                                                  # it stands still while the food slides out
            self.poured_at = m.clock.wall()                                # from here on the time runs in which it must be eaten
            await d.tilt_to(d.pour)
        except Refused as why:
            if m.guard.flowing:
                raise
            m.log(f"pouring called off: {why}")
            m.wheel.set_pocket(pocket, "bowl")
            m.content.not_poured()
            d.start_spin(m.cfg.machine["drum"]["rpm_gentle"])
            await d.tilt_to(d.cook)
            return None
        program = m.cfg.machine["drum"]["pour"]
        got = 0.0
        for turn in range(1 + program["repeats"]):
            await sleep(m.clock, program["pause_s"])
            await d.spin(program["rpm"])                                   # and now what still hangs on the blades and the wall
            await sleep(m.clock, program["spin_s"])
            d.stop_spin()
            await sleep(m.clock, 1.5)
            got = await m.scales.steady("bowl", since=m.clock.now(), spread=4.0, timeout=20.0) - tare
            if got > self.c["bowl"]["max_fill_g"]:
                raise StopFault("BOWL_FULL")
            if expected is None:                                           # nobody knows how much it should be: turn again
                continue
            if got >= expected * (1 - self.c["bowl"]["light_pct"] / 100):
                break
            m.log(f"{expected - got:.0f} g are missing in the bowl after turn {turn + 1}")

        async def trough_back():
            await until(m.clock, lambda: d.angle is not None and d.angle > SPILL_DEG + 2, 20.0)
            await m.trough.move("wash")

        await gather(d.tilt_to(d.wash_deg), trough_back())
        m.content.poured()
        m.guard.flowing = False
        return got

    async def _bowl_done(self, dish: Dish) -> None:
        """Name the bowl, before it can move to the window."""
        m, r, pocket = self.m, dish.r, self.pour_pocket
        ok = r["result"] == "ready"
        m.wheel.set_pocket(pocket, "dish" if ok else "waste", dish=r["n"], order=r["order"], label=r["label"],
                           why=r.get("why"), poured=self.poured_at)
        if ok:
            m.orders.set(r["order"], "ready", why=None)
        else:
            m.orders.lost(r["order"], r["why"])
        dish.save()

    def _watch_trend(self, ratio: float) -> None:
        """Slow drift of pumps or scales shows in the weight of the dishes long before one is refused."""
        m = self.m
        t = m.store.get("weight_trend", 1.0)
        t += 0.15 * (ratio - t)
        m.store.put("weight_trend", round(t, 4))
        if abs(t - 1.0) > 0.025:
            m.notes.show("WEIGHT_TREND", pct=round((t - 1) * 100))
        else:
            m.notes.clear("WEIGHT_TREND")

    async def discard(self, dish: Dish, fault: DishFault) -> StopFault | None:
        """The dish cannot be served. Into a bowl marked "do not serve", then wash. Returns the fault that has to
        stop the machine afterwards, if any."""
        m, d, r = self.m, self.m.drum, dish.r
        m.log(f"dish {dish.n} is lost: {fault}")
        d.heat_off()
        self.enter(dish, "DISCARD")
        r["result"], r["why"] = "do_not_serve", fault.code
        r["why_info"] = {k: v for k, v in fault.info.items() if k != "stop"}
        r["temp_max_c"] = None if m.cooking.t_max is None else round(m.cooking.t_max, 1)
        dish.save()
        async with _Use(self, "drum", True):
            if m.store["held"]:
                if m.loader.inside:
                    await m.loader.tilt_to(0)
                    await m.loader.to_gate()
                await self.put_back()
        if m.content.state == "food":
            await self.throw_away(dish)
        else:
            r["result"] = "lost"
            m.orders.lost(r["order"], fault.code)
        stop = fault.info.get("stop")                         # True: with the same message; or the code of another one
        return StopFault(fault.code if stop is True else stop, **r["why_info"]) if stop else None

    async def throw_away(self, dish: Dish) -> None:
        """Food in the drum -> bowl marked "do not serve"."""
        m, d = self.m, self.m.drum
        d.heat_off()
        if d.angle is not None and d.angle < 15:
            await d.tilt_to(d.cook)
        with dish.step("throw away"):
            try:
                while True:
                    await self._bowl_for(waste=True)
                    await m.trough.move("park")
                    known = m.content.certain and m.content.parts
                    expected = m.content.grams - m.cooking.steam_g - self.c["drum_film_g"] if known else None
                    got = await self._empty_into_bowl(expected)
                    if got is not None:
                        break
                    await m.trough.move("wash")
                    m.wheel_lock.give("line")
                dish.r["poured_g"], dish.r["poured"] = round(got, 1), self.poured_at
                if expected:                                       # a lost dish may have steamed for a long time: less exact
                    self._look_for_rest(expected, got, slack=15.0 + 0.2 * expected)
                await self._bowl_done(dish)
            finally:
                m.wheel_lock.give("line")

    # --- afterwards -----------------------------------------------------------------------------------

    async def clean_up(self, dish: Dish, stop: StopFault | None) -> None:
        """Trough back, then wash the drum. Meanwhile the bowl goes to the window and the first load of the next dish comes
        to the gate."""
        m = self.m
        self.enter(dish, "WASH")
        await m.trough.move("wash")
        if self.rest_in_drum:                                          # after Start the recovery washes the drum and closes the record
            await m.drum.tilt_to(m.drum.load)
            raise self.rest_in_drum

        async def wash():
            if m.content.state != "clean":
                with dish.step("wash"):
                    await m.wash.run()
                m.cooking.after_wash()
            await m.drum.tilt_to(m.drum.load)

        async def early():
            """The tool stands ready with the first load when the drum is clean."""
            while m.content.state != "clean":
                await TICK
                d = self.next
                if d is None or d.fault or d.parked or stop or not self.is_prepared(d) or not self._may_start(d) \
                        or self.forecast.drum_free_at() - m.clock.now() > 14.0 or m.store["held"]:
                    continue
                async with _Use(self, "drum", True):
                    part = "extras" if d.recipe.get("extras") else "jug"
                    try:
                        await self.first_load(d, part)
                    except DishFault as f:
                        d.fault = f
                        return
                    await m.loader.to_gate()
                return

        await gather(wash(), early())
        dish.enter("DONE")
        dish.close()
        self.dish, self.free_t = None, m.clock.now()
        if stop:
            raise stop


class Keeper:
    """Looks after the window and the wheel whenever the line does not need them."""

    def __init__(self, m):
        self.m = m

    async def run(self) -> None:
        m = self.m
        while True:
            await TICK
            if not m.wheel_lock.free() or m.flap.opened or m.wheel.doubt and m.io.since("flap_locked") < m.flap.c["settle_s"]:
                continue
            job = self._job()
            if job is None:
                continue
            m.wheel_lock.grab("keeper")
            try:
                await job()
            finally:
                m.wheel_lock.give("keeper")

    def _job(self):
        """What to do with the wheel now, most important first."""
        m, w = self.m, self.m.wheel
        if w.doubt:
            return self.look_what_happened
        if m.trough.place != "wash" or w.waiting:
            return None
        if self._undelivered() is not None:
            return self.deliver
        if m.line.dish is not None and not m.line.need_bowl:         # a dish is coming: have a bowl ready for it
            return self.get_bowl if w.bowls and not w.bowl_ready else None
        if self._empty_pockets() and not (w.shown is not None and w.pocket(w.shown)["s"] in ("none", "double")):
            return self.ask_for_bowl
        return None

    def _undelivered(self) -> int | None:
        """A pocket with a dish that does not stand in the window; good dishes before bad ones."""
        w = self.m.wheel
        full = [i for i in range(w.n) if w.pocket(i)["s"] in ("dish", "waste") and w.shown != i]
        return min(full, key=lambda i: (w.pocket(i)["s"] != "dish", w.pocket(i)["t"])) if full else None

    def _empty_pockets(self) -> list[int]:
        w = self.m.wheel
        return [i for i in range(w.n) if w.pocket(i)["s"] in ("none", "double")]

    async def look_what_happened(self) -> None:
        """The window was open. Weigh the pockets it can have reached: was the dish taken, was a bowl put in?"""
        m, w = self.m, self.m.wheel
        if m.trough.place != "wash":
            await m.trough.move("wash")
        i = min(w.doubt)
        before = w.pocket(i)
        after = await w.inspect(i)
        w.doubt.discard(i)
        if before["s"] in ("dish", "waste"):
            if after in ("dish", "waste"):
                m.log("the bowl is still there")                 # `deliver` brings it back to the window
            else:
                m.bowl_taken(before)

    async def deliver(self) -> None:
        w = self.m.wheel
        i = self._undelivered()
        p = w.pocket(i)
        with self.m.step("present bowl", p.get("dish")):
            await w.go(i, WINDOW, weigh=True)
        self.m.beep(3 if p["s"] == "dish" else 6)
        await w.judge()                                         # what stands at the pour point now?

    async def ask_for_bowl(self) -> None:
        """Turn the next empty pocket to the window."""
        w = self.m.wheel
        here = w.pocket_at(WINDOW) or 0
        await w.go(min(self._empty_pockets(), key=lambda i: (i - here) % w.n), WINDOW)

    async def get_bowl(self) -> None:
        await self.m.wheel.fetch_bowl()
