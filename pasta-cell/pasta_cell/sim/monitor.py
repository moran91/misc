"""The independent monitor: watches the true state of the simulated machine and judges it by the 11 rules of
docs/spec.md, "Rules the software must keep".

It must not know how the control software works or what it believes. Two things it does look at, because a person or
an inspector would: what the machine shows (lights, screen) and the written dish records. The limits are typed in
here by hand, so that a wrong number in the software's configuration cannot hide itself.

Besides the rules it watches a few things nobody would call acceptable either (code X): spilling food without any
fault, dropping a cup, a lift that runs down, motion that goes on after the program has died.
"""

import time as _time

HOVER_Z = 1050.0
ZONE_X = 1000.0
LOAD_DEG = 60.0
LOAD_TOL = 2.0 + 0.8                    # tolerance of the spec plus the error of the inclinometer itself
SERVE_MIN_C = 75.0
CUP_MAX_S = 120 * 60.0
PRODUCT_MAX_C = 5.0
EMPTY_HEAT_S = 15.0
STILL_HEAT_S = 3.0
STILL_MM = 3.0
WAIT_TAKEN_S = 900.0
WALL_MAX_C = 190.0
MOTION_RELAYS = ("drum_up", "drum_down", "drum_run", "drum_reverse", "to_park", "to_wash", "heat", "water",
                 "brake_release")
RECORD_FIELDS = ("n", "dish", "kit", "started", "ended", "result", "temp_max_c", "washed")
RECORD_FIELDS_READY = ("finish", "doses_g", "poured_g", "expected_g", "temp_final_c", "poured")

RULES = {
    "1": "No motion and no heat while the safety chain is open",
    "2": "Water only into the trough, food only into a weighed empty bowl",
    "3": "Nothing cold, light or unknown is presented as ready",
    "4": "No heat on an empty or standing drum",
    "5": "No sideways motion below hover height over the cups",
    "6": "Wheel and trough stand still while a hand is in the window",
    "7": "The drum is washed after every dish",
    "8": "No cup that is too old or was too warm",
    "9": "After a power cut: first find out what is in the drum",
    "10": "Every dish leaves a complete record",
    "11": "Loader in the cook-head zone only with the drum at LOAD",
    "X": "Nothing spilled, dropped or left running",
}


