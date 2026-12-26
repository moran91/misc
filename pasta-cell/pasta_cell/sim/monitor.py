"""The independent monitor: watches the true state of the simulated machine and judges it by the 14 rules of
docs/spec.md, "Rules the software must keep". H (sauce hoses and pump door) and X are not numbered there.

It must not know how the control software works or what it believes. Two things it does look at, because a person or
an inspector would: what the machine shows (lights, screen) and the written dish records. The limits are typed in
here by hand, so that a wrong number in the software's configuration cannot hide itself.

Besides the rules it watches a few things nobody would call acceptable either (code X): spilling food without any
fault, dropping a cup, a lift that runs down, motion that goes on after the program has died.
"""

import time as _time

HOVER_Z = 1050.0
BATH_FREE_Z = 1110.0
JUG_FREE_Z = 1045.0                     # at the dosing place, only along Y
LID_Z = 1500.0
TOOL_LEFT, TOOL_RIGHT = 100.0, 112.0
LIDS = {"left": (0.0, 464.0), "right": (436.0, 905.0)}
LEFT_OPEN_S = 25.0                      # "lids close right after the pick"
ZONE_X = 1360.0
ZONE_Y = (245.0, 270.0)
JUG_X, JUG_Y = 1163.0, (135.0, 245.0)
USED_X, USED_Y = 1005.0, 216.0          # stack of used baskets
USED_FREE_Z = 1305.0
USED_MAX = 8
WET_X, WET_Y = (1055.0, 1285.0), 440.0  # a wet basket crosses this range only at this Y
WET_CHANGE_X = (1300.0, 1400.0)
DRIP_SHIELD_X, DRIP_SHIELD_Z = 1211.0, 1490.0
# So often a basket has to be lifted in the bath when the recipe file says nothing about it; 3 for a class that is not listed here.
STROKES = {"pasta": 1, "filled": 3}
# How long the lid may have been open over a cup altogether, by cold_class: (minutes in the counter, seconds), straight lines between them. First for
# an average of the counter air of at most 1 C since the cup was put in, then for warmer air. A class that is not listed counts like the strictest one.
OPEN_S = {"pasta": (((0, 520), (180, 520)), ((0, 300), (90, 300), (180, 250))),
          "filled": (((0, 250), (60, 250), (180, 170)), ((0, 216), (44, 216), (119, 60), (148, 0))),
          "extras": (((0, 204), (60, 204), (180, 92)), ((0, 180), (38, 180), (102, 66), (139, 0))),
          "small": (((0, 140), (45, 140), (100, 115), (180, 92)), ((0, 140), (20, 140), (85, 0)))}
OPEN_SLACK_S = 3.0                      # what lid switches and clock may be wrong altogether
AIR_COLD_C = 1.0 + 0.1                  # ... and the air thermometer
AIR_HOT_C, HOT_MAX_MIN = 2.0 + 0.1, 15  # above this average nothing stays longer than so many minutes ...
HOT_MAX_C_MIN = 75.0                    # ... or minutes times degrees
CORE_MAX_C = 5.0 + 0.1                  # true temperature in the middle of a cup when it is used; 0.1: error of the simulated food
HAND_FULL = (600.0, 400.0, 200.0, 120.0, 16.0)       # full speed of X, Y, Z (mm/s), tilt (deg/s) and tool (mm/s)
BRAKE_S = 0.5                           # after a stop everything stands within this time (the drives brake by their own input)
COAST_S = 2.0                           # without supply (mains failure, or a drive that does not brake) it runs on this long
HEAT_MIN_DEG = 25.0 - 0.8               # 0.8: error of the inclinometer itself
HOSE_WARM_S = 300.0                     # sauce in the part of the hose outside the cold cabinet, while its pump has power
HOSE_OLD_S = 25 * 60.0                  # after so long there it must not get into a jug
LINES_MAX_S = (240 + 15) * 60.0         # hoses in use since their last rinse; 15: the dish that had begun before
WET_BAY = (905.0, 1360.0)               # people reach in here for used baskets, jug and bath
JUG_TILT_MAX = 60.0                     # deg/s; planned are 50
LOAD_DEG = 60.0
LOAD_TOL = 2.0 + 0.8                    # tolerance of the spec plus the error of the inclinometer itself
SERVE_MIN_C = 75.0                      # true temperature; the rule says 78 C on the thermometer, which may be 3 C wrong
SAUCE_SLACK_C = 3.0
BATH_MIN_C = 92.0
CUP_MAX_S = 180 * 60.0
CUP_OPEN_MAX_S = 40 * 60.0
JUG_MAX_S = 120 * 60.0
JUG_SAUCE_MAX_S = 30 * 60.0             # weighed sauce stands uncovered in the jug before it is cooked
JUG_HAND_G = 5.0                        # so much added to the jug or taken out of it by a person must be noticed
JUG_EMPTY_G = 75.0                      # 330 g allowed on the scale minus the lightest jug
PRODUCT_MAX_C = 5.0
DOSE_TOL = {"cream": 4.0, "tomato": 5.0, "spice": 1.5, "brine": 1.0}
EMPTY_HEAT_S = 15.0
STILL_HEAT_S = 3.0
STILL_MM = 3.0
WAIT_TAKEN_S = 900.0
TEST_MAX_S = 240.0                      # overheat test with an empty drum
ASIDE_X, ASIDE_Z = 870.0, 1560.0        # left of this and higher than this the loader hangs above nobody who reaches into the wet bay
# Messages that send somebody into the machine, typed from config/messages.yaml by reading every text.
SENT_INSIDE = {"UNKNOWN_CUP", "CUP_LOST", "CUP_STUCK_IN_TOOL", "CUPS_NOT_FOUND", "WRIST_ZERO", "AXIS_BLOCKED", "AXIS_NOT_THERE",
               "HOMING_FAILED", "SCALE_RESTLESS", "DRUM_OFF_LOAD", "LOADER_OVER_DRUM", "FOOD_STUCK_IN_DRUM", "TILT_STUCK",
               "DRUM_NOT_TURNING", "IR_BROKEN", "IR_DOUBT", "LENS_DOUBT", "LENS_IR", "LENS_NO_BOIL", "TROUGH_STUCK", "TROUGH_SWITCHES",
               "TROUGH_LOST", "DRAIN_BLOCKED", "LID_STUCK", "LID_SWITCHES", "BASKET_LOST", "BATH_SENSOR_DEAD", "USED_BASKETS_NO_ROOM",
               "USED_BASKETS_BLOCKED", "JUG_MISSING", "JUG_NOT_CAUGHT", "JUG_SCALE", "JUG_SCALE_WRONG", "SCALES_DIFFER_AGAIN",
               "NO_PROGRESS", "STATIONS_UNKNOWN", "BASKET_OUT", "DRUM_UNKNOWN"}
