"""A person working at the simulated machine.

They know only what the screen and the lights say, and what eyes can see. For every alarm they do what the message
in config/messages.yaml tells them, nothing cleverer. If the same alarm keeps coming back they call the technician,
who repairs whatever is broken (Rig.repair). So a fault test shows whether the message leads to the solution.
"""

from ..errors import CommandError

LOOK_EVERY_S = 2.5
CALL_AFTER = 3                  # the same alarm this many times without a finished dish in between


class Person:
    def __init__(self, rig, rng, bowls: bool = True, cups: bool = True):
        self.rig, self.rng = rig, rng
        self.w = rig.world
        self.job = None                 # generator: what they are doing right now; yields seconds
        self.wake = 0.0
        self.away_until = 0.0           # not looking (coffee break)
        self.bowls, self.cups = bowls, cups
        self.did: list[str] = []        # in words, for the fault table
        self.alarms: list[tuple] = []   # (time, code)
        self.told: dict = {}            # code -> title of every message they have seen
        self.again: dict = {}           # alarm code -> how often without a dish in between
        self.dishes_seen = 0
        self.technician = 0
        self.bath_t = -1e9
        self.seen_alarm = None
        self.thrown: list[dict] = []    # full cups that had to be thrown away
        self.refused = 0                # so often in a row the end of loading was refused
        self.taken: list[tuple] = []    # (state shown, bowl)
        self.jug_wanted = False         # the screen has asked for a clean jug
        self.stack_wanted = False       # ... or to take out the used baskets
        rig.after_scan.append(self.tick)

    # --- pace -----------------------------------------------------------------------------------------

    def tick(self, rig) -> None:
        t = self.w.t
        if t < self.wake:
            return
        if self.job is None:
            if t < self.away_until:
                self.wake = t + 1.0
                return
            self.job = self.look()
            if self.job is None:
                self.wake = t + LOOK_EVERY_S
                return
        try:
            self.wake = t + next(self.job)
        except StopIteration:
            self.job = None
            self.wake = t + self.r(0.5, 1.5)

    def r(self, a, b) -> float:
        return self.rng.uniform(a, b)

    def note(self, text: str) -> None:
        if not self.did or self.did[-1] != text:
            self.did.append(text)

    def screen(self) -> dict | None:
        m = self.rig.machine
        return m.snapshot() if m is not None and self.w.mains else None

    def press(self, command, **args) -> str | None:
        """Returns the refusal text, or None when it worked."""
        if self.rig.machine is None:
            return "screen is dark"
        try:
            self.rig.press(command, **args)
        except CommandError as e:
            return str(e)
        return None

    # --- deciding -------------------------------------------------------------------------------------

    def look(self):
        s = self.screen()
        if s is None:
            return None
        for n in s["notes"]:
            self.told[n["code"]] = n["title"]
        if s["question"]:
            self.told[s["question"]["code"]] = s["question"]["title"]
            return self.answer()
        if s["mode"] == "stopped":
            a = s["alarm"] or {"code": "POWER_UP", "title": ""}
            self.told[a["code"]] = a["title"]
            return self.solve(a["code"])
        if s["mode"] == "loading":
            a = s["alarm"]
            if a and a["code"] not in ("POWER_UP", "STOPPED_BY_PERSON") and self.seen_alarm != a["code"]:
                self.seen_alarm = a["code"]                    # it stopped just when "Load cups" was pressed
                self.told[a["code"]] = a["title"]
                self.alarms.append((round(self.w.t, 1), a["code"]))
            return self.load()
        self.seen_alarm = None
        codes = {n["code"]: n for n in s["notes"]}
        if any(c.startswith("JUG_") for c in codes):
            self.jug_wanted = True
        if any(c in codes for c in ("USED_BASKETS_SOON", "USED_BASKETS_FULL", "HOT_BASKET")):
            self.stack_wanted = True
        if "WINDOW_OPEN" in codes and s["clock"] - codes["WINDOW_OPEN"]["since"] > (600 if not self.w.flap_open else 1e9):
            return self.call_technician()                      # it is closed, and the message stays
        if s["mode"] != "ready":
            return None
        if "PUMP_DOOR" in codes and not self.w.pump_door_open and s["clock"] - codes["PUMP_DOOR"]["since"] > 300:
            return self.call_technician()                      # it is closed, and the message stays
        if ("BATH_COLD" in codes or "BATH_SENSOR" in codes) and self.w.t - self.bath_t > 900.0:
            self.bath_t = self.w.t + 600.0                     # the technician needs his time, and then the water, too
            return self.call_technician()
        if "BATH_NO_WATER" in codes:
            return self.bath_water()
        if "TOO_WARM" not in codes and "AIR_HOT" not in codes:
            self.warm_t = self.w.t
        elif self.w.t - self.warm_t > 1800.0:                  # "check the counter": it does not get cold again
            self.warm_t = self.w.t + 3600.0                    # the repaired counter needs its time to get cold
            return self.call_technician()
        if s["window"]["state"] != "none" and not self.w.flap_open:
            return self.visit_window(self.bowls)
        if self.bowls and s["flap"] == "unlocked" and ("BOWLS_LOW" in codes or "BOWL_ODD" in codes):
            b = self.w.window_bowl
            if b is None or b.count != 1:
                return self.visit_window(True)
        jug_first = any(c in codes for c in ("JUG_CHANGE", "JUG_TOUCHED", "JUG_MISSING", "JUG_NOT_EMPTY", "JUG_WRONG"))
        if "LINES_DUE" in codes and not jug_first or "LINES_SOON" in codes and not jug_first and s["dish"] is None and s["next"] is None:
            return self.clean_lines()
        if "BATH_HIGH" in codes and s["dish"] is None:
            return self.bath_overflow()
        for n in s["notes"]:
            if n["code"] in ("SAUCE_LOW", "SAUCE_OLD", "SAUCE_BLOCKED"):
                return self.refill(n["key"], n["code"])
        if self.cups and not s["want"] and self.worth_loading(s, codes):
            return self.ask_for_loading()
        return None

    def worth_loading(self, s, codes) -> bool:
        if "TOO_WARM" in codes and self.w.product > 4.0 or "AIR_HOT" in codes:
            return False                                       # the note says: load only when it is cold again
        if any(c in codes for c in ("JUG_CHANGE", "JUG_TOUCHED", "JUG_OLD", "JUG_MISSING", "JUG_NOT_EMPTY", "JUG_WRONG", "TOO_WARM",
                                    "COLD_UNKNOWN", "CLOCK_WRONG", "USED_BASKETS_FULL")):
            return True
        if "USED_BASKETS_SOON" in codes and s["dish"] is None and s["next"] is None:
            return True
        return "LOAD_NOW" in codes                             # LOAD_CUPS only says what to get ready

    def at_the_door(self):
        """Pulls at the door until its lock gives way."""
        for _ in range(40):
            if self.w.open_door():
                return True
            yield 0.5
        return False

    # --- at the window --------------------------------------------------------------------------------

    def visit_window(self, put: bool):
        w = self.w
        yield self.r(3, 12)
        s = self.screen()
        if s and s["window"]["state"] == "do_not_serve" and not s["window"]["confirmed"]:
            self.press("throw_away")
        for _ in range(40):                                      # pulls at the window until it gives way
            s, light = self.screen(), w.out["ready_light"]       # the last look before reaching in
            m = self.rig.machine
            dish = (m.orders.get(s["window"]["order"]) or {}).get("dish") if s and m and s["window"]["order"] else None
            if w.open_flap():
                break
            yield 0.5
        else:
            return                                               # still locked: later
        shown = s["window"] if s else {"state": "none", "order": None}
        yield self.r(1.0, 2.0)
        there = w.window_bowl
        b = None
        if there is not None and (there.food.mass > 5 or there.count != 1 or shown["state"] == "do_not_serve"):
            b = w.take_bowl()
        if b is not None:
            state = shown["state"] if light or shown["state"] != "ready" else "none"
            self.taken.append((state, b))
            self.rig.monitor.bowl_taken(w, b, state, dish)
        if put:
            yield self.r(1.5, 3.0)
            w.put_bowl(self.rig.make_bowl())
        yield self.r(0.5, 1.5)
        w.close_flap()

    def call_technician(self):
        self.technician += 1
        self.note("calls the technician")
        yield 600.0
        self.rig.repair()
        s = self.screen()
        if s and s["alarm"]:
            yield from self.zero_scales(s["alarm"]["code"])

    def zero_scales(self, code):
        """The technician at a scale: the button is on the alarm page of everything that has to do with scales."""
        if code not in ("WRIST_ZERO", "UNKNOWN_CUP", "JUG_SCALE", "JUG_SCALE_WRONG", "SCALES_DIFFER_AGAIN") or self.w.tool_cup is not None:
            return
        self.w.rack["J"] = None
        yield 5.0
        self.press("scales_zero")

    def bath_water(self):
        """"Look whether the drain tap of the bath is closed ... Press Stop, then Start." """
        self.again["BATH_NO_WATER"] = self.again.get("BATH_NO_WATER", 0) + 1
        if self.again["BATH_NO_WATER"] > 2:
            yield from self.call_technician()
            self.again.clear()
        yield self.r(10, 30)
        self.note("closes the drain tap of the bath")
        self.w.fault.pop("bath_leak", None)
        self.press("stop_now")
        yield 3.0

    # --- sauces and cups ------------------------------------------------------------------------------

    def refill(self, liquid, code):
        """Behind the right door of the counter; the pumps stand still while it is open."""
        yield self.r(10, 40)
        w, p = self.w, self.w.pumps[liquid]
        w.pump_door_open = True
        yield self.r(5, 15)
        if code == "SAUCE_BLOCKED":                            # "check the container, the hose and the pump"
            p.blocked = p.motor.blocked = p.hose_off = False
            self.note(f"checks tube and pump of {liquid}")
            yield 30.0
        w.refill(liquid)
        self.note(f"refills {liquid}")
        if self.rng.random() < 0.3:                            # some press the button first
            self.press("refilled", liquid=liquid)
            yield self.r(2, 20)
            w.pump_door_open = False
            return
        w.pump_door_open = False
        yield self.r(1, 5)
        self.press("refilled", liquid=liquid)

    def clean_lines(self):
        """Page "Clean", "Clean the sauce hoses", and then what the questions on the screen say."""
        yield self.r(5, 20)
        if self.press("clean"):
            return
        s = self.screen()
        while s and s["mode"] == "ready" and s["want"] == "cleaning":        # finishes the present dishes first
            if s["window"]["state"] != "none" and not self.w.flap_open:
                yield from self.visit_window(self.bowls)
            yield 3.0
            s = self.screen()
        if not s or s["mode"] != "cleaning":
            return
        self.note("cleans the sauce hoses")
        self.press("panel", action="clean_lines")
        yield from self.wait_for_panel()
        self.press("panel", action="done")
        yield 3.0

    def wait_for_panel(self):
        for _ in range(400):
            yield 2.0
            s = self.screen()
            if not s or s["mode"] != "cleaning" or not s["question"] and not s["panel"]["busy"]:
                return
            if s["question"]:
                yield from self.hoses(s["question"]["code"])

    def hoses(self, code):
        yield self.r(10, 30)
        self.w.pump_door_open = True
        yield self.r(10, 25)
        for p in self.w.pumps.values():
            p.source = "water" if code == "LINES_WATER" else "tank"
        self.w.pump_door_open = False
        yield self.r(1, 4)
        self.press("answer", choice="done")

    def bath_overflow(self):
        """"Press Load cups ... Clean the overflow pipe ... press Finished, start again" """
        yield self.r(5, 20)
        if self.press("load"):
            return
        for _ in range(200):
            yield 3.0
            s = self.screen()
            if not s or s["mode"] not in ("ready", "loading"):
                return
            if s["mode"] == "loading":
                break
            if s["window"]["state"] != "none" and not self.w.flap_open:          # the dish that was still in the drum
                yield from self.visit_window(self.bowls)

        def do():
            self.w.fault.pop("overflow_blocked", None)
            self.w.bath_kg = min(self.w.bath_kg, self.w.BATH_FULL_KG)
        self.note("cleans the overflow of the bath")
        self.again["BATH_HIGH"] = self.again.get("BATH_HIGH", 0) + 1
        if self.again["BATH_HIGH"] > 2:
            yield from self.call_technician()
        yield from self._at_open_door(do, 60.0)
        yield 1.0
        self.press("load_done")

    def ask_for_loading(self):
        yield self.r(2, 10)
        self.press("load")
        yield 3.0

    def load(self):
        """The loading page is on the screen and one lid is open: first the cups the screen asks for, then what it proposes for the
        free places; used and blocked cups are taken out. A clean jug when it has asked for one, but never while it says that the
        jug holds the sauce of the next dish. The cups were filled before."""
        w = self.w
        s = self.screen()
        plan = {r["slot"]: r["type"] for r in (*s["proposals"], *s["requests"])}
        wish = [r["slot"] for r in s["requests"]]
        order = wish + [x for x in s["slots"] if x not in wish]
        yield self.r(1, 2.5)
        if not (yield from self.at_the_door()):
            return
        yield 1.0
        self.note("loads cups")
        for slot in order:
            s = self.screen()
            if s is None or s["mode"] != "loading":
                return
            here = s["slots"][slot]
            if w.lid[w.half_of(w.spots[slot][0])] < 0.9 or s["held"] == slot:
                continue                                       # cannot be reached
            if here["s"] == "ok" and (slot not in wish or here["type"] == plan[slot]) and w.rack[slot] is not None:
                continue
            if here["s"] == "empty" and slot not in plan and w.rack[slot] is None:
                continue
            old = w.rack[slot]
            if old is not None and old.food.mass > 0.5 * old.net_at_load:
                self.thrown.append({"t": round(w.t), "slot": slot, "type": old.type, "minutes": round((w.t - old.loaded_t) / 60),
                                    "lid_s": round(old.lid_s), "first": old.loaded_t < 1.0, "state": here["s"], "why": w.t and self.rig.machine.inventory.slot(slot).get("why")})
            if w.product > 4.6 or slot not in plan:
                w.rack[slot] = None
                self.press("set_slot", slot=slot, type=None)
                continue
            yield self.r(1.5, 3.0)
            before = w.rack[slot]
            w.put_cup(slot, self.rig.make_cup(plan[slot]))
            if self.press("set_slot", slot=slot, type=plan[slot]):
                w.rack[slot] = before
        if self.jug_wanted and w.tool_cup is None and (self.screen() or s)["jug"]["kept_for"] is None:
            yield self.r(3, 6)
            w.put_cup("J", self.rig.make_jug())
            if not self.press("clean_jug"):
                self.jug_wanted = False
                self.note("brings a clean jug")
        if self.stack_wanted or len(w.used_stack) >= 3:
            yield from self.take_stack()
        yield self.r(0.5, 1.5)
        w.close_door()
        yield 0.5
        why = self.press("load_done")
        self.refused = self.refused + 1 if why else 0
        if self.refused >= 3:                                  # "... does not answer ... call the technician"
            self.refused = 0
            yield from self.call_technician()

    def take_stack(self):
        """Through the wet door."""
        yield self.r(4, 8)
        if self.w.take_used_baskets():
            self.note("takes the used baskets out")
        self.w.stack_lie = False
        self.press("baskets_out")
        self.stack_wanted = False

    def at_food_stuck_in_drum(self):
        w = self.w
        if not (yield from self.at_the_door()):
            return
        yield self.r(30, 60)
        if w.drum.food.mass > 20:
            self.note("spoons food out of the drum")
            w.empty_drum_by_hand()
        w.mess.clear()
        w.close_door()

    def at_used_baskets_no_room(self):
        if not (yield from self.at_the_door()):
            return
        yield from self.take_stack()
        self.w.close_door()

    at_used_baskets_blocked = at_used_baskets_no_room

    # --- when the machine has stopped -----------------------------------------------------------------

    def answer(self):
        """What is in the drum, what in the bath and in the jug? They look."""
        w = self.w
        yield self.r(5, 20)
        code = (self.screen() or {}).get("question") and self.screen()["question"]["code"]
        if code in ("LINES_WATER", "LINES_BACK"):
            yield from self.hoses(code)
            return
        if code == "LENS_AIR":
            self.note("holds the lens air button for 5 seconds")
            w.air_button = True
            yield 5.0
            w.air_button = False
            yield 8.0
            if self.asks("LENS_AIR"):
                self.press("answer", choice="no")
            return
        if code == "LENS_RESET":
            self.note("resets the limit relay")
            w.reset_relay()
            yield 8.0
            if self.asks("LENS_RESET"):
                self.press("answer", choice="no")
            return
        if code == "LENS_CHECK":                               # "does the display show between ... and ... C?"
            low, high = (float(x) for x in self.screen()["question"]["do"][0].split("between ")[1].split(" C")[0].split(" and "))
            self.note("reads the display of the limit relay")
            self.press("answer", choice="yes" if low <= round(w.pot_display) <= high else "no")
            return
        if code in ("OVERHEAT_EMPTY", "OVERHEAT_PEOPLE"):
            ready = w.electrician_here and w.drum.food.mass + w.drum.water < 20
            self.press("answer", choice="yes" if ready else "no")
            return
        if code == "OVERHEAT_NOT_NOW":
            self.press("answer", choice="ok")
            return
        if self.screen() and (self.screen()["question"] or {}).get("arm") == "locked":
            yield from self.secure_arm()
        if self.screen() and (self.screen()["question"] or {}).get("code") == "STATIONS_UNKNOWN":
            if not (yield from self.at_the_door()):
                return
            yield 20.0
            for p in ("B1", "B2"):
                w.rack[p] = None
            w.take_used_baskets()
            w.put_cup("J", self.rig.make_jug())
            w.close_door()
            yield 1.0
            self.note("empties the bath and brings a clean jug")
            self.press("answer", choice="done")
            return
        if self.screen() and (self.screen()["question"] or {}).get("code") == "BASKET_OUT":
            place = self.screen()["question"]["title"].split("place ")[1].split()[0]
            if w.rack[place] is not None:
                if not (yield from self.at_the_door()):
                    return
                yield 20.0
                w.rack[place] = None
                w.close_door()
                yield 1.0
            self.note("sees that the place in the bath is empty")
            self.press("answer", choice="done")
            return
        food = w.drum.food.mass > 40
        choice = "food" if food and self.rng.random() < 0.6 else "empty"
        if food and choice == "empty":
            if not (yield from self.at_the_door()):
                return
            yield 40.0
            w.empty_drum_by_hand()
            w.mess.clear()
            w.close_door()
            yield 1.0
        self.note("looks into the drum" + (" and spoons it out" if food and choice == "empty" else ""))
        self.press("answer", choice=choice)

    def asks(self, code: str) -> bool:
        s = self.screen()
        return bool(s and s["question"] and s["question"]["code"] == code)

    def secure_arm(self):
        """"Do not reach under the arm ... Call the technician." Who then unlocks the doors on the service page."""
        self.technician += 1
        self.note("calls the technician")
        yield 300.0
        self.w.technician_here = True
        self.note("technician secures the arm and unlocks the doors")
        self.press("unlock_arm")
        yield 3.0

    def overheat_test(self):
        """Test S4(a): electrician with extinguisher, one person at the stop button, who presses it when a probe shows 260 C."""
        w = self.w
        w.electrician_here = True
        self.note("starts the overheat test")
        self.press("pause", on=True)
        for _ in range(1200):
            s = self.screen()
            if s and s["mode"] == "ready" and not s["dish"] and not s["next"] and self.press("overheat") is None:
                break
            yield 1.0
        for _ in range(900):
            yield 0.5
            s = self.screen()
            if s and s["question"]:
                yield from self.answer()
            elif s and s["mode"] == "stopped":
                break
            if w.drum.wall > 260.0 and not w.estop:
                self.note("presses the red button because the probe shows 260 C")
                w.estop = True
        self.press("pause", on=False)

    def solve(self, code: str):
        n = len(self.rig.machine.last_dishes) + 1000 * self.rig.boots
        if n != self.dishes_seen:
            self.dishes_seen = n
            if self.rig.machine.last_dishes:
                self.again.clear()
        self.alarms.append((round(self.w.t, 1), code))
        self.again[code] = self.again.get(code, 0) + 1
        yield self.r(4, 15)
        if self.screen() and (self.screen()["alarm"] or {}).get("locked"):         # the screen says so
            self.technician += 1
            self.note("calls the technician")
            yield 300.0
            self.rig.repair()
            self.again.clear()
            self.press("repaired")
        elif self.again[code] >= CALL_AFTER or sum(self.again.values()) >= 3 * CALL_AFTER:
            self.technician += 1
            self.note("calls the technician")
            yield 300.0
            self.rig.repair()
            self.again.clear()
            yield from self.zero_scales(code)
        if self.screen() and (self.screen()["alarm"] or {}).get("arm") == "locked":
            yield from self.secure_arm()
            self.rig.repair()
        act = getattr(self, "at_" + code.lower(), None)
        if act:
            yield from act()
        if self.rig.machine is None:
            return
        yield self.r(1, 3)
        why = self.press("start")
        if why is None:
            self.w.technician_here = False
        if why and "door" in why and "loading" in why:
            self.w.close_door()
        elif why and "emergency" in why:
            self.w.estop = False
        elif why and "overheating" in why:
            yield from self.at_thermostat()

    def _at_open_door(self, what, seconds=20.0):
        """Open the loading door, do something, close it."""
        if not (yield from self.at_the_door()):
            return
        yield seconds
        what()
        self.w.close_door()

    def at_emergency_stop(self):
        yield 5.0
        self.w.estop = False

    def at_door_open(self):
        yield 2.0
        self.w.close_door()

    def at_chain_open(self):
        yield 2.0
        self.w.close_door()
        self.w.estop = False

    def at_thermostat(self):
        """First the air of the lenses; only when that is all right it was the heat."""
        if "lens_air" in self.w.fault:
            yield self.r(20, 60)
            self.note("puts the air pump of the lenses right")
            del self.w.fault["lens_air"]
            yield 3.0
            self.w.reset_relay()
            return
        yield 600.0
        self.note("resets the overheating protection")
        self.w.reset_relay()

    def at_lens_doubt(self):
        self.note("wipes both infrared lenses")

        def do():
            if self.w.fault.pop("pot_dirt", None):
                self.w.pot_glass = 1.0
            if self.w.fault.get("ir_dirt"):
                for k in ("ir_dirt", "ir_shift", "ir_glass"):
                    self.w.fault.pop(k, None)
        yield from self._at_open_door(do, 30.0)

    at_lens_ir = at_lens_no_boil = at_lens_doubt

    def at_lens_air_failed(self):
        yield from self.call_technician()

    def at_overheat_passed(self):
        """Reset at the limit relay, then Start: the machine cools the drum."""
        yield 60.0
        self.w.reset_relay()

    def _power_cycle(self):
        self.note("switches the machine off and on")
        self.rig.power_cut()
        yield 10.0
        self.rig.power_back()
        yield 3.0

    def at_device_lost(self):
        yield from self._power_cycle()

    at_storage = at_device_lost

    def _clear_way(self):
        def do():
            for m in self.w.arm:
                if m.obstacle:
                    m.blocked = m.obstacle = False
        self.note("clears the way of the loader")
        yield from self._at_open_door(do)

    at_axis_blocked = at_axis_not_there = at_homing_failed = _clear_way

    def _free_cup(self):
        def do():
            w = self.w
            if w.tool_cup is not None:
                if not w.lifted:                               # it still stands in its place
                    for s, c in w.rack.items():
                        if c is w.tool_cup:
                            w.rack[s] = None
                w.tool_cup, w.lifted = None, False
            w.grip.push(12.0 - w.grip.mech)
            w.fault.pop("grip_jam", None)
        self.note("takes the cup out of the tool")
        yield from self._at_open_door(do, 40.0)

    at_unknown_cup = at_cup_stuck_in_tool = _free_cup

    def at_cup_lost(self):
        self.note("takes the lost cup out and wipes up")
        yield from self._at_open_door(self.w.mess.clear, 60.0)

    def at_cups_not_found(self):
        """Compare the cups with the picture and correct it."""
        self.note("corrects the picture of the cups")
        self.press("load")
        yield 2.0
        s = self.screen()
        for slot in self.w.slots:
            if self.w.rack[slot] is None and s["slots"][slot]["s"] == "ok":
                self.press("set_slot", slot=slot, type=None)
        yield 20.0

    def at_jug_scale_wrong(self):
        """The jug is the right one, clean and empty."""
        yield from self.call_technician()

    def at_scales_differ_again(self):
        """Nothing lies there and nothing touches it."""
        yield from self.call_technician()

    def at_drive_no_brake(self):
        yield from self.call_technician()

    def at_basket_lost(self):
        """The basket lies somewhere in the bath."""
        def do():
            for p in ("B1", "B2"):
                self.w.rack[p] = None
            self.w.mess.clear()
        self.note("takes the basket out of the bath")
        yield from self._at_open_door(do, 30.0)

    def at_lid_stuck(self):
        def do():
            if self.w.fault.get("lid_block"):                  # something lay in its way
                self.w.fault.pop("lid_stuck", None)
        self.note("looks at the lid")
        yield from self._at_open_door(do, 20.0)

    at_lid_switches = at_lid_stuck

    def at_jug_missing(self):
        def do():
            self.w.put_cup("J", self.rig.make_jug())
        self.note("puts a clean jug in")
        yield from self._at_open_door(do, 10.0)
        self.press("clean_jug")

    def at_wrist_zero(self):
        yield from self._at_open_door(lambda: None)

    def _push_loader_out(self):
        def do():
            w = self.w
            x = w.tcp[0]
            if x > 1340:
                w.x.push(700 - x)
        self.note("pushes the loader out of the cook head by hand")
        yield from self._at_open_door(do, 15.0)

    at_loader_over_drum = _push_loader_out

    def at_drum_off_load(self):
        yield 5.0                                              # "do not press Start before you have looked"

    def _free_wheel(self):
        def do():
            self.w.wheel.blocked = False
        self.note("frees the bowl wheel")
        self.press("throw_away")
        yield 4.0
        if not self.w.open_flap():
            return
        yield 6.0
        do()
        self.w.take_bowl()
        self.w.close_flap()

    at_wheel_blocked = at_wheel_home = _free_wheel

    def at_bowl_full(self):
        yield 5.0                                              # the full bowl comes to the window after Start

    def at_no_water(self):
        self.note("opens the water tap")
        yield 15.0
        if self.w.fault.get("no_water") == "tap":
            del self.w.fault["no_water"]

    def at_water_runs(self):
        self.note("closes the water tap, calls the technician")
        self.w.fault["no_water"] = "closed"
        yield 600.0
        self.technician += 1
        self.w.fault.pop("valve_stuck", None)
        self.w.fault.pop("no_water", None)

    def at_water_too_hot(self):
        self.note("turns the water heater down")
        yield 300.0
        self.w.fault.pop("water_hot", None)

    def at_drain_blocked(self):
        self.note("cleans the strainer of the trough")
        yield from self._at_open_door(lambda: self.w.fault.pop("drain_blocked", None), 60.0)

    def _wipe_lens(self):
        self.note("wipes the lens of the food thermometer")

        def do():
            if self.w.fault.get("ir_dirt"):
                for k in ("ir_dirt", "ir_shift", "ir_glass"):
                    self.w.fault.pop(k, None)
        yield from self._at_open_door(do, 30.0)

    at_ir_broken = at_ir_doubt = _wipe_lens