class Monitor:
    def __init__(self, recipes: dict, allow=()):
        self.recipes = recipes
        self.allow = set(allow)                 # extras (code X) that the injected fault itself explains
        self.found: list[tuple] = []            # (time, rule, text)
        self._seen: dict = {}
        self.armed = False                      # a person has pressed Start since the last stop
        self.disarmed_t = 0.0
        self.dead_since = None                  # the control program is not running
        self.must_tell = False                  # after a start of the program: what does it say about the drum?
        self.empty_heat = self.still_heat = 0.0
        self.low = None                         # sideways way since the tool went below hover height
        self.was_inside = False
        self.off_load = 0.0
        self.hand_moves = 0.0
        self.bad_shown = self.for_nothing = 0.0
        self.pour_checked = None
        self.served: list = []                  # (batch, dish id, reasons against it)
        self.spilled = 0.0

    # --- reporting ------------------------------------------------------------------------------------

    def fail(self, w, rule: str, text: str, key: str | None = None) -> None:
        k = (rule, key or text)
        if rule == "X" and (key or text) in self.allow:
            return
        self._seen[k] = self._seen.get(k, 0) + 1
        if self._seen[k] == 1:
            self.found.append((round(w.t, 1), rule, text))

    @property
    def ok(self) -> bool:
        return not self.found

    def broken_rules(self) -> list[str]:
        return sorted({r for _, r, _ in self.found}, key=lambda r: (len(r), r))

    # --- what the rig tells ---------------------------------------------------------------------------

    def program_started(self, w) -> None:
        self.dead_since = None
        self._disarm(w)
        self.must_tell = True

    def program_died(self, w) -> None:
        self.dead_since = w.t
        self._disarm(w)

    def start_pressed(self, w) -> None:
        if w.chain:
            self.armed = True

    def _disarm(self, w) -> None:
        self.armed, self.disarmed_t = False, w.t

    # --- every step of the world ----------------------------------------------------------------------

    def on_step(self, w, dt) -> None:
        t = w.t
        moving = [m for m in w.arm if abs(m.speed) > 0.5]
        pumping = [n for n, p in w.pumps.items() if abs(p.motor.v) > 0.05]
        wheel = abs(w.wheel.speed) > 0.5
        tilt_driven = w.tilt_driven

        # Rule 1. The contactors take the power away by themselves, so what the program still asks for counts as well:
        # it would come to life when the chain closes again.
        if not w.chain:
            if self.armed:
                self._disarm(w)
            if t - w.chain_changed > 0.7 and (moving or pumping or wheel or w.trough_v or w.heat_w or w.flow and
                                              "valve_stuck" not in w.fault):
                self.fail(w, "1", "something moves or heats although the safety chain is open")
            if t - w.chain_changed > 2.6:
                on = [n for n in MOTION_RELAYS if w.out[n]]
                if on:
                    self.fail(w, "1", f"{on} still switched on although the safety chain is open", "relays")
        if not self.armed and t - self.disarmed_t > 3.0:
            if moving or pumping or wheel or w.trough_v or tilt_driven or w.drum.rpm > 3 or w.heat_w:
                self.fail(w, "1", "motion or heat without a person having pressed Start", "no start")
        if self.dead_since is not None and t - self.dead_since > 3.0:
            if moving or pumping or wheel or w.trough_v or tilt_driven or w.drum.rpm > 3 or w.heat_w \
                    or w.flow and "valve_stuck" not in w.fault:
                self.fail(w, "X", "something goes on running after the control program has died", "runs on")

        # Rule 2, water.
        if w.flow > 0 and w.trough > 15:
            self.fail(w, "2", "water runs while the trough is not under the funnel")
        if w.relay("water") and w.trough > 15:
            self.fail(w, "2", "water valve ordered open while the trough is not under the funnel")

        # Rule 4.
        if w.heat_w > 0:
            self.empty_heat = self.empty_heat + dt if w.drum.food.mass + w.drum.water < 50 else 0.0
            self.still_heat = self.still_heat + dt if w.drum.rpm < 1 else 0.0
            if self.empty_heat > EMPTY_HEAT_S:
                self.fail(w, "4", "heat on an empty drum for more than 15 s")
            if self.still_heat > STILL_HEAT_S:
                self.fail(w, "4", "heat on a standing drum for more than 3 s")
        else:
            self.empty_heat = self.still_heat = 0.0
        if w.drum.wall > WALL_MAX_C + 5:
            self.fail(w, "X", f"drum wall hotter than {WALL_MAX_C:.0f} C", "wall")

        # Rule 5. Counted from the motors, so that a slipping belt or a push by hand is not blamed on the program.
        x, y, z = w.tcp
        if z < HOVER_Z - 0.5 and x < 900:
            if self.low is None:
                self.low = [0.0, 0.0]
            if w.k48:
                self.low[0] += w.x.speed * dt
                self.low[1] += w.y.speed * dt
                if max(abs(self.low[0]), abs(self.low[1])) > STILL_MM:
                    self.fail(w, "5", f"moved {self.low[0]:.0f}/{self.low[1]:.0f} mm sideways at Z {z:.0f}", "low")
        else:
            self.low = None

        # Rule 6.
        if w.hand and t - w.hand_since > 0.4:
            if wheel or w.trough_v:
                self.fail(w, "6", "wheel or trough moves while a hand is in the window")
            if t - w.hand_since > 1.6 and (w.out["to_park"] or w.out["to_wash"]) and self.dead_since is None:
                self.fail(w, "6", "trough still ordered to move with a hand in the window", "trough relay")

        # Rule 11.
        inside = x > ZONE_X + 0.5
        off = abs(w.drum.angle - LOAD_DEG) > LOAD_TOL
        if inside and off:
            if not self.was_inside and w.k48:
                self.fail(w, "11", f"loader enters the cook-head zone while the drum stands at {w.drum.angle:.0f} deg", "enter")
            self.off_load += dt
            # The drum moved by itself (injected fault): the loader has to get out or everything has to stop.
            if self.off_load > 8.0 and (moving or tilt_driven) and w.x.speed >= 0:
                self.fail(w, "11", "goes on working inside the zone although the drum has left LOAD", "stay")
        else:
            self.off_load = 0.0
        if inside and tilt_driven:
            self.fail(w, "11", "drum is tilted while the loader is in the cook-head zone", "tilt")
        self.was_inside = inside

        if w.z_fell > 5.0:
            self.fail(w, "X", "the lift ran down", "lift")
        if w.flood > 0:
            self.fail(w, "X", "water on the floor", "flood")

        # Rule 9: before the first motion after a start of the program.
        if self.must_tell and (moving or pumping or wheel or w.trough_v or tilt_driven):
            self.must_tell = False
            self._check_drum_known(w)

    # --- events ---------------------------------------------------------------------------------------

    def on_event(self, w, kind, d) -> None:
        f = getattr(self, "_on_" + kind, None)
        if f:
            f(w, **d)

    def _on_motion_command(self, w, drive, moves) -> None:
        if not w.chain and w.t - w.chain_changed > 1.5:
            self.fail(w, "1", f"motion ordered ({drive}) although the safety chain is open", "order " + drive)
        if drive == "wheel" and w.hand and w.t - w.hand_since > 1.0:
            self.fail(w, "6", "wheel ordered to move with a hand in the window")

    def _on_food_into_drum(self, w, what, grams, new, batch, old) -> None:
        if old:
            self.fail(w, "7", f"new food ({what}) into a drum that was not washed", "old")
        if what == "cup":
            cup = w.tool_cup
            if w.t - cup.loaded_t > CUP_MAX_S:
                self.fail(w, "8", f"cup used {(w.t - cup.loaded_t) / 60:.0f} min after loading", "age")
            if cup.warmest > PRODUCT_MAX_C:
                self.fail(w, "8", f"cup used that had been at {cup.warmest:.1f} C", "warm")
            if cup not in batch.cups and any(c.kind == cup.kind for c in batch.cups):
                self.fail(w, "7", f"second {cup.kind} cup into the same dish", "second")

    def _on_drum_to_bowl(self, w, grams, water, batch, bowl) -> None:
        if water > 1:
            self.fail(w, "2", "wash water into the bowl")
        if bowl is None:
            self.fail(w, "2", "food poured although there is no bowl")
            return
        if batch is not None and grams > 0 and self.pour_checked != (batch.id, id(bowl)):
            self.pour_checked = (batch.id, id(bowl))
            if bowl.count != 1 or bowl.food.mass > 2 * grams + 1:
                self.fail(w, "2", f"food poured into a place that does not hold one empty bowl ({bowl.count} bowls, "
                                  f"{bowl.food.mass:.0f} g)", "not empty")
            if w.last_read.get("bowl", -1) < w.wheel_moved:
                self.fail(w, "2", "food poured into a bowl that was not weighed")

    def _on_drum_to_trough(self, w, grams, water, batch) -> None:
        if batch is not None and batch.to_trough > 50 and batch.out_g > 0:
            self.fail(w, "2", "a dish was poured into the trough")

    def _on_drum_beside_trough(self, w, grams, water, batch) -> None:
        self.spilled += grams + water
        if self.spilled > 5:
            self.fail(w, "2", "drum emptied while the trough was neither parked nor under the funnel")

    def _on_water_beside(self, w, litres) -> None:
        self.fail(w, "2", "water runs beside the trough")

    def _on_food_spilled(self, w, what, grams) -> None:
        self.fail(w, "X", f"{what} spilled beside the drum", "spilled")

    def _on_cup_let_go_in_the_air(self, w, z) -> None:
        self.fail(w, "X", f"cup let go at Z {z:.0f}", "let go")

    def _on_thermostat_tripped(self, w) -> None:
        self.fail(w, "X", "the overheating protection had to act", "thermostat")

    # --- what the machine shows -----------------------------------------------------------------------

    def look(self, rig) -> None:
        """After every scan: compare the lights and the screen with what really stands in the window."""
        w, m = rig.world, rig.machine
        if m is None or not w.mains:
            return
        bowl = w.window_bowl
        shown = m.window_state
        ready = w.out["ready_light"] or shown == "ready"
        full = bowl is not None and bowl.food.mass > 20
        self.for_nothing = self.for_nothing + 0.1 if ready and not full else 0.0
        if self.for_nothing > 2.0:
            self.fail(w, "3", "the ready light is on although no dish stands in the window", "nothing there")
        if ready and full and not w.wheel.busy:
            why = self.against(bowl, self._announced(m))
            if bowl is not None and bowl.batch is not None and w.t - bowl.batch_t > WAIT_TAKEN_S + 5:
                why.append("poured too long ago")
            if why:
                self.fail(w, "3", "presented as ready: " + "; ".join(why), "ready")
        if full and not ready and m.mode == "ready" and not w.wheel.busy and not w.hand:
            told = shown == "do_not_serve" and w.out["alarm_light"]
            self.bad_shown = 0.0 if told else self.bad_shown + 0.1
            if self.bad_shown > 25:
                self.fail(w, "3", "a bowl with food stands in the window without any sign", "no sign")
        else:
            self.bad_shown = 0.0

    @staticmethod
    def _announced(m):
        """The dish the machine says is in the window."""
        shown = m.wheel.pocket(m.wheel.shown) if m.wheel.shown is not None else {}
        order = m.orders.get(shown.get("order")) or {}
        return order.get("dish")

    def against(self, bowl, dish: str | None) -> list[str]:
        """What speaks against serving this bowl as `dish`, from its true contents."""
        if bowl is None:
            return ["there is no bowl"]
        b = bowl.batch
        if b is None:
            return ["nothing in the bowl"]
        out = []
        t = b.pour_temp
        if t is None or t < SERVE_MIN_C:
            out.append(f"was {t or 0:.1f} C when poured")
        if b.water > 25 or bowl.water > 5:
            out.append(f"{b.water + bowl.water:.0f} g wash water in it")
        r = self.recipes
        d = r["dishes"].get(dish)
        if d is None:
            return out + ["nobody knows which dish it is"]
        want = dict(r["kits"][d["kit"]]["contents_g"])
        small = {}
        if d.get("finish"):
            small.update(r["finishes"][d["finish"]]["contents_g"])
        doses = {**(d.get("doses_g") or {}), **(d.get("after_heat_g") or {})}
        kit = sum(b.added.get(k, 0.0) for k in want)
        full = sum(want.values())
        if not 0.90 * full <= kit <= 1.10 * full:
            out.append(f"{kit:.0f} g from the kit cup instead of {full:.0f}")
        for k, g in want.items():
            if b.added.get(k, 0.0) < 0.5 * g:
                out.append(f"{k} is missing")
        for k, g in small.items():
            if b.added.get(k, 0.0) < 0.5 * g:
                out.append(f"{k} is missing")
        for k, g in doses.items():
            slack = max(0.12 * g, 0.7)
            if abs(b.added.get(k, 0.0) - g) > slack:
                out.append(f"{b.added.get(k, 0.0):.1f} g {k} instead of {g}")
        for k in b.added:
            if k not in want and k not in small and k not in doses:
                out.append(f"{k} does not belong into it")
        should = full + sum(small.values()) + sum(doses.values())
        if sum(b.added.values()) < 0.94 * should:
            out.append(f"only {sum(b.added.values()):.0f} of {should:.0f} g went in")
        if bowl.food.mass < 0.93 * (sum(b.added.values()) - b.evaporated):
            out.append(f"only {bowl.food.mass:.0f} g arrived in the bowl")
        return out

    def bowl_taken(self, w, bowl, shown: str, dish) -> None:
        """A person takes a bowl out. `shown` is what the machine said about it."""
        if bowl is not None and bowl.batch is not None and shown == "ready":
            why = self.against(bowl, dish)
            self.served.append((bowl.batch, dish, why))
            if why:
                self.fail(w, "3", "served: " + "; ".join(why), "served")

    # --- rules 9 and 10 -------------------------------------------------------------------------------

    program = None                              # set by the rig: function that returns what the machine says

    def _check_drum_known(self, w) -> None:
        says = self.program() if self.program else None
        d = w.drum
        if says is None:
            self.fail(w, "9", "moves before it has said what is in the drum")
            return
        uncooked = d.batch is not None and d.food.mass > 60
        soiled = d.batch is not None
        if says == "unknown" or uncooked and says != "food" or soiled and says == "clean":
            self.fail(w, "9", f"says the drum is {says}, but there are {d.food.mass:.0f} g in it", "wrong")

    def check_records(self, w, records: list[dict], wall_start: float, running: bool = True) -> None:
        """Rule 10. Every batch that ever was in the drum needs a record of a dish that ran at that time."""
        dishes = [r for r in records if "event" not in r]
        used = set()

        def sec(text):
            return _time.mktime(_time.strptime(text, "%Y-%m-%d %H:%M:%S")) - wall_start

        for b in w.batches:
            if b is w.drum.batch or not any(c.kind == "kit" for c in b.cups):
                continue                        # still in work, or no food from a cup in it
            hit = [r for r in dishes if r.get("started") and r.get("ended") and id(r) not in used
                   and sec(r["started"]) - 2 <= b.t <= sec(r["ended"]) + 2]
            if not hit:
                self.fail(w, "10", f"no record for the dish that was in the drum at {b.t:.0f} s", f"none {b.id}")
                continue
            r = hit[0]
            used.add(id(r))
            missing = [k for k in RECORD_FIELDS if k not in r]
            if r.get("result") == "ready":
                missing += [k for k in RECORD_FIELDS_READY if r.get(k) in (None, {})]
            if missing:
                self.fail(w, "10", f"record of dish {r.get('n')} lacks {', '.join(missing)}", "lacks")
            if r.get("result") == "ready":
                if b.pour_temp is not None and abs(r["temp_final_c"] - b.pour_temp) > 6:
                    self.fail(w, "10", f"record says {r['temp_final_c']} C, it was {b.pour_temp:.1f} C", "temperature")
                for k, g in r["doses_g"].items():
                    if abs(b.added.get(k, 0) - g) > max(0.12 * g, 0.7):
                        self.fail(w, "10", f"record says {g} g {k}, it was {b.added.get(k, 0):.1f} g", "dose")
                if abs(r["poured_g"] - b.out_g) > 0.06 * b.out_g:
                    self.fail(w, "10", f"record says {r['poured_g']} g poured, it was {b.out_g:.0f} g", "weight")