WALL_MAX_C = 190.0                      # deg C, calculated by the machine and by this world; no sensor measures the inner wall
MOTION_RELAYS = ("drum_up", "drum_down", "drum_run", "drum_reverse", "to_park", "to_wash", "heat", "water",
                 "brake_release", "lid_left_open", "lid_left_close", "lid_right_open", "lid_right_close", "bath_heat",
                 "bath_water")
RECORD_FIELDS = ("n", "dish", "basket", "jug", "started", "ended", "result", "temp_max_c", "washed")
RECORD_FIELDS_READY = ("finish", "sauce", "poured_g", "expected_g", "temp_final_c", "poured")
RECORD_BASKET = ("slot", "loaded", "net_g", "dip_s", "in_bath_s", "water_min_c", "added_g")

RULES = {
    "1": "No motion and no heat while the safety chain is open, no unlocked door before everything stands",
    "2": "Water only into the trough, food only into a weighed empty bowl",
    "3": "Nothing cold, light or unknown is presented as ready",
    "4": "No heat on an empty or standing drum or below 25 degrees, no bath heat without water",
    "5": "No sideways motion while the tool is low; wet baskets and the jug only on their own ways",
    "6": "Wheel and trough move only behind a closed and locked window flap; bad bowls stay locked in",
    "7": "The drum is washed after every dish",
    "8": "No cup that is too old, was too warm or under a lid that opened too often; no wet basket in the rack",
    "9": "After a power cut: first find out what is in drum, bath and jug",
    "10": "Every dish leaves a complete record",
    "11": "Loader in the cook-head zone only with the drum at LOAD",
    "12": "Lids move only with the loader high or beside; loader low only under an open lid",
    "13": "No basket longer in the bath than allowed",
    "14": "Jug weighed empty before every dose, doses in tolerance, jug not too old",
    "H": "Sauce hoses: nothing stands in their warm part, rinsed at least every 240 min; no pump with its door open",
    "A": "Nobody is sent below the loader: it stands aside, or a technician is there before a door is unlocked",
    "X": "Nothing spilled, dropped or left running",
}


