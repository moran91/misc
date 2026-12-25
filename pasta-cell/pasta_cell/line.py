"""The dish line: makes one dish after the other and overlaps work where that is safe.

    loader  | fetch kit | tip | return cup, fetch cheese | tip | return cup |        | fetch next kit |
    drum    |  (wash)   |     | dose, heat, hold         |     | mix        | pour   | wash           | load position
    trough  |                                                 | park       |   back |                |
    wheel   |                                                 | bowl ready |        | present        |
"""

from .dish import Dish
from .errors import CupFault, DishFault, Refused, StopFault
from .guard import SPILL_DEG
from .kernel import TICK, gather, sleep, until
from .wheel import WINDOW


class Line:
    def __init__(self, m):
        self.m = m
        self.dish: Dish | None = None           # owns the drum
        self.next: Dish | None = None           # its kit cup is in the tool, or on the way
        self.missed = 0                         # cups in a row that were not where they should be
        self.c = m.cfg.control
        self.need_bowl = False
        self.poured_at = 0.0                    # wall clock when the last bowl was filled
        self.todo = None                        # what the recovery left to do: (dish, stage)

    # --- the loop -------------------------------------------------------------------------------------

    async def run(self) -> None:
        """Until the machine is wanted for something else (loading, cleaning, jogging)."""
        m = self.m
        if self.todo:
            (dish, stage), self.todo = self.todo, None
            await self.carry_on(dish, stage)
        while True:
            if m.want:
                if self.next:
                    await self._give_back(self.next)
                    self.next = None
                if m.wheel_lock.free():
                    return
                await TICK
                continue
            dish, self.next = self.next, None
            if dish is None:
                order = None if m.paused else m.orders.next()
                if order is None:
                    await self._idle()
                    continue
                dish = Dish.new(m, order)
                dish.enter("FETCH_KIT")
                try:
                    with dish.step("fetch kit cup"):
                        await self.fetch(dish, "kit")
                except CupFault as f:
                    self._drop(dish, f)
                    continue
            await self.make(dish)

    async def _idle(self) -> None:
        """Nothing to do: park, and after a while bring the sauces back into the cold."""
        m = self.m
        await TICK
        warm = self.c["dose"]["return_to_cold_min"] * 60
        if warm and m.dosing.lines_warm and m.clock.now() - m.dosing.last_used > warm and m.drum.at_load:
            m.log("long break: sauces go back into the cold containers")
            await m.dosing.all_to_cold()

    def _drop(self, dish, fault) -> None:
        self.m.log(f"dish {dish.n} not started: {fault}")
        dish.enter("DROPPED")

    # --- cups -----------------------------------------------------------------------------------------

    def judge_cup(self, kind: str, type_: str, net: float) -> tuple[str, dict] | None:
        """Does the weight fit what is supposed to be in the cup? None = yes."""
        group = self.m.inventory.kits if kind == "kit" else self.m.inventory.finishes
        slack = self.c["loader"]["tare_tol_g"][kind]
        want = group[type_]
        if net < min(0.15 * want["net_g"], 25):
            return "CUP_EMPTY", {}
        best = min(group, key=lambda t: abs(net - group[t]["net_g"]))
        if best != type_ and abs(net - group[best]["net_g"]) <= group[best]["tol_g"] + slack:
            return "WRONG_CUP", {"looks_like": self.m.inventory.label(best)}
        if abs(net - want["net_g"]) <= want["tol_g"] + slack:
            return None
        return ("CUP_PARTLY_FULL" if net < want["net_g"] else "CUP_TOO_FULL"), {}

    async def fetch(self, dish: Dish, kind: str) -> None:
        """Take a cup of the right type out of the counter and weigh it. Tries the next one when it is no good."""
        m, inv = self.m, self.m.inventory
        type_ = dish.recipe[kind]
        while True:
            slots = inv.cups(type_)
            if not slots:
                raise CupFault("NO_CUP", label=inv.label(type_))
            slot = slots[0]
            try:
                gross = await m.loader.pick(slot, {"kind": kind, "type": type_})
            except CupFault:
                inv.set_slot(slot, "gone", why="CUP_NOT_FOUND")
                m.notes.show("CUP_NOT_FOUND", slot, slot=slot)
                self.missed += 1
                if self.missed >= 3:
                    self.missed = 0
                    raise StopFault("CUPS_NOT_FOUND") from None
                continue
            self.missed = 0
            net = gross - self.c["cup_tare_g"][kind]
            wrong = self.judge_cup(kind, type_, net)
            if wrong:
                code, info = wrong
                m.log(f"cup from {slot}: {net:.0f} g instead of {inv.label(type_)}: {code}")
                self._after_return("used" if code == "CUP_EMPTY" else "blocked", code)
                await self.put_back()
                m.notes.show(code, slot, slot=slot, label=inv.label(type_), grams=round(net), **info)
                continue
            dish.r[kind] = {"slot": slot, "type": type_, "loaded": inv.slot(slot)["t"], "gross_g": round(gross, 1),
                            "net_g": round(net, 1)}
            self._after_return("ok", None)
            return

    def _after_return(self, state: str, why: str | None) -> None:
        """Remember what the cup in the tool will be once it is back in its slot (also needed after a power cut)."""
        self.m.store.put("held", {**self.m.store["held"], "then": state, "why": why})

    async def put_back(self) -> None:
        """Bring the cup in the tool back to its slot."""
        m = self.m
        held = m.store["held"]
        out = held.get("out_s", 0.0) + m.clock.wall() - held["since"]
        state, why = held.get("then", "blocked"), held.get("why")
        await m.loader.place(held["slot"])
        self.cup_is_back(held, state, why, out)

    def cup_is_back(self, held, state, why, out) -> None:
        inv = self.m.inventory
        out += inv.slot(held["slot"]).get("out_s", 0.0)
        if state == "ok" and out > self.c["loader"]["out_of_cold_max_s"]:
            state, why = "blocked", "OUT_TOO_LONG"
            self.m.notes.show("OUT_TOO_LONG", held["slot"], slot=held["slot"])
        inv.set_slot(held["slot"], state, why=why, out_s=round(out, 1))

    async def _give_back(self, dish: Dish) -> None:
        await self.put_back()
        dish.enter("DROPPED")

    def _cup_still_good(self, dish, kind) -> bool:
        m = self.m
        held = m.store["held"]
        out = m.clock.wall() - held["since"] + m.inventory.slot(held["slot"]).get("out_s", 0.0)
        return out < self.c["loader"]["out_of_cold_max_s"] and m.inventory.usable(held["slot"])

    async def tip(self, dish: Dish, kind: str) -> None:
        """Cup in the tool -> food in the drum. Leaves with the loader outside the cook-head zone."""
        m, lo, rec = self.m, self.m.loader, dish.r[kind]
        g = lo.geo
        await lo.to_gate()
        await m.drum.tilt_to(m.drum.load)
        await lo.go(g.pour_x, g.pour_y, g.pour_z)
        held = m.store["held"]
        m.content.begin(kind, full_g=rec["gross_g"], slot=rec["slot"])
        m.store.put("held", {**held, "phase": "tipping", "then": "blocked", "why": "CUP_INTERRUPTED"})
        tare = self.c["cup_tare_g"][kind]
        residue = m.cfg.machine["pour"]["residue_ok_g"] if kind == "kit" else self.c["loader"]["finish_residue_ok_g"]
        try:
            rest, shakings = await lo.tip(tare, residue)
        except StopFault as f:
            if f.code == "DRUM_OFF_LOAD" and not f.info.get("fast"):
                await self._retreat()
            raise
        added = rec["gross_g"] - tare - rest             # the difference of two weighings: the true tare drops out
        rec.update(added_g=round(added, 1), rest_g=round(rest, 1), shakings=shakings)
        m.content.add({kind: added})
        m.store.put("held", {**m.store["held"], "phase": "emptied", "then": "used", "why": None})
        m.inventory.set_slot(rec["slot"], "used", why=None)
        await lo.to_gate()

    async def _retreat(self) -> None:
        """The drum moves under the loader: cup upright and out, then stop."""
        lo = self.m.loader
        self.m.log("drum leaves the loading position, loader gets out")
        await lo.tilt_to(0)
        await lo.to_gate()

    # --- one dish -------------------------------------------------------------------------------------

    async def make(self, dish: Dish) -> None:
        """From a kit cup in the tool to a clean drum. Sets self.next when the next kit was fetched meanwhile."""
        m = self.m
        if not await self._may_start(dish):
            return
        self.dish = dish
        m.orders.set(dish.r["order"], "making", dish=dish.r["dish"], tries=m.orders.get(dish.r["order"])["tries"] + 1)
        dish.own_drum()
        m.content.start_dish(dish.n)
        m.cooking.new_dish()
        stop = None
        try:
            dish.enter("TIP_KIT")
            with dish.step("tip kit"):
                await self.tip(dish, "kit")
            await self.finish_from(dish, "COOK")
        except DishFault as f:
            stop = await self.discard(dish, f)
        await self.clean_up(dish, stop)

    async def carry_on(self, dish: Dish, stage: str) -> None:
        """A dish that was interrupted: finish it when the recovery says so, otherwise throw it away."""
        self.dish = dish
        stop = None
        try:
            if stage == "DISCARD":
                raise DishFault("INTERRUPTED")
            await self.finish_from(dish, stage)
        except DishFault as f:
            stop = await self.discard(dish, f)
        await self.clean_up(dish, stop)

    async def finish_from(self, dish: Dish, stage: str) -> None:
        """Cook, add cheese, mix, pour. Also the entry for a dish that was interrupted (see recovery.py)."""
        m = self.m
        rec = dish.r["kit"]
        kit = m.inventory.kits[rec["type"]]
        short = kit["net_g"] - rec["added_g"]
        if short > max(kit["tol_g"], 0.05 * dish.total_g):
            raise DishFault("FOOD_STUCK_IN_CUP", rest=round(rec["rest_g"]))
        if stage == "COOK":
            dish.enter("COOK")
            await gather(self.cook(dish), self.loader_while_cooking(dish))
            stage = "TIP_FINISH"
        if stage == "TIP_FINISH":
            if dish.recipe.get("finish") and "finish" not in m.content.parts:
                dish.enter("TIP_FINISH")
                await self.add_finish(dish)
            stage = "MIX"
        dish.enter("MIX")
        await self.mix(dish)
        while True:                                              # here the wheel is ours, the bowl weighed, the trough parked
            try:
                dish.enter("POUR")
                if await self.pour(dish):
                    return
            finally:
                m.wheel_lock.give("line")
            dish.enter("HOLD")
            await self.get_ready(dish)

    async def _may_start(self, dish: Dish) -> bool:
        """Before food goes into the drum: is there a bowl, will the window be free, is the cup still cold?"""
        m = self.m
        if m.store["ir_doubt"]:
            raise StopFault("IR_DOUBT", off="?")
        while True:
            if not self._cup_still_good(dish, "kit"):
                m.log("cup was out of the cold for too long before the dish could start")
                await self._give_back(dish)
                return False
            if m.orders.get(dish.r["order"])["s"] != "waiting":                    # cancelled meanwhile
                await self._give_back(dish)
                return False
            jammed = m.wheel.waiting and m.clock.now() - m.wheel.window_since > self.c["waits"]["window_grace_s"]
            bowls = m.wheel.bowl_ready or m.wheel.bowls > 0
            self.need_bowl = not bowls
            if bowls and not jammed:
                return True
            if m.want or m.clock.wall() - m.store["held"]["since"] > self.c["waits"]["cup_in_tool_s"]:
                await self._give_back(dish)
                await until(m.clock, lambda: m.want or (m.wheel.bowls > 0 and not m.wheel.waiting), 3600.0)
                return False
            await TICK

    async def loader_while_cooking(self, dish: Dish) -> None:
        m = self.m
        if m.store["held"]:
            with dish.step("return kit cup"):
                await self.put_back()
        if dish.recipe.get("finish") and "finish" not in m.content.parts:
            await self._fetch_finish(dish)

    async def _fetch_finish(self, dish: Dish) -> None:
        try:
            with dish.step("fetch cheese cup"):
                await self.fetch(dish, "finish")
                await self.m.loader.to_gate()
        except CupFault as f:
            raise DishFault("NO_FINISH", **f.info) from None

    async def cook(self, dish: Dish) -> None:
        m, d, r = self.m, self.m.drum, dish.recipe
        await d.tilt_to(d.cook)
        await d.spin(m.cfg.machine["drum"]["rpm_gentle" if r["cook"].get("gentle") else "rpm_cook"])
        doses = {k: g for k, g in (r.get("doses_g") or {}).items() if k not in m.content.parts}
        sauce = sum(doses.values())
        if m.cooking.model.cap == 0:
            m.cooking.add_food(m.content.grams)
        for k, g in doses.items():
            m.cooking.add_liquid(k, g)
        done = [not doses]

        async def dose():
            if doses:
                with dish.step("add sauces"):
                    await self.dose(dish, doses)
            done[0] = True

        async def heat():
            # Not before some sauce is in: dry pasta would burn on.
            await until(m.clock, lambda: done[0] or m.dosing.flowing > 0.25 * sauce, 60.0)
            with dish.step("heat"):
                await m.cooking.heat_to(self.goal(dish), r["cook"]["hold_s"],
                                        self.c["thermal"]["power_share"][r["cook"]["power"]])

        await gather(dose(), heat())

    def goal(self, dish: Dish) -> float:
        """Cooking target. Raised where the cold cheese would pull the dish too low."""
        m, r = self.m, dish.recipe
        need = m.cooking.need + 2.0
        cap = max(m.cooking.model.cap, 500.0)
        cold = (m.inventory.finishes[r["finish"]]["net_g"] if r.get("finish") else 0) * 2.6
        need += cold * (need - 5.0) / cap
        return min(max(r["cook"]["target_c"], need), 90.0)

    async def dose(self, dish: Dish, wanted: dict) -> None:
        m = self.m
        m.content.begin("doses", wanted=wanted)
        for k, g in wanted.items():
            m.inventory.take(k, g)                             # first the books, then the pump
        got = await m.dosing.dose(wanted)
        m.content.add(got)
        dish.r.setdefault("doses_g", {}).update(got)
        dish.r.setdefault("wanted_g", {}).update(wanted)
        dish.save()

    async def add_finish(self, dish: Dish) -> None:
        m, d = self.m, self.m.drum
        if m.store["held"] and not self._cup_still_good(dish, "finish"):
            await self.put_back()                              # it waited too long in the tool: take another one
        if not m.store["held"]:
            await self._fetch_finish(dish)
        with dish.step("add cheese"):
            await self.tip(dish, "finish")
        m.cooking.add_cheese(dish.r["finish"]["added_g"])
        want = m.inventory.finishes[dish.r["finish"]["type"]]
        if want["net_g"] - dish.r["finish"]["added_g"] > want["tol_g"] + self.c["loader"]["finish_residue_ok_g"]:
            raise DishFault("FOOD_STUCK_IN_CUP", rest=round(dish.r["finish"]["rest_g"]))

    async def mix(self, dish: Dish) -> None:
        m, d, r = self.m, self.m.drum, dish.recipe
        await d.tilt_to(d.cook)
        if not d.turning:
            await d.spin(m.cfg.machine["drum"]["rpm_gentle" if r["cook"].get("gentle") else "rpm_cook"])
        extra = {k: g for k, g in (r.get("after_heat_g") or {}).items() if k not in m.content.parts}

        async def oil():
            if extra:
                with dish.step("add oil"):
                    await self.dose(dish, extra)

        async def cup():
            if m.store["held"]:
                with dish.step("return cheese cup"):
                    await self.put_back()

        await self.get_ready(dish, r["mix_s"], oil(), cup())

    # --- bowl -----------------------------------------------------------------------------------------

    async def get_ready(self, dish: Dish, mix_s: float = 0.0, *others) -> None:
        """Keep the dish mixed and warm until the others are done, a weighed bowl stands at the pour point and the
        trough is parked. Returns holding the wheel."""
        m, cooking = self.m, self.m.cooking
        ready = [False]

        async def bowl_and_trough():
            while True:
                await self._bowl_for(waste=False)
                with dish.step("park trough"):
                    await m.trough.move("park")
                if m.wheel.bowl_ready:
                    return
                await m.trough.move("wash")                       # a hand came in meanwhile: start again
                m.wheel_lock.give("line")

        async def side_work():
            await gather(bowl_and_trough(), *others)
            ready[0] = True

        async def warm():
            if mix_s:
                with dish.step("mix"):
                    await cooking.keep(mix_s)
            if not ready[0] or not cooking.hot_enough:
                if dish.stage != "HOLD":
                    dish.enter("HOLD")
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
            # First the keeper has to look what a hand has changed, otherwise the screen goes on asking for a bowl
            # that was taken long ago.
            if m.wheel_lock.free() and not m.wheel.doubt and (waste or not m.wheel.waiting) and not m.io.get("hand"):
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
        """Drum -> bowl. Decides whether the dish may be served (rule 3). False: a hand came into the window before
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
                 heat_kj=round(cook.model.energy / 1000), poured_g=round(got, 1), poured=self.poured_at)
        tol = self.c["bowl"]["tol_pct"] / 100
        why = None
        if temp < cook.need:
            why = "TOO_COLD"
        elif abs(got - expected) > tol * expected or abs(m.content.grams - dish.total_g) > 0.06 * dish.total_g:
            why = "WEIGHT_OFF"
        self._watch_trend(got / expected)
        r["result"], r["why"] = ("do_not_serve", why) if why else ("ready", None)
        await self._bowl_done(dish)
        return True

    async def _empty_into_bowl(self, expected: float | None) -> float | None:
        """Tip the drum over the weighed bowl. Returns the grams in the bowl, or None when it was called off before
        anything had run out. The trough is parked and the wheel is ours."""
        m, d = self.m, self.m.drum
        if not m.wheel.bowl_ready:
            return None
        pocket, tare = m.wheel.weighed
        m.content.begin("pour", pocket=pocket)
        m.wheel.set_pocket(pocket, "waste", why="INTERRUPTED")             # until we know better
        self.pour_pocket = pocket
        try:
            d.start_spin(m.cfg.machine["drum"]["rpm_gentle"])
            await d.tilt_to(d.pour)
        except Refused as why:
            if m.guard.flowing:
                raise
            m.log(f"pouring called off: {why}")
            m.wheel.set_pocket(pocket, "bowl")
            m.content.not_poured()
            await d.tilt_to(d.cook)
            return None
        got = 0.0
        for attempt in range(4):
            await sleep(m.clock, 1.5)
            got = await m.scales.steady("bowl", since=m.clock.now(), spread=4.0, timeout=20.0) - tare
            if got > self.c["bowl"]["max_fill_g"]:
                raise StopFault("BOWL_FULL")
            if expected is None or got > expected * 0.98 - 4:
                break
            m.log(f"{expected - got:.0f} g still hang in the drum, shaking")
            d.start_spin(m.cfg.machine["drum"]["rpm_cook"])
            await d.tilt_to(d.pour + 12)
            await d.tilt_to(d.pour)
            await sleep(m.clock, 2.0)
        self.poured_at = m.clock.wall()                                    # the bowl is full now; the trough may have to wait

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
        dish.enter("DISCARD")
        r["result"], r["why"] = "do_not_serve", fault.code
        r["why_info"] = {k: v for k, v in fault.info.items() if k != "stop"}
        r["temp_max_c"] = None if m.cooking.t_max is None else round(m.cooking.t_max, 1)
        dish.save()
        if fault.info.get("liquid"):
            m.inventory.block_liquid(fault.info["liquid"], fault.code)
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
        return StopFault(fault.code, **r["why_info"]) if fault.info.get("stop") else None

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
                    got = await self._empty_into_bowl(None)
                    if got is not None:
                        break
                    await m.trough.move("wash")
                    m.wheel_lock.give("line")
                dish.r["poured_g"], dish.r["poured"] = round(got, 1), self.poured_at
                await self._bowl_done(dish)
            finally:
                m.wheel_lock.give("line")

    # --- afterwards -----------------------------------------------------------------------------------

    async def clean_up(self, dish: Dish, stop: StopFault | None) -> None:
        """Trough back, then wash the drum, present the bowl and fetch the next kit cup at the same time."""
        m = self.m
        dish.enter("WASH")
        await m.trough.move("wash")

        async def wash():
            with dish.step("wash"):
                await m.wash.run()
                m.cooking.after_wash()
                await m.drum.tilt_to(m.drum.load)

        async def fetch_next():
            if stop or m.want or m.paused or m.store["held"]:
                return
            order = m.orders.next()
            if order is None or m.wheel.bowls == 0:
                return
            nxt = Dish.new(m, order)
            nxt.enter("FETCH_KIT")
            try:
                with nxt.step("fetch kit cup"):
                    await self.fetch(nxt, "kit")
                    await m.loader.to_gate()
            except CupFault as f:
                self._drop(nxt, f)
                return
            self.next = nxt

        await gather(wash(), fetch_next())
        dish.enter("DONE")
        dish.close()
        self.dish = None
        if stop:
            raise stop


class Keeper:
    """Looks after the window and the wheel whenever the line does not need them."""

    def __init__(self, m):
        self.m = m
        self.asked_empty = False

    async def run(self) -> None:
        m, w = self.m, self.m.wheel
        while True:
            await TICK
            if not m.wheel_lock.free() or m.io.get("hand") or m.io.since("hand") < m.cfg.control["waits"]["hand_settle_s"]:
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
        """A hand was in the window. Weigh the pockets it can have reached: was the dish taken, was a bowl put in?"""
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
