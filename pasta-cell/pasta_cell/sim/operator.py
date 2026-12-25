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
        self.taken: list[tuple] = []    # (state shown, bowl)
        self.load_types = rig.default_cups()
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
            return self.load()
        codes = {n["code"]: n for n in s["notes"]}
        if "HAND_LONG" in codes and not self.w.hand and s["clock"] - codes["HAND_LONG"]["since"] > 600:
            return self.call_technician()
        if s["mode"] != "ready":
            return None
        if s["window"]["state"] != "none" and not self.w.hand:
            return self.visit_window(self.bowls)
        if self.bowls and not self.w.hand and not self.w.wheel.busy and ("BOWLS_LOW" in codes or "BOWL_ODD" in codes):
            b = self.w.window_bowl
            if b is None or b.count != 1:
                return self.visit_window(True)
        for n in s["notes"]:
            if n["code"] in ("SAUCE_LOW", "SAUCE_OLD", "SAUCE_BLOCKED"):
                return self.refill(n["key"], n["code"])
        if self.cups and not s["want"] and any(c in codes for c in ("LOAD_CUPS", "CUP_TOO_OLD", "TOO_WARM", "COLD_UNKNOWN",
                                                                   "CLOCK_WRONG", "OUT_TOO_LONG")) and self.worth_loading(s):
            return self.ask_for_loading()
        return None

    def worth_loading(self, s) -> bool:
        if "TOO_WARM" in {n["code"] for n in s["notes"]} and self.w.product > 4.0:
            return False                                       # the note says: load only when it is cold again
        return any(v["s"] != "ok" for v in s["slots"].values())

    # --- at the window --------------------------------------------------------------------------------

    def visit_window(self, put: bool):
        w = self.w
        yield self.r(3, 12)
        s, light = self.screen(), w.out["ready_light"]           # the last look before reaching in
        shown = s["window"] if s else {"state": "none", "order": None}
        w.put_hand_in()
        yield self.r(0.6, 1.5)
        there = w.window_bowl
        b = None
        if there is not None and (there.food.mass > 5 or there.count != 1 or shown["state"] == "do_not_serve"):
            b = w.take_bowl()
        if b is not None:
            state = shown["state"] if light or shown["state"] != "ready" else "none"
            m = self.rig.machine
            dish = (m.orders.get(shown["order"]) or {}).get("dish") if m and shown["order"] else None
            self.taken.append((state, b))
            self.rig.monitor.bowl_taken(w, b, state, dish)
        if put:
            yield self.r(0.6, 1.8)
            w.put_bowl(self.rig.make_bowl())
        yield self.r(0.2, 0.8)
        w.take_hand_out()

    def call_technician(self):
        self.technician += 1
        self.note("calls the technician")
        yield 600.0
        self.rig.repair()

    # --- sauces and cups ------------------------------------------------------------------------------

    def refill(self, liquid, code):
        yield self.r(10, 40)
        p = self.w.pumps[liquid]
        if code == "SAUCE_BLOCKED":                            # "check the container, the tube and the pump"
            p.blocked = p.motor.blocked = p.hose_off = False
            self.note(f"checks tube and pump of {liquid}")
            yield 30.0
        self.w.refill(liquid)
        self.note(f"refills {liquid}")
        self.press("refilled", liquid=liquid)

    def ask_for_loading(self):
        yield self.r(2, 10)
        self.press("load")
        yield 3.0

    def load(self):
        """The loading page is on the screen: door open, replace every cup that is not marked "ok"."""
        w = self.w
        yield self.r(2, 5)
        if not w.open_door():
            yield 5.0
            return
        yield 1.0
        self.note("loads cups")
        for slot, type_ in self.load_types.items():
            s = self.screen()
            if s is None or s["mode"] != "loading":
                return
            if s["slots"][slot]["s"] == "ok" and s["slots"][slot]["type"] == type_ and w.rack[slot] is not None:
                continue
            if s["held"] == slot:
                continue
            w.rack[slot] = None
            if w.product > 4.6:
                self.press("set_slot", slot=slot, type=None)
                continue
            yield self.r(1.0, 2.5)
            w.put_cup(slot, self.rig.make_cup(type_))
            if self.press("set_slot", slot=slot, type=type_):
                w.rack[slot] = None
        yield self.r(1, 3)
        w.close_door()
        yield 1.0
        self.press("load_done")

    # --- when the machine has stopped -----------------------------------------------------------------

    def answer(self):
        """What is in the drum? They look into it."""
        w = self.w
        yield self.r(5, 20)
        food = w.drum.food.mass > 40
        choice = "food" if food and self.rng.random() < 0.6 else "empty"
        if food and choice == "empty":
            if not w.open_door():
                yield 3.0
                return
            yield 40.0
            w.empty_drum_by_hand()
            w.mess.clear()
            w.close_door()
            yield 1.0
        self.note("looks into the drum" + (" and spoons it out" if food and choice == "empty" else ""))
        self.press("answer", choice=choice)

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
        act = getattr(self, "at_" + code.lower(), None)
        if act:
            yield from act()
        if self.rig.machine is None:
            return
        yield self.r(1, 3)
        why = self.press("start")
        if why and "door" in why:
            self.w.close_door()
        elif why and "emergency" in why:
            self.w.estop = False
        elif why and "overheating" in why:
            yield from self.at_thermostat()

    def _at_open_door(self, what, seconds=20.0):
        """Open the loading door, do something, close it."""
        if not self.w.open_door():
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
        yield 600.0
        self.note("resets the overheating protection")
        self.w.thermostat_ok = True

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
        for slot, cup in self.w.rack.items():
            if cup is None and s["slots"][slot]["s"] == "ok":
                self.press("set_slot", slot=slot, type=None)
        yield 20.0

    def at_wrist_zero(self):
        yield from self._at_open_door(lambda: None)

    def _push_loader_out(self):
        def do():
            w = self.w
            x = w.tcp[0]
            if x > 990:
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
        self.w.put_hand_in()
        yield 6.0
        do()
        b = self.w.window_bowl
        if b is not None and (b.count != 1 or b.food.mass > 5):
            self.w.take_bowl()
        self.w.take_hand_out()

    at_wheel_blocked = at_wheel_home = at_bowl_full = _free_wheel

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
                for k in ("ir_dirt", "ir_shift"):
                    self.w.fault.pop(k, None)
        yield from self._at_open_door(do, 30.0)

    at_ir_broken = at_ir_doubt = _wipe_lens
