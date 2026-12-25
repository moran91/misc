"""From any standstill back to a working machine.

There is only this one way, whatever happened before: first start of the day, emergency stop, door, a device that
was lost, a crash of this program, a power cut. It begins only when a person has pressed Start, and it relies on
nothing but the journal and the sensors. Order (rule 9: first find out, then act):

    1. what is in the drum?       journal; if it cannot tell, a person has to
    2. motors on, loader up and out of the cook-head zone, cup in the tool back to its place (its weight tells how
       much of it went into the drum)
    3. drum: does the angle sensor follow? trough under the funnel, wheel to its mark, weigh every pocket
    4. drum dirty: wash. Dish in the drum: finish it if everything about it is certain and the break was short,
       otherwise into a bowl marked "do not serve"
"""

from .dish import RESUMABLE, Dish
from .errors import StopFault
from .kernel import TICK, sleep


class Recovery:
    def __init__(self, m):
        self.m = m
        self.c = m.cfg.control

    async def run(self) -> None:
        m = self.m
        await self.what_is_in_the_drum()
        self.loader_free_to_move()
        m.say("Motors on")
        await m.power.on()
        m.say("Loader to its starting position")
        await self.loader()
        m.say("Checking the drum")
        await self.drum()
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

    async def what_is_in_the_drum(self) -> None:
        m = self.m
        if m.store.damaged:
            self.memory_damaged()
        if m.content.state == "unknown":
            m.say("Waiting for an answer")
            m.io.set("door_unlock", True)
            answer = await m.ask("DRUM_UNKNOWN", {"empty": "The drum is empty. Start",
                                                    "food": "There is food in it. Start and throw it away"})
            m.io.set("door_unlock", False)
            if answer == "food":
                m.content.start_dish(None)
                m.content.begin("doses")            # an amount nobody knows
            else:
                m.content.set_dirty()               # washed in any case
        m.log(f"drum according to the journal: {m.content.state}, {m.content.parts}, pending {m.content.pending}")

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
        for i in range(m.wheel.n):
            if not st.certain(f"pocket:{i}"):
                m.wheel.set_pocket(i, "unknown")
        for p in m.dosing.pumps.values():
            if not st.certain("line:" + p.name):
                p.set_gap(None)
        done = [r.get("n", 0) for r in m.records.read_all()]
        if st["dish"] and st["dish"]["n"] in done:
            st.put("dish", None)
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
        kind = held["kind"]
        pend = m.content.pending or {}
        if held["phase"] == "tipping" or pend.get("what") == kind:
            gone = pend.get("full_g", held.get("gross_g", w)) - w
            m.log(f"cup from {held['slot']} was being tipped: {gone:.0f} g are missing from it")
            rest = w - self.c["cup_tare_g"][kind]
            if gone < 6:
                m.content.nothing_added()
                if held.get("why") == "CUP_INTERRUPTED":
                    held = {**held, "then": "ok", "why": None}
            else:
                m.content.add({kind: gone})
                held = {**held, "then": "used" if rest < 0.05 * gone + 8 else "blocked",
                        "why": None if rest < 0.05 * gone + 8 else "CUP_INTERRUPTED"}
                self._note_added(kind, gone, rest)
        if held.get("tries", 0) >= 2:                            # its place is occupied, or something else is wrong there
            m.inventory.set_slot(held["slot"], "blocked", why="CUP_INTERRUPTED")
            m.store.put("held", None)
            raise StopFault("UNKNOWN_CUP")
        held = {**held, "phase": "lifted"}
        m.store.put("held", held)
        await m.line.put_back()

    def _note_added(self, kind, gone, rest) -> None:
        r = self.m.store["dish"]
        if r and r.get(kind):
            self.m.store.put("dish", {**r, kind: {**r[kind], "added_g": round(gone, 1), "rest_g": round(rest, 1)}})

    def cup_not_in_tool(self, held: dict) -> None:
        """The journal says there should be one."""
        m = self.m
        if held["phase"] in ("picking", "placing"):              # it stands in its slot
            if held["phase"] == "placing":
                m.line.cup_is_back(held, held.get("then", "blocked"), held.get("why"), 0.0)
        else:
            m.inventory.set_slot(held["slot"], "gone", why="CUP_LOST")
            m.notes.show("CUP_GONE", held["slot"], slot=held["slot"])
            if (m.content.pending or {}).get("what") == held["kind"]:
                m.content.add({})                                # some of it may be in the drum: an uncertain dish
                m.content.begin("doses")
        m.store.put("held", None)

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
            if o["s"] == "making" and o["id"] != mine:
                m.orders.lost(o["id"], "INTERRUPTED")
            elif o["s"] == "ready" and o["id"] not in there:
                m.orders.set(o["id"], "served")

    async def contents(self) -> None:
        m, c = self.m, self.m.content
        rec = m.store["dish"]
        dish = Dish(m, dict(rec)) if rec else None
        self.orphans(dish.r["order"] if dish else None)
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
        if c.state == "dirty":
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

    def judge(self, dish: Dish | None) -> tuple[str, str]:
        """May the dish that waits in the drum be finished? Returns (stage to go on with, reason if not)."""
        m, c = self.m, self.m.content
        if dish is None or not dish.recipe:
            return "DISCARD", "nobody knows what it is"
        if not c.certain:
            return "DISCARD", f"it is not known how much went in ({c.pending})"
        if dish.stage not in RESUMABLE + ("TIP_KIT",):
            return "DISCARD", f"interrupted while {dish.stage}"
        alive = m.store["alive"] or {}
        if alive.get("dish") != dish.n:
            return "DISCARD", "no temperature history"
        pause = m.clock.wall() - alive["t"]
        if not 0 <= pause <= self.c["waits"]["resume_max_s"]:
            return "DISCARD", f"the break was {pause:.0f} s long"
        r = dish.recipe
        if "kit" not in c.parts:
            return "DISCARD", "the cup was not emptied"
        if any(k in c.parts for k in (r.get("doses_g") or {})) and not all(k in c.parts for k in r["doses_g"]):
            return "DISCARD", "some sauces are missing"
        m.cooking.restore(alive, pause)
        if dish.stage in ("TIP_KIT", "COOK"):
            return "COOK", ""
        if r.get("finish") and "finish" not in c.parts:
            return "COOK", ""                                    # warm up again, then the cheese
        return "MIX", ""
