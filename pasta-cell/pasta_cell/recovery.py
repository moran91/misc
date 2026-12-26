"""From any standstill back to a working machine.

There is only this one way, whatever happened before: first start of the day, emergency stop, door, a device that
was lost, a crash of this program, a power cut. It begins only when a person has pressed Start, and it relies on
nothing but the journal and the sensors. Order (rule 9: first find out, then act):

    1. what is in the drum, in the bath, in the jug?     journal; if it cannot tell, a person has to
    2. motors on, loader up (then the lids close) and out of the cook-head zone, cup in the tool back to its place
       (its weight tells how much of it went into the drum); weigh the jug
    3. drum: does the angle sensor follow? trough under the funnel, wheel to its mark, weigh every pocket
    4. drum dirty: wash. Dish in the drum: finish it if everything about it is certain and the break was short,
       otherwise into a bowl marked "do not serve". The dish that was being prepared goes on if its sauce is still there.
"""

from .dish import RESUMABLE, Dish
from .errors import DishFault, StopFault


class Recovery:
    def __init__(self, m):
        self.m = m
        self.c = m.cfg.control

    async def run(self) -> None:
        m = self.m
        m.loader.carrying = False                    # what hangs in the tool is found out by weighing, see loader()
        if m.store["no_brake"]:
            name = m.store["no_brake"]
            m.store.put("no_brake", None)            # pressing Start after this message means: it has been repaired
            raise StopFault("DRIVE_NO_BRAKE", name=name)
        await self.what_is_where()
        self.loader_free_to_move()
        m.say("Motors on")
        await m.power.on()
        m.say("Loader to its starting position")
        await self.loader()
        await self.jug()
        m.say("Checking the drum")
        if m.store["angle_slipped"]:                 # noticed in the same moment as the fault that stopped the machine
            raise StopFault("ANGLE_SLIPPED", angle=round(m.drum.angle or 0))
        await self.drum()
        await m.overheat.cool()
        m.say("Checking the bowls")
        await self.wheel()
        await self.contents()
        if m.store["ir_doubt"]:                      # the wash looks at the food thermometer again
            m.say("Checking the food thermometer")
            await m.wash.run()
            if m.store["ir_doubt"]:
                raise StopFault("IR_DOUBT", off=round(m.store.get("ir_off", 0) - m.store.get("ir_usual", 0)))
        if m.content.state == "clean":
            await m.drum.tilt_to(m.drum.load)

    # --- 1. what do we know? --------------------------------------------------------------------------

    async def what_is_where(self) -> None:
        m = self.m
        if m.store.damaged:
            self.memory_damaged()
        if m.content.state == "unknown":
            answer = await self._ask("DRUM_UNKNOWN", {"empty": "The drum is empty. Start",
                                                      "food": "There is food in it. Start and throw it away"})
            if answer == "food":
                m.content.start_dish(None)
                m.content.begin("unknown")          # an amount nobody knows
            else:
                m.content.set_dirty()               # washed in any case
        if not m.store["stations"]:
            await self._ask("STATIONS_UNKNOWN", {"done": "Bath and used baskets are empty, a clean jug stands in its place. Start"})
            for p in m.bath.places:
                m.store.put("bath:" + p, None)
            m.jug.fresh_one()
            m.used.taken_out()
            m.store.put("stations", True)
        for p, b in m.bath.baskets():
            if b.get("lost"):
                await self._ask("BASKET_OUT", {"done": "The place is empty. Start"}, place=p)
                m.bath.taken(p)
        m.log(f"drum according to the journal: {m.content.state}, {m.content.parts}, pending {m.content.pending}")

    async def _ask(self, code: str, options: dict, **info) -> str:
        m = self.m
        m.say("Waiting for an answer")
        if not m.loader.aside:                       # and it must not move before the answer is known (rule 9)
            m.store.put("arm", code)
        m.doors = True
        try:
            return await m.ask(code, options, **info)
        finally:
            m._lock_doors()

    def memory_damaged(self) -> None:
        """Part of the journal was unreadable. What was written after the damage is certain, nothing else is."""
        m, st = self.m, self.m.store
        m.log("the journal was damaged: cups are blocked, what is not certain is forgotten")
        m.inventory.block_all("MEMORY_LOST")
        m.content.set_unknown()
        if not st.certain("held"):
            st.put("held", None)                             # a cup in the tool will be found by its weight
        elif st["held"]:
            st.put("held", {**st["held"], "then": "blocked", "why": "MEMORY_LOST"})
        if not st.certain("zone"):
            st.put("zone", True)
        if not st.certain("aside"):
            st.put("aside", None)
        for i in range(m.wheel.n):
            if not st.certain(f"pocket:{i}"):
                m.wheel.set_pocket(i, "unknown")
        if not all(st.certain("bath:" + p) for p in m.bath.places) or not st.certain("jug") or not st.certain("used"):
            st.put("stations", None)
        for half in m.lids.halves:                           # how long has it been open? nobody knows
            if not st.certain("lid:" + half) and not m.lids.is_closed(half):
                m.inventory.stood_open(half, 0.0)
            if not st.certain("opened:" + half):             # the cups are blocked anyway (see above)
                st.put("opened:" + half, st.get("opened:" + half, 0.0) + 1e5)
        done = [r.get("n", 0) for r in m.records.read_all()]
        for key in ("dish", "next"):
            if st[key] and st[key]["n"] in done:
                st.put(key, None)
        st.put("last_dish", max([st.get("last_dish", 0)] + done))
        st.put("damaged", None)

    def loader_free_to_move(self) -> None:
        """If the loader stopped above the cook head and the drum has moved since, lifting could catch the drum."""
        m = self.m
        if not m.store.get("zone", m.store.fresh):
            return
        a = m.drum.angle
        if a is None:
            raise StopFault("ANGLE_UNKNOWN")
        if abs(a - m.drum.load) > 5.0:
            m.store.put("zone", False)              # pressing Start after this message means: it has been pushed out
            m.store.fresh = False
            raise StopFault("LOADER_OVER_DRUM")

    # --- 2. loader ------------------------------------------------------------------------------------

    async def loader(self) -> None:
        m, lo = self.m, self.m.loader
        lo.carrying = False                          # homing only ever moves X away from the cook head
        held = m.store["held"]
        if held and held.get("below"):
            await lo.from_below_nozzles(held)
            held = m.store["held"]
        # A cup that was being tipped is turned upright where it is, above the drum, before it is lifted.
        await lo.home(keep_tool=True, upright_first=bool(held and held["phase"] == "tipping"))
        lo.zero = m.store.get("wrist_zero", 0.0)
        w = await m.scales.steady("wrist", since=lo.moved_t) - lo.zero
        if w > lo.c["cup_min_g"]:
            if not held:
                raise StopFault("UNKNOWN_CUP")
            await self.cup_in_tool(held, w)
        elif held:
            self.cup_not_in_tool(held)
        await lo.grip.home(0.5)
        if m.store["wrist_zero"] is None:
            await lo.take_zero()

    async def cup_in_tool(self, held: dict, w: float) -> None:
        """The weight says how much has gone into the drum."""
        m, lo = self.m, self.m.loader
        lo.carrying = True
        part = held.get("part")
        pend = m.content.pending or {}
        for p, b in m.bath.baskets():                            # a basket that was on its way in or out
            if p in (held.get("from"), held.get("to")) and b["slot"] == held.get("slot", held["home"]):
                m.bath.taken(p)
        if held.get("wet") and held["home"] != "E":              # on its way in: it may have touched the water already
            m.inventory.set_slot(held["home"], "empty")
            held = {**held, "slot": held["home"], "home": "E"}
        if held["home"] == "E" and w > self.c["vessels"]["basket"]["tare_g"] + 60 and held["phase"] != "tipping":
            m.notes.show("HOT_BASKET", label=m.inventory.label(held.get("type") or "Pasta"))
        if held["phase"] == "tipping" or pend.get("what") == part:
            gone = pend.get("full_g", held.get("gross_g", w)) - w
            m.log(f"cup of {held['home']} was being tipped: {gone:.0f} g are missing from it")
            jug = held["kind"] == "jug"
            rest = w - (m.jug.clean_g if jug else self.c["vessels"][held["kind"]]["tare_g"])
            empty = rest <= (m.jug.rest_ok(m.jug.parts) + 10 if jug else 0.05 * gone + 8)
            counted = pend.get("what") != part and part in m.content.parts    # stopped just after it had been noted
            if gone < 6 and not counted:
                m.content.nothing_added()
                if held.get("why") == "CUP_INTERRUPTED":
                    held = {**held, "then": "ok", "why": None}
            else:
                if not counted:
                    m.content.add({part: gone})
                held = {**held, "then": "used" if empty else "blocked", "why": None if empty else "CUP_INTERRUPTED"}
                if jug and m.jug.parts:                          # otherwise it had been noted already
                    m.jug.emptied(empty, rest)
                self._note_added(part, gone, rest)
        if held.get("tries", 0) >= 2:                            # its place is occupied, or something else is wrong there
            if held["kind"] == "jug":
                m.jug.set_unknown()
            elif held["home"] != "E":
                m.inventory.set_slot(held["home"], "blocked", why="CUP_INTERRUPTED")
            m.store.put("held", None)
            lo.carrying = False
            raise StopFault("CUP_STUCK_IN_TOOL", slot=held["home"])
        held = {**held, "phase": "lifted", "from": held["home"], "to": None}
        m.store.put("held", held)
        await m.line.put_back()

    def _note_added(self, part, gone, rest) -> None:
        r = self.m.store["dish"]
        if r and r.get(part):
            self.m.store.put("dish", {**r, part: {**r[part], "added_g": round(gone, 1), "rest_g": round(rest, 1)}})

    def cup_not_in_tool(self, held: dict) -> None:
        """The journal says there should be one."""
        m = self.m
        if held["phase"] in ("picking", "placing"):              # it stands in its place
            if held["phase"] == "placing" and held["to"] in m.inventory.slots:
                m.line.cup_is_back(held, 0.0)
            elif held["phase"] == "placing" and held["to"] == "E":
                m.store.update({"held": None, "used": m.used.with_one_more(bool(held.get("full")))})
        else:
            if held["kind"] == "jug":
                m.jug.set_unknown()
            elif held["home"] != "E":
                m.inventory.set_slot(held["home"], "gone", why="CUP_LOST")
                m.notes.show("CUP_GONE", held["home"], slot=held["home"])
            for p, b in m.bath.baskets():
                if b["slot"] == held.get("slot", held["home"]):
                    m.bath.taken(p)
            if (m.content.pending or {}).get("what") == held.get("part"):
                m.content.add({})                                # some of it may be in the drum: an uncertain dish
                m.content.begin("unknown")
        m.store.put("held", None)

    async def jug(self) -> None:
        """Is what the journal says still in the jug? A person may have changed it while the power was off."""
        m, j = self.m, self.m.jug
        j.moved_t = m.clock.now()
        if j.state not in ("dosing", "full", "waste"):
            return
        w = await m.scales.steady("jug", since=j.moved_t, spread=1.5) - j.zero
        nxt = m.store["next"] or {}
        if j.state == "full" and nxt.get("parked") and nxt["n"] == j.d.get("dish"):
            # It has stood on its scale all the time, with the doors open: whatever weighs more or less now was done by somebody.
            off = w - j.d["gross"]
            if abs(off) > j.c["touched_g"]:
                m.log(f"the filled jug weighs {off:+.1f} g more than before the doors were opened: its sauce is not used")
                j.set_unknown(touched=round(off))
            return
        low = j.d["tare"] + j.grams
        want = {}
        for key in ("next", "dish"):
            r = m.store[key]
            if r and r["n"] == j.d.get("dish"):
                want = m.cfg.recipes["dishes"].get(r["dish"], {}).get("jug_g", {})
        high = low + (1.3 * want.get(j.d["pending"], 0) + 20 if j.d.get("pending") else 0)
        if low - 8 <= w <= high + 8 and want:
            return
        m.log(f"the jug weighs {w:.0f} g instead of {low:.0f} g: its contents are not used")
        j.set_unknown()

    # --- 3. drum, trough, wheel -----------------------------------------------------------------------

    async def drum(self) -> None:
        m, d = self.m, self.m.drum
        a = d.angle
        if a is None:
            raise StopFault("ANGLE_UNKNOWN")
        if a < 15:                                               # stopped while pouring: up first
            await d.tilt_to(d.wash_deg)
        await d.prove()
        if m.content.state == "food" and not d.is_at(d.cook):
            await d.tilt_to(d.cook)
        if m.content.state == "food":
            d.start_spin(m.cfg.machine["drum"]["rpm_gentle"])    # nothing should settle and stick
        await m.trough.move("wash")

    async def wheel(self) -> None:
        """Every pocket is weighed: nobody knows what people did while the power was off."""
        m, w = self.m, self.m.wheel
        shown = w.shown
        await w.home()
        for i in [(k * -1) % w.n for k in range(w.n)]:
            if m.orderly and i not in w.doubt:       # it was only stopped for loading cups, and nobody reached in here
                continue
            old = w.pocket(i)
            state = await w.inspect(i)
            if old["s"] in ("dish", "waste") and state in ("none", "bowl", "double"):
                m.bowl_taken(old)
            elif old["s"] == "dish" and m.clock.wall() - old.get("poured", 0) > self.c["waits"]["resume_max_s"] \
                    and i != shown:
                w.set_pocket(i, "waste", **{k: v for k, v in old.items() if k not in ("s", "t", "why")},
                             why="STOOD_TOO_LONG")
                m.orders.set(old.get("order"), "failed", why="STOOD_TOO_LONG")

    # --- 4. the dish ----------------------------------------------------------------------------------

    def orphans(self, mine) -> None:
        """Orders whose dish or bowl does not exist any more."""
        m = self.m
        there = {m.wheel.pocket(i).get("order") for i in range(m.wheel.n) if m.wheel.pocket(i)["s"] == "dish"}
        for o in m.orders.all():
            if o["s"] == "making" and o["id"] not in mine:
                m.orders.lost(o["id"], "INTERRUPTED")
            elif o["s"] == "ready" and o["id"] not in there:
                m.orders.set(o["id"], "served")

    async def contents(self) -> None:
        m, c = self.m, self.m.content
        dish, nxt = (Dish(m, dict(m.store[k])) if m.store[k] else None for k in ("dish", "next"))
        self.orphans({d.r["order"] for d in (dish, nxt) if d})
        self.next_dish(nxt)
        if c.state == "clean" and dish is not None and dish.stage in ("FILL", "PREPARE"):
            if self.sauce_there(dish):                           # nothing has gone in yet: from the beginning
                m.log(f"dish {dish.n} goes on, nothing was in the drum yet")
                m.content.start_dish(dish.n)
                m.cooking.new_dish()
                m.line.todo = (dish, "FILL")
                return
        if c.state == "food":
            stage, why = self.judge(dish)
            m.log(f"dish in the drum: {'goes on with ' + stage if stage != 'DISCARD' else 'is thrown away, ' + why}")
            if dish is None:
                dish = Dish(m, {"n": m.store.get("last_dish", 0) + 1, "order": None, "dish": "?", "label": "Unknown dish",
                                "started": m.clock.wall(), "stage": "POUR"})
                m.store.update({"last_dish": dish.n})
                dish.own_drum()
            m.line.todo = (dish, stage)
            return
        if c.state in ("dirty", "water"):
            m.say("Washing the drum")
            await m.wash.run()
            m.cooking.after_wash()
        if dish is not None:                                     # interrupted before food went in, or after the pour
            if dish.r.get("result") is None:
                poured = dish.stage in ("POUR", "DISCARD")
                alive = m.store["alive"] or {}
                if alive.get("dish") == dish.n and alive.get("t_max"):
                    dish.r["temp_max_c"] = round(alive["t_max"], 1)
                dish.r.update(result="do_not_serve" if poured else "lost", why="INTERRUPTED")
                m.orders.lost(dish.r["order"], "INTERRUPTED")
            dish.close()

    def sauce_there(self, d: Dish) -> bool:
        """Is the sauce of this dish in the jug, and has it not stood there for too long?"""
        j = self.m.jug
        return j.state in ("dosing", "full") and j.d.get("dish") == d.n \
            and 0 <= self.m.clock.wall() - j.d.get("t", 0) < j.c["full_max_s"]

    def next_dish(self, d: Dish | None) -> None:
        """The dish that was being prepared."""
        m, j = self.m, self.m.jug
        if d is not None:
            if self.sauce_there(d):
                m.log(f"the preparation of dish {d.n} goes on")
                m.line.next = d
                return
            if j.d.get("dish") != d.n or j.state not in ("dosing", "full", "waste"):
                m.line.drop(d)                                   # nothing is lost but its basket (see _bath_side)
                return
            d.fault = DishFault("INTERRUPTED")                   # the sauce has to be thrown away through the drum
            m.line.next = d
            return
        if j.state in ("dosing", "full", "waste") and (m.store["dish"] or {}).get("n") != j.d.get("dish"):
            j.set_unknown()                                      # nobody's sauce: a person has to bring a clean jug

    def judge(self, dish: Dish | None) -> tuple[str, str]:
        """May the dish that waits in the drum be finished? Returns (stage to go on with, reason if not)."""
        m, c = self.m, self.m.content
        if dish is None or not dish.recipe:
            return "DISCARD", "nobody knows what it is"
        if not c.certain:
            return "DISCARD", f"it is not known how much went in ({c.pending})"
        if dish.stage not in RESUMABLE:
            return "DISCARD", f"interrupted while {dish.stage}"
        alive = m.store["alive"] or {}
        if alive.get("dish") != dish.n:
            return "DISCARD", "no temperature history"
        pause = m.clock.wall() - alive["t"]
        m.cooking.restore(alive, min(max(pause, 0.0), 3600.0))       # also for a dish that is thrown away: how much has steamed off
        if not 0 <= pause <= self.c["waits"]["resume_max_s"]:
            return "DISCARD", f"the break was {pause:.0f} s long"
        for part, rec in ((p, dish.r.get(p) or {}) for p in c.parts):
            if rec.get("rest_g", 0) > 0.06 * c.parts[part] + 8 and part != "jug" \
                    or part == "jug" and not m.line.sauce_amount_ok(dish):
                return "DISCARD", f"not everything came out of the {part} cup"
        if "jug" not in c.parts:
            return ("FILL", "") if self.sauce_there(dish) else ("DISCARD", "the sauce is lost")
        if dish.recipe.get("extras") and "extras" not in c.parts:
            return "DISCARD", "the extras are missing"
        if "basket" not in c.parts:
            return "COOK", ""                                    # warm up again; the basket may still be in the bath
        if not (dish.r.get("sauce") and dish.r.get("basket", {}).get("dip_s")):
            return "DISCARD", "the record has a gap"
        if dish.recipe.get("finish") and "finish" not in c.parts:
            return "SERVE", ""
        return "MIX", ""