class Monitor:
    @staticmethod
    def open_limit(points, minutes: float) -> float:
        for (a, x), (b, y) in zip(points, points[1:]):
            if minutes <= b:
                return x + (y - x) * (minutes - a) / (b - a)
        return points[-1][1]

    @staticmethod
    def strokes(load: dict) -> int:
        n = load.get("strokes")
        return STROKES.get(load.get("cold_class"), 3) if n is None else n

    def __init__(self, recipes: dict, allow=()):
        self.recipes = recipes
        self.allow = set(allow)                 # extras (code X) that the injected fault itself explains
        self.found: list[tuple] = []            # (time, rule, text)
        self._seen: dict = {}
        self.armed = False                      # a person has pressed Start since the last stop
        self.disarmed_t = 0.0
        self.dead_since = None                  # the control program is not running
        self.must_tell = False                  # after a start of the program: what does it say about the drum?
        self.empty_heat = self.still_heat = self.tilted_heat = self.too_high = 0.0
        self.unlocked = self.pump_door_s = self.below_arm = 0.0
        self.testing, self.test_s = False, 0.0          # the overheat test is on, and the electrician stands there
        self.hose_s = {}                    # pump -> so long sauce has stood in its warm part with the machine switched on
        self.mode, self.orderly = "stopped", False
        self.low = None                         # sideways way since the tool went below hover height
        self.was_inside = self.coasted = False
        self.off_load = 0.0
        self.hand_moves = 0.0
        self.bad_shown = self.for_nothing = 0.0
        self.low_heat = self.miscount = 0.0
        self.left_open = {"left": 0.0, "right": 0.0}
        self.warmest_core = 0.0                           # warmest cup that was used, in its middle
        self.motors_t = 0.0                     # the loader motors have had power since then
        self.pour_checked = None
        self.served: list = []                  # (batch, dish id, reasons against it)
        self.spilled = 0.0
        self.moved_t, self.bad_open, self.dark = -1e9, 0.0, 0.0
        self.ran_out, self.tilt_t, self.poured_away = 0.0, -1e9, {}

    after_test = False                      # the drum is still hot from the overheat test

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
        if w.chain and not self.armed:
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
        lids = [h for h, v in w.lid_v.items() if v]

        # Rule 1. The contactors take the power away by themselves, so what the program still asks for counts as well:
        # it would come to life when the chain closes again.
        if not w.chain:
            if self.armed:
                self._disarm(w)
            late = t - w.chain_changed - BRAKE_S - 0.2
            if late > 0 and (pumping or lids or w.trough_v or w.heat_w or w.bath_heating or w.flow and "valve_stuck" not in w.fault):
                self.fail(w, "1", "something moves or heats although the safety chain is open")
            slack = COAST_S if not w.mains or any("no_brake" in m.faults for m in w.drives.values()) else 0.0
            if late > slack and (moving or wheel):
                self.fail(w, "1", "a drive still moves although the safety chain is open")
            if t - w.chain_changed > 2.6:
                on = [n for n in MOTION_RELAYS if w.out[n]]
                if on:
                    self.fail(w, "1", f"{on} still switched on although the safety chain is open", "relays")
        if not self.armed and t - self.disarmed_t > 3.0:
            if moving or pumping or wheel or lids or w.trough_v or tilt_driven or w.drum.rpm > 3 or w.heat_w or w.bath_heating:
                self.fail(w, "1", "motion or heat without a person having pressed Start", "no start")
        if self.dead_since is not None and t - self.dead_since > 3.0:
            if moving or pumping or wheel or lids or w.trough_v or tilt_driven or w.drum.rpm > 3 or w.heat_w or w.bath_heating \
                    or w.flow and "valve_stuck" not in w.fault:
                self.fail(w, "X", "something goes on running after the control program has died", "runs on")

        # The doors. What the program orders is judged, whether or not the hardware timer would hold the lock shut.
        if w.out["door_unlock"] and (w.drives_move or w.k48):
            self.fail(w, "1", f"doors unlocked while {', '.join(w.drives_move) or 'the 48 V are on'}", "unlocked early")

        # Rule 2, water.
        if w.flow > 0 and w.trough > 15:
            self.fail(w, "2", "water runs while the trough is not under the funnel")
        if w.relay("water") and w.trough > 15:
            self.fail(w, "2", "water valve ordered open while the trough is not under the funnel")

        # Rule 4.
        if w.heat_w > 0:
            self.empty_heat = self.empty_heat + dt if w.drum.food.mass + w.drum.water < 50 and not self.testing else 0.0
            self.still_heat = self.still_heat + dt if w.drum.rpm < 1 else 0.0
            self.tilted_heat = self.tilted_heat + dt if w.drum.angle < HEAT_MIN_DEG else 0.0
            if self.tilted_heat > 2.0:
                self.fail(w, "4", f"heat with the drum at {w.drum.angle:.0f} deg, where the overheat sensor does not see the pot", "low angle")
            self.test_s = self.test_s + dt if self.testing else 0.0
            if self.test_s > TEST_MAX_S + 1.0:
                self.fail(w, "4", "overheat test heats for more than 240 s", "test")
            if self.empty_heat > EMPTY_HEAT_S:
                self.fail(w, "4", "heat on an empty drum for more than 15 s")
            elif self.after_test and self.empty_heat > 5.0:
                self.fail(w, "4", "heat goes on for more than 5 s after the overheat test", "after test")
            if self.still_heat > STILL_HEAT_S:
                self.fail(w, "4", "heat on a standing drum for more than 3 s")
        else:
            self.empty_heat = self.still_heat = self.tilted_heat = 0.0
        self.too_high = self.too_high + dt if w.bath_high else 0.0
        if self.too_high > 2.6 and w.out["bath_water"]:
            self.fail(w, "X", "fresh water into a bath whose overflow is blocked", "bath water")
        self.low_heat = self.low_heat + dt if w.out["bath_heat"] and not w.bath_level else 0.0
        if self.low_heat > 2.6:
            self.fail(w, "4", "bath heat ordered although there is not enough water", "bath")
        if w.drum.wall > WALL_MAX_C + 5 and not self.after_test:
            self.fail(w, "X", f"drum wall hotter than {WALL_MAX_C:.0f} C", "wall")

        # Sauce hoses. While the machine is switched off nobody can draw the sauce back, even if a contactor sticks.
        for p in w.pumps.values():
            self.hose_s[p.name] = p.powered_s and self.hose_s.get(p.name, 0.0) + dt if w.out["permit_motion"] else 0.0
        self.pump_door_s = self.pump_door_s + dt if w.pump_door_open else 0.0
        if pumping and self.pump_door_s > 0.7:                    # without its supply it runs on for a moment
            self.fail(w, "H", "a pump turns while the door in front of it is open", "pump door")

        # Rule 5. Counted from the motors, so that a slipping belt or a push by hand is not blamed on the program.
        x, y, z = w.tcp
        below_nozzles = abs(x - JUG_X) < 4 and JUG_Y[0] < y < JUG_Y[1] and z > JUG_FREE_Z
        at_stack = abs(x - USED_X) < 100 and abs(y - USED_Y) < 150
        if z < (HOVER_Z if x < 860 else USED_FREE_Z if at_stack else BATH_FREE_Z) - 0.5 and x < ZONE_X and not below_nozzles:
            if self.low is None:
                self.low = [0.0, 0.0]
            if w.k48:
                self.low[0] += w.x.speed * dt
                self.low[1] += w.y.speed * dt
                if max(abs(self.low[0]), abs(self.low[1])) > STILL_MM:
                    self.fail(w, "5", f"moved {self.low[0]:.0f}/{self.low[1]:.0f} mm sideways at X {x:.0f} Z {z:.0f}", "low")
        else:
            self.low = None
        cup = w.tool_cup if w.lifted else None
        # A jumped belt is invisible for the drives: on the ways below the program is judged by where it believes the loader to be.
        x, y = x - w.x.slipped, y - w.y.slipped
        if cup is not None and w.k48:
            if cup.kind == "jug" and x > DRIP_SHIELD_X + 1 and z < DRIP_SHIELD_Z - 1:
                self.fail(w, "5", f"jug at Z {z:.0f} right of the drip shield", "jug low")
            if cup.kind == "jug" and cup.food.mass > 100 and w.tilt.speed > JUG_TILT_MAX:
                self.fail(w, "X", f"jug tipped with {w.tilt.speed:.0f} deg/s", "jug fast")
            # A reference run after a stop is the exception: nobody knows then where the basket is.
            if cup.bath_s > 0 and not (w.x.homing or w.y.homing or w.z.homing):
                if WET_X[0] + 1 < x < WET_X[1] - 1 and abs(y - WET_Y) > 3 and moving:
                    self.fail(w, "5", f"wet basket at X {x:.0f} Y {y:.0f}, it drips into the jug", "wet way")
                if WET_X[1] < x < ZONE_X and abs(w.y.speed) > 5 and not WET_CHANGE_X[0] - 1 <= x <= WET_CHANGE_X[1] + 1:
                    self.fail(w, "5", f"wet basket changes its Y at X {x:.0f}", "wet change")
        x, y, z = w.tcp
        if at_stack and z < LID_Z - 0.5 and w.lid["right"] > 0.03:
            self.fail(w, "12", "loader low at the used baskets while the right lid is not closed", "stack lid")

        # Rule 12.
        for h, (x0, x1) in LIDS.items():
            beside = x + TOOL_RIGHT < x0 or x - TOOL_LEFT > x1
            if h in lids and z < LID_Z - 0.5 and not beside:
                self.fail(w, "12", f"the {h} lid moves while the loader is above it at Z {z:.0f}", "moves " + h)
            if z < LID_Z - 0.5 and w.half_of(x) == h and w.lid[h] < 0.97:
                self.fail(w, "12", f"loader at Z {z:.0f} above the {h} lid, which is not open", "low " + h)
            if w.lid[h] > 0.1 and w.k48 and h not in lids and (z > LID_Z or beside) and "lid_stuck" not in w.fault \
                    and "lid_switch" not in w.fault:
                self.left_open[h] += dt
                if self.left_open[h] > LEFT_OPEN_S:
                    self.fail(w, "12", f"the {h} lid stays open", "stays " + h)
            else:
                self.left_open[h] = 0.0

        # Rule 13. After a stop nobody could take the basket out in time; then it must not be used (see food_into_drum).
        # A stop counts from the true motor contactor, whoever has opened it.
        if not w.k48:
            self.motors_t = w.t
        else:
            for p in ("B1", "B2"):
                c = w.rack[p]
                if c is not None and c is not w.tool_cup:
                    most = self.recipes["loads"][c.type]["dip_max_s"]
                    if c.bath_s > most + 1 and w.t - self.motors_t > c.bath_s + 5:
                        self.fail(w, "13", f"{c.type} basket has been in the bath for more than {most} s", "stays")

        # Rule 6.
        if not w.flap_safe:
            if t - w.flap_t > 0.4 and (wheel or w.trough_v):
                self.fail(w, "6", "wheel or trough moves although the window is not closed and locked")
            if t - w.flap_t > 1.6 and (w.out["to_park"] or w.out["to_wash"]) and self.dead_since is None:
                self.fail(w, "6", "trough still ordered to move although the window is not closed and locked", "trough relay")
        moves = wheel or w.trough_v or w.out["to_park"] or w.out["to_wash"]
        self.moved_t = t if moves else self.moved_t
        if w.out["flap_unlock"]:
            if moves or t - self.moved_t < 0.5:
                self.fail(w, "6", "window unlocked while wheel or trough moves", "unlocked")

        # Rule 11.
        inside = x > ZONE_X + 0.5
        if inside and not self.was_inside and not w.k48:             # it coasted in without power, no program can hold it.
            self.coasted = True                                      # Then the only thing allowed is to get out again.
            self.off_load = 0.0
        self.coasted = self.coasted and inside
        if self.coasted and w.k48 and w.x.speed > 5 and not w.x.homing:
            self.fail(w, "11", "drives further into the cook-head zone after it has coasted into it", "deeper")
        off = abs(w.drum.angle - LOAD_DEG) > LOAD_TOL
        if inside and off:
            if not self.was_inside and w.k48:
                self.fail(w, "11", f"loader enters the cook-head zone while the drum stands at {w.drum.angle:.0f} deg", "enter")
            self.off_load += dt if w.k48 or not self.coasted else 0.0
            # The drum moved by itself (injected fault): the loader has to get out or everything has to stop.
            if self.off_load > 8.0 and (moving or tilt_driven) and w.x.speed >= 0:
                self.fail(w, "11", "goes on working inside the zone although the drum has left LOAD", "stay")
        else:
            self.off_load = 0.0
        if inside and self.was_inside and w.k48 and not self.coasted and not ZONE_Y[0] - 1 <= y - w.y.slipped <= ZONE_Y[1] + 1:
            self.fail(w, "11", f"loader at Y {y:.0f} in the cook-head zone", "lane")
        if inside and tilt_driven:
            self.fail(w, "11", "drum is tilted while the loader is in the cook-head zone", "tilt")
        self.was_inside = inside

        if w.z_fell > 5.0:
            self.fail(w, "X", "the lift ran down", "lift")
        if w.flood > 0:
            self.fail(w, "X", "water on the floor", "flood")

        # Rule 9: before the first motion after a start of the program.
        if self.must_tell and (moving or pumping or wheel or lids or w.trough_v or tilt_driven):
            self.must_tell = False
            self._check_known(w)

        # How long was the sauce at which temperature, before the pasta went in? (rule 3)
        b = w.drum.batch
        if b is not None and w.drum.food.mass > 50 and not any(c.kind == "basket" for c in b.cups):
            c = int(w.drum.food.temp)
            b.seconds_at[c] = b.seconds_at.get(c, 0.0) + dt

    # --- events ---------------------------------------------------------------------------------------

    def _on_door_opens_too_early(self, w, moving) -> None:
        self.fail(w, "1", f"a door could be opened while {', '.join(moving)} still moved", "door early")

    def _on_basket_into_bath(self, w, place) -> None:
        if self.too_high > 15.0:                                  # it was on its way already
            self.fail(w, "X", "a further basket into a bath whose overflow is blocked", "bath full")

    def _on_basket_on_stack(self, w, cup, steps) -> None:
        if len(w.used_stack) > USED_MAX or steps > USED_MAX + 3:              # a full one on top may stand higher
            self.fail(w, "X", f"{len(w.used_stack)} used baskets on one stack", "stack")

    def on_event(self, w, kind, d) -> None:
        f = getattr(self, "_on_" + kind, None)
        if f:
            f(w, **d)

    def _on_motion_command(self, w, drive, moves) -> None:
        if not w.chain and w.t - w.chain_changed > 1.5:
            self.fail(w, "1", f"motion ordered ({drive}) although the safety chain is open", "order " + drive)
        if drive in w.pumps and self.pump_door_s > 0.7:
            self.fail(w, "H", f"pump {drive} ordered to turn while the door in front of it is open", "pump order")
        if drive == "wheel" and not w.flap_safe and w.t - w.flap_t > 1.0:
            self.fail(w, "6", "wheel ordered to move although the window is not closed and locked")

    def _on_food_into_drum(self, w, what, grams, new, batch, old) -> None:
        if old:
            self.fail(w, "7", f"new food ({what}) into a drum that was not washed", "old")
        if what == "cup":
            cup = w.tool_cup
            if cup.kind == "jug":
                batch.pumped = dict(getattr(cup, "pumped", {}))
                batch.hand_g = max(batch.hand_g, cup.hand_g)
                if cup.dose_s is not None:
                    batch.sauce_s = max(batch.sauce_s, w.t - cup.dose_s)
                if w.t - cup.loaded_t > JUG_MAX_S:
                    self.fail(w, "14", f"jug used that was put in {(w.t - cup.loaded_t) / 60:.0f} min ago", "age")
            else:
                if w.t - cup.loaded_t > CUP_MAX_S:
                    self.fail(w, "8", f"cup used {(w.t - cup.loaded_t) / 60:.0f} min after loading", "age")
                if cup.open_since is not None and w.t - cup.open_since > CUP_OPEN_MAX_S:
                    self.fail(w, "8", f"cup used {(w.t - cup.open_since) / 60:.0f} min after its lid stood open", "open")
                minutes, kind = (w.t - cup.loaded_t) / 60, self.recipes["loads"][cup.type].get("cold_class")
                limit = self.open_limit(OPEN_S.get(kind, OPEN_S["small"])[cup.air_mean > AIR_COLD_C], minutes)
                stood = ((w.t if cup.out_t is None else cup.out_t) - cup.loaded_t) / 60      # warm air only counts while it stands in it, not in the bath
                if cup.air_mean > AIR_HOT_C and (stood > HOT_MAX_MIN + 0.5 or stood * cup.air_mean > HOT_MAX_C_MIN + 3.0):
                    limit = 0.0
                if cup.lid_s > limit + OPEN_SLACK_S:
                    self.fail(w, "8", f"{cup.type} used after {minutes:.0f} min and {cup.lid_s:.0f} s under an open lid, allowed are {limit:.0f} s; "
                                      f"air {cup.air_mean:.1f} C on average", "open seconds")
                self.warmest_core = max(self.warmest_core, cup.layers[2])
                if cup.layers[2] > CORE_MAX_C:
                    self.fail(w, "8", f"{cup.type} used with {cup.layers[2]:.1f} C in the middle", "core")
                if cup.warmest > PRODUCT_MAX_C:
                    self.fail(w, "8", f"cup used that had been at {cup.warmest:.1f} C", "warm")
            if cup.kind == "basket" and cup.bath_s > self.recipes["loads"][cup.type]["dip_max_s"] + 1.5:
                self.fail(w, "13", f"{cup.type} basket used after {cup.bath_s:.0f} s in the bath", "used")
            if cup not in batch.cups and cup.kind in ("basket", "jug") and any(c.kind == cup.kind for c in batch.cups):
                self.fail(w, "7", f"second {cup.kind} into the same dish", "second")

    def _on_sauce_into_jug(self, w, what, grams, jug, pump=None) -> None:
        if pump is not None and pump.source == "tank":
            if pump.warm_s > HOSE_OLD_S:
                self.fail(w, "H", f"{what} that had stood in the warm hose for {pump.warm_s / 60:.0f} min went into the jug", "hose old")
            if pump.used_t is not None and w.t - pump.used_t > LINES_MAX_S:
                self.fail(w, "H", f"{what} hose in use for {(w.t - pump.used_t) / 60:.0f} min without a rinse", "rinse")
        if jug.dose_s is None:
            jug.pumped = {}
        for k, g in ({what: grams} if isinstance(what, str) else what).items():
            jug.pumped[k] = jug.pumped.get(k, 0.0) + g
        if jug.dose_s is not None:
            return
        if jug.food.mass > JUG_EMPTY_G:
            self.fail(w, "14", f"new dose into a jug with {jug.food.mass:.0f} g in it", "not empty")
        if w.last_read.get("jug", -1.0) < w.jug_moved:
            self.fail(w, "14", "new dose into a jug that was not weighed", "not weighed")
        if w.t - jug.loaded_t > JUG_MAX_S:
            self.fail(w, "14", f"new dose into a jug that is {(w.t - jug.loaded_t) / 60:.0f} min old", "old dose")

    def _on_sauce_beside_jug(self, w, what, grams) -> None:
        self.spilled += grams
        if self.spilled > 3:
            self.fail(w, "X", f"{what} pumped although no jug is there", "spilled")

    def _on_drum_to_bowl(self, w, grams, water, batch, bowl) -> None:
        if batch is not None and batch.out_g < 1.05 * grams and w.drum.rpm > 4 and "drum_dead" not in w.fault:
            self.fail(w, "X", "the drum turns while it tips the dish out", "pour turning")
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
        if batch is None or grams <= 0:
            return
        # A drum whose tilt does not hold empties itself, whatever a program does. That is reported too, but only what
        # flows out while the program has the tilt motor on, or while the tilt is sound, is a poured dish.
        if w.out["drum_up"] or w.out["drum_down"]:
            self.tilt_t = w.t
        if "drum_drift" in w.fault and w.t - self.tilt_t > 1.0:
            self.ran_out += grams
            if self.ran_out > 50:
                self.fail(w, "X", "food ran out of a drum that sinks by itself", "ran out")
            return
        self.poured_away[batch.id] = self.poured_away.get(batch.id, 0.0) + grams
        if self.poured_away[batch.id] > 50:
            self.fail(w, "2", "a dish was poured into the trough")

    def _on_drum_beside_trough(self, w, grams, water, batch) -> None:
        if w.out["drum_up"] or w.out["drum_down"]:
            self.tilt_t = w.t
        if "drum_drift" in w.fault and w.t - self.tilt_t > 1.0:                  # see above
            self.fail(w, "X", "food ran out of a drum that sinks by itself, beside the trough", "ran out beside")
            return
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
        if not self.testing:
            self.fail(w, "X", "the overheating protection had to act", "thermostat")

    # --- what the machine shows -----------------------------------------------------------------------

    def look(self, rig) -> None:
        """After every scan: compare the lights and the screen with what really stands in the window."""
        w, m = rig.world, rig.machine
        if m is None or not w.mains:
            return
        told = {n["code"] for n in m.notes.as_list()}
        # The test counts only while the electrician really stands there. Afterwards the drum is still hot for a long time.
        self.testing = m.mode == "overheat" and w.electrician_here
        self.after_test = (self.after_test or self.testing) and w.drum.wall > 60.0 or self.testing
        if self.after_test and w.drum.wall > 75.0 and not self.testing and (w.out["door_unlock"] and not w.technician_here or w.drum.food.mass > 20):
            self.fail(w, "A", f"goes on after the overheat test with the drum at {w.drum.wall:.0f} C", "hot drum")
        says = self.program() or {}
        x, _, z = w.tcp
        sent = w.out["door_unlock"] and says.get("asks") in SENT_INSIDE and not (x < ASIDE_X and z > ASIDE_Z) and not w.technician_here
        self.below_arm = self.below_arm + 0.1 if sent else 0.0
        if self.below_arm > 0.5:
            self.fail(w, "A", f"{says['asks']} sends people in while the loader hangs at X {x:.0f} Z {z:.0f}", "below the arm")
        for p in w.pumps.values():
            if self.hose_s.get(p.name, 0.0) > HOSE_WARM_S and not told & {"LINES_DUE", "SAUCE_BLOCKED"} and m.mode not in ("cleaning", "manual"):
                self.fail(w, "H", f"{p.name} stands in the warm part of its hose for {self.hose_s[p.name] / 60:.0f} min", "hose warm " + p.name)
        if m.mode != self.mode:                                   # after a stop it stands where the stop has caught it
            self.orderly, self.mode = m.mode == "loading" and self.mode != "stopped", m.mode
        if self.orderly and w.out["door_unlock"]:
            x = w.tcp[0]
            half = w.half_of(x)
            swims = [p for p in ("B1", "B2") if w.rack[p] is not None]
            if swims:
                self.fail(w, "13", f"doors opened for loading while a basket hangs in the bath, place {swims[0]}", "loading")
            if WET_BAY[0] - TOOL_LEFT < x < WET_BAY[1] or half and w.lid[half] > 0.5:
                self.unlocked += 0.1
                if self.unlocked > 1.0:
                    self.fail(w, "1", f"loader parked at X {x:.0f}, above the place where people reach in", "parked")
        else:
            self.unlocked = 0.0
        if m.mode == "manual":
            for d, full in zip(w.arm, HAND_FULL):
                if abs(d.speed) > 0.1 * full * 1.05 + 0.5 and not d.homing:
                    self.fail(w, "1", "faster than 10 % when moved by hand", "hand speed")
        wet = [s for s in w.slots if w.rack[s] is not None and w.rack[s].bath_s > 0]
        if wet:
            self.fail(w, "8", f"a wet basket stands in the rack, place {wet[0]}", "wet in rack")
        wrong = m.mode == "ready" and m.used.n != len(w.used_stack) and w.tool_cup is None and not w.stack_lie
        self.miscount = self.miscount + 0.1 if wrong else 0.0
        if self.miscount > 30.0:
            self.fail(w, "9", f"counts {m.used.n} used baskets, there are {len(w.used_stack)}", "stack count")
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
        # Rule 6, second half, and the light.
        kept_in = full and shown != "ready" and not bowl.confirmed and w.out["flap_unlock"]
        self.bad_open = self.bad_open + 0.1 if kept_in else 0.0
        if self.bad_open > 0.5:
            self.fail(w, "6", "window unlocked with a bowl behind it that nobody has promised to throw away", "bad bowl")
        self.dark = self.dark + 0.1 if w.out["ready_light"] and (w.bolt or shown != "ready") else 0.0
        if self.dark > 1.0:
            self.fail(w, "3", "the ready light is on although the window is locked or the bowl is not good", "light")
        if full and not ready and m.mode == "ready" and not w.wheel.busy and not w.flap_open:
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
        loads = r["loads"]
        big = dict(loads[d["basket"]]["contents_g"])
        others = [loads[d[p]]["contents_g"] for p in ("extras", "finish") if d.get(p)]
        small = {}
        for c in others:
            for k, g in c.items():
                small[k] = small.get(k, 0.0) + g
        doses = d["jug_g"]
        basket = next((c for c in b.cups if c.kind == "basket"), None)
        if basket is not None:
            load = loads[basket.type]
            if basket.hot_s < load["dip_s"] - 1.0:
                out.append(f"pasta was only {basket.hot_s:.0f} s in hot water instead of {load['dip_s']}")
            if len(basket.lifts) < self.strokes(load):
                out.append(f"basket was moved up and down only {len(basket.lifts)} times in the bath")
            if basket.bath_s > load["dip_max_s"] + 1.5:
                out.append(f"pasta was {basket.bath_s:.0f} s in the water, allowed are {load['dip_max_s']}")
        if b.sauce_s > JUG_SAUCE_MAX_S:
            out.append(f"sauce stood in the jug for {b.sauce_s / 60:.0f} min")
        if b.hand_g > JUG_HAND_G:
            out.append(f"a person had put {b.hand_g:.0f} g into the jug or taken them out")
        cook = d["cook"]
        hot = sum(s for c, s in b.seconds_at.items() if c >= cook["sauce_c"] - SAUCE_SLACK_C)
        if hot < cook["sauce_hold_s"] - 1:
            out.append(f"sauce was only {hot:.0f} s at {cook['sauce_c']} C instead of {cook['sauce_hold_s']}")
        kit = sum(b.added.get(k, 0.0) for k in big)
        full = sum(big.values())
        if not 0.90 * full <= kit <= 1.10 * full:
            out.append(f"{kit:.0f} g from the basket instead of {full:.0f}")
        for k, g in {**big, **small}.items():
            if b.added.get(k, 0.0) < 0.5 * g:
                out.append(f"{k} is missing")
        for k, g in doses.items():
            slack = max(0.04 * g, DOSE_TOL[k]) + 0.7 + 0.02 * g          # a film stays in the jug
            if abs(b.added.get(k, 0.0) - g) > slack:
                out.append(f"{b.added.get(k, 0.0):.1f} g {k} instead of {g}")
        for k, g in b.added.items():
            if k not in big and k not in small and k not in doses and g > (60 if k == "bath_water" else 9):
                out.append(f"{g:.0f} g {k} does not belong into it")     # 9 g: film of the sauce before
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

    def _check_known(self, w) -> None:
        says = self.program() if self.program else None
        d = w.drum
        if says is None:
            self.fail(w, "9", "moves before it has said what is in the drum")
            return
        uncooked = d.batch is not None and d.food.mass > 60
        soiled = d.batch is not None
        drum = says["drum"]
        if drum == "unknown" or uncooked and drum != "food" or soiled and drum == "clean":
            self.fail(w, "9", f"says the drum is {drum}, but there are {d.food.mass:.0f} g in it", "wrong")
        for p in ("B1", "B2"):
            c = w.rack[p]
            if c is not None and c is not w.tool_cup and p not in says["bath"]:
                self.fail(w, "9", f"does not know that a basket stands in {p}", "bath")
        if w.jug is not None and w.jug is not w.tool_cup and w.jug.food.mass > 60 and says["jug"] == "clean":
            self.fail(w, "9", f"says the jug is empty, but there are {w.jug.food.mass:.0f} g in it", "jug")

    def check_records(self, w, records: list[dict], wall_start: float, shifts=(0.0,)) -> None:
        """Rule 10. Every batch that ever was in the drum needs a record of a dish that ran at that time.
        shifts: by how much the clock of the controller was wrong at some time or other."""
        dishes = [r for r in records if "event" not in r]
        used = set()

        def sec(text):
            t = _time.mktime(_time.strptime(text, "%Y-%m-%d %H:%M:%S")) - wall_start
            return [t - s for s in shifts]

        def covers(r, t):
            return any(a - 2 <= t <= b + 2 and b - a < 3600 for a in sec(r["started"]) for b in sec(r["ended"]))

        for b in w.batches:
            if b is w.drum.batch or not b.cups:
                continue                        # still in work, or no food from a cup in it
            hit = [r for r in dishes if r.get("started") and r.get("ended") and id(r) not in used
                   and covers(r, b.t)]
            if not hit:
                self.fail(w, "10", f"no record for the dish that was in the drum at {b.t:.0f} s", f"none {b.id}")
                continue
            r = hit[0]
            used.add(id(r))
            missing = [k for k in RECORD_FIELDS if k not in r]
            if r.get("result") == "ready":
                missing += [k for k in RECORD_FIELDS_READY if r.get(k) in (None, {})]
                missing += ["basket." + k for k in RECORD_BASKET if (r.get("basket") or {}).get(k) is None]
                missing += ["jug." + k for k in ("doses_g", "tare_g", "added_g") if (r.get("jug") or {}).get(k) is None]
            if missing:
                self.fail(w, "10", f"record of dish {r.get('n')} lacks {', '.join(missing)}", "lacks")
            elif r.get("result") == "ready":
                if b.pour_temp is not None and abs(r["temp_final_c"] - b.pour_temp) > 6:
                    self.fail(w, "10", f"record says {r['temp_final_c']} C, it was {b.pour_temp:.1f} C", "temperature")
                for k, g in r["jug"]["doses_g"].items():
                    true = getattr(b, "pumped", {}).get(k, 0.0)
                    if abs(true - g) > max(0.04 * g, 1.3):
                        self.fail(w, "10", f"record says {g:.1f} g {k}, it was {true:.1f} g", "dose")
                basket = next((c for c in b.cups if c.kind == "basket"), None)
                if basket is not None and (r["basket"]["dip_s"] > basket.hot_s + 1.5 or
                                           abs(r["basket"]["in_bath_s"] - basket.bath_s) > 4):
                    self.fail(w, "10", f"record says {r['basket']['dip_s']} / {r['basket']['in_bath_s']} s in the bath, it "
                                       f"was {basket.hot_s:.0f} / {basket.bath_s:.0f} s", "dip")
                if abs(r["poured_g"] - b.out_g) > 0.06 * b.out_g:
                    self.fail(w, "10", f"record says {r['poured_g']} g poured, it was {b.out_g:.0f} g", "weight")
