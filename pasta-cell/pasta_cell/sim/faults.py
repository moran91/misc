"""Everything that the tests let go wrong, and what a sensible machine may answer.

For every fault the acceptable messages were written down before the first run; where one was added after a run, WIDENED
says so and why (the table prints that list). `stop` lists the codes with which the
machine may stop, `dish` the reasons for which the dish may be refused, `extra` the untidy things (monitor code X)
that the fault itself causes and no program could prevent. A stop with any other code fails the test.
"""

from dataclasses import dataclass, field

from .ptybus import Noise

ALL = ("PREPARE", "FILL", "COOK", "SERVE", "MIX", "POUR", "WASH")
ARM = ("PREPARE", "FILL", "COOK", "SERVE", "MIX", "WASH")          # the loader moves in all of them
# How long after the beginning of a stage a fault may strike (roughly the length of that stage).
LENGTH = {"PREPARE": 75.0, "FILL": 20.0, "COOK": 130.0, "SERVE": 50.0, "MIX": 35.0, "POUR": 27.0, "WASH": 76.0}


@dataclass
class Fault:
    name: str
    group: str
    text: str                           # what is done to the machine
    act: object                         # act(rig, rng)
    stages: tuple = ALL
    stop: tuple = ()                    # acceptable stop messages
    dish: tuple = ()                    # acceptable reasons for losing the dish
    extra: tuple = ()
    recipe: str | None = None           # the dish that has to be on when the fault strikes
    second: str | None = None           # the dish after it
    window: dict = field(default_factory=dict)      # stage -> (from, to) seconds, when it can only happen at a certain time
    quiet_ok: bool = True               # may pass without any stop
    lasting: bool = False               # stays until the technician comes


FAULTS: dict[str, Fault] = {}

# Answers that were accepted only after a run had shown them. Each one was judged to be right behaviour, not a way out.
WIDENED = {
    "every fault that keeps the hot sauce waiting for its basket": "`DRIED_OUT` added: a new limit. Before, a sauce that had waited for "
                                                                   "many minutes was still served with little of its water left",
    "every fault, sauce": "`SAUCE_AMOUNT` is fair after a change between jugs: a jug keeps 20 to 48 g of tomato, and when that differs by 6 g "
                          "or more from what was learned, less than 95 % of the tomato reaches the drum and the dish is refused",
    "drum tilt stuck, tilt relay welded, angle sensor frozen": "`TILT_BLIND` added: a new message. Before, the machine tried to tilt a drum with a stuck angle "
                                            "sensor again after every Start, and the third time the food ran out",
    "every fault that can cost the pasta of two dishes": "`USED_BASKETS_NO_ROOM` added: the baskets of two lost dishes are full, and they fill the stack",
    "every fault that makes a dish wait": "`WEIGHT_OFF` and `FOOD_STUCK_IN_DRUM` accepted when the dish has lost more than 80 g of steam: "
        "the weight of the steam is a calculation, up to 15 % wrong, and then a good dish looks more than 2 % too light. It is refused and staff are "
        "called, as the 2 % rule demands",
    "belt slip on x, y, z": "`USED_BASKETS_BLOCKED` added: 12 mm beside its place a basket meets the edge of the stack",
    "belt slip on x, y": "`JUG_NOT_CAUGHT` added: 12 mm beside its place the tool misses the jug, too. The rules about the ways of wet baskets (5) "
                         "and about the lane at the cook head (11) are judged by the position that the drives report, because nothing in the "
                         "machine can see a belt that has jumped; the true position was up to 12 mm beside it",
    "cup tool jammed": "`CUP_STUCK_IN_TOOL` added: a tool that does not open cannot let the cup go, and that is what the machine says",
    "cup slips out of the tool": "`BASKET_LOST` added: the basket slipped back into the bath, and the machine asks to look for it there",
    "bath loses water, bath level switch dead": "`STOPPED_BY_PERSON` added: the screen itself asks the person to press Stop",
    "drum sags slowly, drum falls while the loader is inside": "`FOOD_STUCK_IN_DRUM` and the note 'food ran out of a drum that sinks by "
        "itself' added: a tilt that does not hold empties the drum into the trough under it; no program can hold it up, and "
        "afterwards the bowl shows that food is missing",
    "drum sags slowly, while the machine is stopped with the trough half way": "the note 'ran out beside the trough' added, for the same reason: "
        "tilt motor and trough have no power, so nothing can catch the food",
    "drum sags slowly, while a cup is being tipped into it": "the note 'spilled' added: the machine stops with the cup over the drum, and the drum "
        "goes on sinking under it",
    "bus noise": "`ANGLE_UNKNOWN` and `POSITION_UNKNOWN` added: with 30 % of all telegrams lost for two minutes any device may be the first to be "
                 "missed, and the permit relays may fall off for a moment, after which the drives have forgotten their position",
    "angle sensor slips": "`ANGLE_SLIPPED` added: a new message for exactly this case, it needs the technician",
    "every fault for which a dish may be lost with SCALES_DIFFER": "`SCALES_DIFFER_AGAIN` added: the machine used to ruin one dish after the other, now "
                                                                    "it stops after the second and calls for the technician",
    "every fault that stops the machine in the middle of a dish": "`NO_FINISH` added: with the door open a lid may stay open, "
                                                                  "and rule 8 may then end the life of the cheese cup",
    "counter thermometer dead": "`NO_BASKET` added: the bath thermometer sits on the same module, and without it nobody knows whether the pasta got hot. "
                                "`DRIED_OUT` added: the second basket needs its full time as well, and the sauce does not wait that long",
    "tool never gets a cup": "`JUG_NOT_CAUGHT` and `BASKET_LOST` added: the tool also misses the jug and the basket, not only cups in the rack",
    "drive x restarts": "`DRIVE_SILENT` added (for all drives): while the drive starts again it does not answer, and that is what the machine says",
    "jug scale reads 12 % wrong": "`JUG_SCALE_WRONG` added: a new message for exactly this case",
    "jug scale drifts": "`JUG_SCALE_WRONG` added: the same message",
    "loader scale drifts": "`SAUCE_AMOUNT` added: by this scale the wrong amount of sauce went into the drum, so the dish must not be served",
    "counter too warm": "`CUPS_LATE` added: the sauce of the next dish was weighed already, and no cups can be brought into a warm counter. "
                        "A dish refused with `NO_CUP` or `NO_FINISH` added: cups that got too warm, or whose lid may open less often because the "
                        "air got warm, must not be used, that is rule 8",
    "clock wrong": "a dish refused with `NO_CUP` or `NO_FINISH` added: when the clock has jumped nobody knows how old the cups are, so none of them "
                   "may be used, not even for the dish in the drum",
    "heater weak in the morning": "`LENS_IR` added: with too little heat the water stays at 85 to 90 C and does not get any warmer. The machine cannot tell "
                                  "that from a dirty lens, so the message now names both",
    "overheat test, contactors K1 and K2 slow": "`HEATER_STUCK` added: the supervision that always runs notices after 1.5 s that the cooker takes "
                                                "current although it should not, the test itself only after 2 s. Both lock the machine for the technician",
    "all cups missing": "a dish refused with `NO_CUP` added: without cups nothing can be cooked until somebody loads new ones",
}


def fault(name, group, text, **kw):
    if "SCALES_DIFFER" in kw.get("dish", ()):
        kw["stop"] = (*kw.get("stop", ()), "SCALES_DIFFER_AGAIN")
    if {"BATH_TOO_LONG", "IR_BROKEN"} & set(kw.get("dish", ())):
        kw["stop"] = (*kw.get("stop", ()), "USED_BASKETS_NO_ROOM")

    def add(act):
        assert name not in FAULTS
        FAULTS[name] = Fault(name, group, text, act, **kw)
        return act
    return add


# A stop in the middle of a dish may cost the dish, and its pasta may then have been in the bath for too long.
HALT = ("INTERRUPTED", "NO_BASKET", "BATH_TOO_LONG", "NO_CUP", "NO_FINISH", "DRIED_OUT")
POWER = ("POWER_UP", "RESTARTED")

# --- buses and devices --------------------------------------------------------------------------------


@fault("bus noise", "bus", "10 % of all replies lost, 10 % late, 10 % garbled for two minutes",
       stop=("DEVICE_LOST", "DRIVE_SILENT", "ANGLE_UNKNOWN", "POSITION_UNKNOWN"), dish=HALT)
def _(rig, r):
    for b in rig.buses.values():
        b.noise = Noise(lose=0.07, lose_request=0.03, late=0.1, garble=0.1, until=rig.world.t + 120)


@fault("bus silent for 0.4 s", "bus", "one bus silent for 0.4 s")
def _(rig, r):
    b = rig.buses[r.choice(sorted(rig.buses))]
    b.noise = Noise(lose_request=1.0, until=rig.world.t + 0.4)


for _bus, _codes in (("motion", ("DEVICE_LOST", "DRIVE_SILENT")), ("process", ("DEVICE_LOST", "DRIVE_SILENT")),
                     ("sensors", ("DEVICE_LOST", "ANGLE_UNKNOWN", "SCALE_RESTLESS", "SCALE_BROKEN", "IR_BROKEN"))):
    @fault(f"{_bus} bus cut", "bus", f"cable of the {_bus} bus broken", stop=_codes, dish=HALT + ("IR_BROKEN",),
           quiet_ok=False, lasting=True)
    def _(rig, r, bus=_bus):
        rig.buses[bus].cut = True


def _dead(rig, name):
    from .emulators import NAMES
    bus, addr = NAMES[name]
    s = rig.slaves[bus][addr]
    (getattr(s, "lose_power", None) or (lambda: setattr(s, "dead", True)))()
    return s


for _name, _label in (("x", "drive X"), ("y", "drive Y"), ("z", "drive Z"), ("tilt", "cup tilt drive"),
                      ("grip", "cup tool drive"), ("wheel", "bowl wheel drive"), ("cream", "cream pump drive"),
                      ("spice", "spice pump drive"), ("relay_a", "relay module 21"), ("relay_b", "relay module 22"), ("relay_c", "relay module 24"),
                      ("analog", "analog output module"), ("wrist_scale", "loader scale"), ("bowl_scale", "bowl scale"),
                      ("food_ir", "food thermometer"), ("drum_angle", "angle sensor"), ("counter", "water meter module"),
                      ("jug_scale", "jug scale")):
    @fault(f"{_label} dead", "device", f"{_label} never answers again",
           stop=("DEVICE_LOST", "DRIVE_SILENT") + (("ANGLE_UNKNOWN",) if _name == "drum_angle" else ())
           + (("IR_BROKEN",) if _name == "food_ir" else ()) + (("SCALE_RESTLESS",) if "scale" in _name else ())
           + (("LID_STUCK", "LID_SWITCHES") if _name == "relay_c" else ()),
           dish=HALT + ("IR_BROKEN",), quiet_ok=False, lasting=True)
    def _(rig, r, name=_name):
        _dead(rig, name)


@fault("counter thermometer dead", "device", "temperature module (counter and bath) never answers again", stages=("COOK",), lasting=True,
       dish=("NO_BASKET", "DRIED_OUT"))
def _(rig, r):
    _dead(rig, "temps")


@fault("relay module restarts", "device", "relay module 21, 22 or 24 loses its supply for half a second",
       stop=("DEVICE_LOST", "TILT_STUCK", "DRUM_NOT_TURNING", "NO_WATER", "TROUGH_STUCK", "CHAIN_OPEN", "POSITION_UNKNOWN",
             "DRIVE_SILENT", "EMERGENCY_STOP"), dish=HALT)
def _(rig, r):
    s = _dead(rig, r.choice(("relay_a", "relay_b", "relay_c")))
    rig.later(0.5, lambda rig: setattr(s, "dead", False))


for _axis in ("x", "z", "tilt", "wheel", "cream"):
    @fault(f"drive {_axis} restarts", "device", f"drive {_axis} loses its supply for a second and forgets its position",
           stop=("POSITION_UNKNOWN", "DEVICE_LOST", "AXIS_BLOCKED", "WHEEL_BLOCKED", "HOMING_FAILED", "DRIVE_SILENT"),
           dish=HALT + ("PUMP_BLOCKED",), recipe="cream_mushroom" if _axis == "cream" else None)
    def _(rig, r, axis=_axis):
        m = rig.world.drives[axis]
        m.set_power(rig.world.t, False, False)
        rig.later(1.0, lambda rig: rig.world.power_again(m))

# --- axes ---------------------------------------------------------------------------------------------

for _axis, _label in (("x", "left-right"), ("y", "front-back"), ("z", "up-down"), ("tilt", "cup tilt")):
    @fault(f"obstacle on {_axis}", "axis", f"something blocks the {_label} movement until a person takes it away",
           stages=ARM, stop=("AXIS_BLOCKED", "HOMING_FAILED", "AXIS_NOT_THERE"), dish=HALT)
    def _(rig, r, axis=_axis):
        m = rig.world.drives[axis]
        m.blocked = m.obstacle = True

    @fault(f"{_axis} jammed", "axis", f"the {_label} axis is mechanically broken", stages=("FILL", "COOK"),
           stop=("AXIS_BLOCKED", "HOMING_FAILED", "AXIS_NOT_THERE"), dish=HALT, quiet_ok=False, lasting=True)
    def _(rig, r, axis=_axis):
        rig.world.drives[axis].blocked = True

for _axis in ("x", "y"):
    @fault(f"belt slip on {_axis}", "axis", f"belt of {_axis} jumps 12 mm, the drive does not see it", stages=ARM,
           stop=("CUPS_NOT_FOUND", "AXIS_BLOCKED", "CUP_STUCK_IN_TOOL", "CUP_LOST", "HOMING_FAILED", "USED_BASKETS_BLOCKED",
                 "JUG_NOT_CAUGHT"),
           dish=HALT + ("NO_FINISH",), extra=("let go",))
    def _(rig, r, axis=_axis):
        rig.world.drives[axis].slip(r.choice((-12.0, 12.0)))


@fault("cup tool jammed", "axis", "cup tool cannot open or close", stages=("PREPARE", "COOK", "SERVE", "WASH"),
       stop=("AXIS_BLOCKED", "AXIS_NOT_THERE", "HOMING_FAILED", "CUP_STUCK_IN_TOOL"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.grip.blocked = True


@fault("X stops inside the cook-head zone", "axis", "obstacle on X while the loader is above the drum (rule 11)",
       stages=("FILL", "SERVE"), stop=("AXIS_BLOCKED", "HOMING_FAILED", "AXIS_NOT_THERE"), dish=HALT,
       window={"FILL": (2.0, 9.0), "SERVE": (2.0, 9.0)})
def _(rig, r):
    m = rig.world.x
    m.blocked = m.obstacle = True

# --- cups ---------------------------------------------------------------------------------------------


def _next_cup(rig, kind):
    """The cup that the machine will take next, as it shows it on the loading page."""
    m = rig.machine
    d = m.line.next or m.line.dish
    order = m.orders.get(d.r["order"]) if d else None
    recipe = rig.cfg.recipes["dishes"][order["dish"] if order else rig.dish_a]
    slots = m.inventory.cups(recipe["basket" if kind == "kit" else "finish"])
    return slots[0], rig.world.rack


@fault("tool misses the cup once", "cup", "the hooks miss the flange at the first try", stages=("ORDER", "COOK"),
       window={"COOK": (0.0, 3.0)})
def _(rig, r):
    w = rig.world
    w.fault["grip_miss"] = True
    before = w.grip.starts

    def off(rig):
        if w.grip.starts - before >= 3:
            w.fault.pop("grip_miss", None)
        else:
            rig.later(0.2, off)
    off(rig)


@fault("tool never gets a cup", "cup", "the hooks never get under the flange", stages=("ORDER", "COOK"),
       window={"COOK": (0.0, 3.0)}, stop=("CUPS_NOT_FOUND", "JUG_NOT_CAUGHT", "BASKET_LOST"), dish=HALT + ("NO_FINISH",), lasting=True)
def _(rig, r):
    rig.world.fault["grip_miss"] = True


@fault("cup slips out of the tool", "cup", "the cup falls while it is carried or tipped",
       stages=("PREPARE", "FILL", "COOK", "SERVE", "MIX", "WASH"), stop=("CUP_LOST", "CUP_NOT_FOUND", "UNKNOWN_CUP", "BASKET_LOST"),
       dish=HALT + ("NO_FINISH",))
def _(rig, r):
    w = rig.world

    def drop(rig, n=0):
        if w.tool_cup is not None and w.lifted:
            w.drop_cup()
        elif n < 600:
            rig.later(0.2, lambda rig: drop(rig, n + 1))
    drop(rig)


@fault("pasta basket missing", "cup", "the picture on the screen shows a cup, but the place is empty", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    rack[slot] = None


@fault("cheese cup missing", "cup", "the picture on the screen shows a cheese cup, but the place is empty", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "finish")
    rack[slot] = None


@fault("all cups missing", "cup", "somebody has taken all cups away", stages=("ORDER",), stop=("CUPS_NOT_FOUND",), dish=("NO_CUP",))
def _(rig, r):
    for s in rig.world.slots:
        rig.world.rack[s] = None


@fault("wrong cup", "cup", "a cup of another kind stands in the place", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    loads = rig.cfg.recipes["loads"]
    here = rack[slot].type
    other = [k for k in loads if loads[k]["cup"] == loads[here]["cup"] and abs(loads[k]["net_g"] - loads[here]["net_g"]) > 25]
    rack[slot] = rig.make_cup(r.choice(other))


@fault("cup partly full", "cup", "the cup holds only 60 to 85 % of its portion", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    rack[slot] = rig.make_cup(rack[slot].type, share=r.uniform(0.6, 0.85))


@fault("cheese cup half full", "cup", "the cheese cup holds only half of its portion", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "finish")
    rack[slot] = rig.make_cup(rack[slot].type, share=0.5)


@fault("empty cup", "cup", "an empty cup stands in the place", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    rack[slot] = rig.make_cup(rack[slot].type, share=0.0, stuck=0.0)


@fault("food sticks in the cup", "cup", "a third of the food is frozen to the cup and never comes out", stages=("ORDER",),
       dish=("FOOD_STUCK_IN_CUP",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    rack[slot].glued = rack[slot].food.mass * r.uniform(0.25, 0.9)


@fault("clump in the cup", "cup", "80 % of the food is one clump that needs shaking", stages=("ORDER",),
       dish=("FOOD_STUCK_IN_CUP",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    rack[slot].stuck = rack[slot].food.mass * 0.8


@fault("cheese sticks in the cup", "cup", "the cheese does not come out of its cup", stages=("ORDER",),
       dish=("FOOD_STUCK_IN_CUP",))
def _(rig, r):
    slot, rack = _next_cup(rig, "finish")
    rack[slot].glued = rack[slot].food.mass * 0.7


@fault("cup too old", "cup", "the cups have been in the counter for three hours", stages=("IDLE",))
def _(rig, r):
    rig.age_cups(180 * 60 - 120 - r.uniform(20, 1500))        # the first orders come while time runs out


@fault("counter too warm", "cup", "the counter breaks down and warms up", stages=("COOK", "IDLE"), lasting=True,
       dish=("NO_CUP", "NO_FINISH", "CUPS_LATE"))
def _(rig, r):
    rig.world.fault["counter_warm"] = 14.0
    rig.world.air = 14.0


@fault("clock wrong", "cup", "the clock of the controller jumps back by five hours", stages=("IDLE", "COOK"),
       dish=("NO_CUP", "NO_FINISH"))
def _(rig, r):
    rig.clock.wall_shift = -5 * 3600.0

# --- pumps --------------------------------------------------------------------------------------------

DOSING = {"PREPARE": (3.0, 60.0)}


for _p, _dish in (("cream", "cream_mushroom"), ("tomato", "tomato"), ("spice", "rose"), ("brine", "tomato")):
    @fault(f"{_p} container empty", "pump", f"{_p} runs out in the middle of a dose while the screen still shows some",
           stages=("ORDER", "PREPARE"), recipe=_dish, dish=("SAUCE_EMPTY",), window=DOSING)
    def _(rig, r, p=_p):
        rig.world.pumps[p].tank = r.uniform(0, 0.4) * rig.cfg.recipes["dishes"][rig.dish_a]["jug_g"].get(p, 10)

    @fault(f"{_p} pump blocked", "pump", f"the {_p} pump cannot turn", stages=("ORDER", "PREPARE"), recipe=_dish,
           dish=("PUMP_BLOCKED",), window=DOSING)
    def _(rig, r, p=_p):
        rig.world.pumps[p].blocked = True


for _share, _p, _dish in ((0.75, "tomato", "tomato"), (1.25, "cream", "cream_mushroom")):
    @fault(f"{_p} pump gives {abs(_share - 1) * 100:.0f} % {'more' if _share > 1 else 'less'}", "pump",
           f"the {_p} pump delivers {_share:.0%} of what machine.yaml says (worn or wrong hose)", stages=("ORDER",),
           recipe=_dish, lasting=True)
    def _(rig, r, p=_p, share=_share):
        pump = rig.world.pumps[p]
        pump.g_per_rev = share * pump.nominal


def _pump_runs(rig):
    return any(p.motor.move for p in rig.world.pumps.values())


@fault("pump door opened during a dose", "pump", "somebody opens the door in front of the pumps while one of them turns, for 5 to 60 seconds",
       stages=("PREPARE", "COOK"), dish=("BATH_TOO_LONG", "DRIED_OUT"))
def _(rig, r):
    s = r.uniform(5, 60)

    def act(rig):
        rig.world.pump_door_open = True
        rig.later(s, lambda rig: setattr(rig.world, "pump_door_open", False))
    _when(rig, _pump_runs, act)


@fault("pump door left open", "pump", "the door in front of the pumps stays open for 20 minutes", stages=("PREPARE", "COOK", "WASH"),
       dish=("PUMP_DOOR_OPEN", "BATH_TOO_LONG", "DRIED_OUT"))
def _(rig, r):
    rig.world.pump_door_open = True
    rig.later(1200.0, lambda rig: setattr(rig.world, "pump_door_open", False))


@fault("'refilled' pressed with an open pump door", "pump", "tomato runs out, somebody fills it up, presses the button and closes the door two minutes later",
       stages=("PREPARE",), recipe="tomato", dish=("SAUCE_EMPTY", "BATH_TOO_LONG"))
def _(rig, r):
    rig.world.pumps["tomato"].tank = 0.0
    rig.person.away_until = rig.world.t + 240

    def act(rig):
        rig.world.pump_door_open = True
        rig.world.refill("tomato")
        rig.press("refilled", liquid="tomato")
        rig.later(120.0, lambda rig: setattr(rig.world, "pump_door_open", False))
    _when(rig, lambda rig: any(n["code"] == "SAUCE_BLOCKED" for n in rig.machine.notes.as_list()), act)


@fault("pump door switch dead", "pump", "the coded switch of the pump door says open for ever and keeps the pumps without power",
       stages=("PREPARE", "COOK"), dish=("PUMP_DOOR_OPEN", "BATH_TOO_LONG", "DRIED_OUT"), lasting=True)
def _(rig, r):
    rig.world.fault["pump_door_switch"] = True


@fault("hoses in use for almost four hours", "pump", "the sauce hoses were rinsed 236 minutes ago", stages=("IDLE",))
def _(rig, r):
    s = 236 * 60
    rig.machine.store.put("lines", {"t": round(rig.machine.clock.wall() - s, 1)})
    for p in rig.world.pumps.values():
        p.used_t = rig.world.t - s


@fault("nobody rinses the hoses", "pump", "the hoses are due and nobody has time for half an hour", stages=("IDLE",))
def _(rig, r):
    s = 236 * 60
    rig.machine.store.put("lines", {"t": round(rig.machine.clock.wall() - s, 1)})
    for p in rig.world.pumps.values():
        p.used_t = rig.world.t - s
    real, end = rig.person.clean_lines, rig.world.t + 1800
    rig.person.clean_lines = lambda: real() if rig.world.t > end else iter([5.0])


@fault("emergency stop while the hoses are rinsed", "pump", "the red button is hit in the middle of the cleaning program for the hoses",
       stages=("IDLE",), stop=("EMERGENCY_STOP",))
def _(rig, r):
    s = 236 * 60
    rig.machine.store.put("lines", {"t": round(rig.machine.clock.wall() - s, 1)})
    for p in rig.world.pumps.values():
        p.used_t = rig.world.t - s
    wait = r.uniform(0, 60)
    _when(rig, lambda rig: rig.machine.mode == "cleaning" and _pump_runs(rig),
          lambda rig: rig.later(wait, lambda rig: setattr(rig.world, "estop", True)))


@fault("tomato hose beside the jug", "pump", "the end of the tomato hose has slipped out of its holder", stages=("ORDER",),
       recipe="tomato", dish=("SAUCE_EMPTY",), extra=("spilled",))
def _(rig, r):
    rig.world.pumps["tomato"].hose_off = True

# --- jug ----------------------------------------------------------------------------------------------


@fault("jug missing", "jug", "no jug stands on the jug scale", stages=("ORDER",), stop=("JUG_MISSING",))
def _(rig, r):
    rig.world.rack["J"] = None


@fault("jug not emptied", "jug", "somebody has put a jug with 90 g of old sauce in it on the scale", stages=("ORDER",),
       stop=("JUG_MISSING",))
def _(rig, r):
    from .parts import Stuff
    jug = rig.make_jug()
    jug.food.add(Stuff({"cream": 90.0}, 20.0))
    rig.world.put_cup("J", jug)


@fault("sauce sticks in the jug", "jug", "85 g of the sauce do not come out of the jug", stages=("PREPARE",),
       dish=("FOOD_STUCK_IN_CUP", "SAUCE_AMOUNT"))
def _(rig, r):
    rig.world.rack["J"].glued, rig.world.rack["J"].thick = 85.0, 0.0


@fault("more sauce stays in the jug than usual", "jug", "60 g of a tomato sauce stay in the jug, the most that is allowed",
       stages=("PREPARE",), recipe="tomato", dish=("SAUCE_AMOUNT",))
def _(rig, r):
    rig.world.rack["J"].glued, rig.world.rack["J"].thick = 60.0, 0.0


@fault("jug too old", "jug", "the jug has been in use for almost two hours", stages=("IDLE",))
def _(rig, r):
    rig.age_jug(120 * 60 - r.uniform(100, 1200))


@fault("jug scale drifts", "scale", "the jug scale drifts by 0.2 g per second", stages=("ORDER",), lasting=True,
       stop=("JUG_SCALE", "SCALE_RESTLESS", "JUG_MISSING", "JUG_SCALE_WRONG"),
       dish=("JUG_WEIGHT", "SCALES_DIFFER", "DOSE_OVER", "DOSE_SHORT", "SAUCE_EMPTY", "WEIGHT_OFF"))
def _(rig, r):
    rig.world.fault["jug_drift"] = r.choice((-0.2, 0.2))


@fault("jug scale reads 12 % wrong", "scale", "the jug scale has lost its calibration", stages=("ORDER",), lasting=True,
       stop=("JUG_SCALE", "JUG_SCALE_WRONG"), dish=("SCALES_DIFFER", "WEIGHT_OFF"))
def _(rig, r):
    rig.world.fault["jug_gain"] = r.choice((0.88, 1.12))


@fault("jug scale frozen", "scale", "the jug scale keeps sending the same weight", stages=("PREPARE", "COOK"), lasting=True,
       stop=("SCALE_BROKEN", "JUG_SCALE", "JUG_MISSING"),
       dish=("SAUCE_EMPTY", "JUG_WEIGHT", "SCALES_DIFFER", "PUMP_BLOCKED") + HALT)
def _(rig, r):
    rig.world.frozen["jug"] = round(rig.world.read_sensor("jug"), 1)


@fault("jug scale reports an error", "scale", "the jug scale sets its error bit", stages=("PREPARE", "COOK"), lasting=True,
       stop=("SCALE_BROKEN",), dish=HALT)
def _(rig, r):
    rig.world.fault["jug_error"] = True

# --- lids ---------------------------------------------------------------------------------------------

LID_STAGES = ("ORDER", "PREPARE", "COOK", "SERVE", "WASH")


@fault("something in the way of a lid", "lid", "a lid cannot move until a person takes something away", stages=LID_STAGES,
       stop=("LID_STUCK",), dish=HALT + ("NO_FINISH",))
def _(rig, r):
    rig.world.fault.update(lid_stuck=r.choice(("left", "right")), lid_block=True)


@fault("lid motor broken", "lid", "a lid never moves again", stages=("PREPARE", "SERVE"), stop=("LID_STUCK",),
       dish=HALT + ("NO_FINISH",), lasting=True)
def _(rig, r):
    rig.world.fault["lid_stuck"] = r.choice(("left", "right"))


for _which, _says in (("open", True), ("open", False), ("closed", True), ("closed", False)):
    @fault(f"lid switch '{_which}' always {'on' if _says else 'off'}", "lid",
           f"the switch '{_which}' of one lid says {'yes' if _says else 'no'} all the time", stages=("ORDER", "SERVE"),
           stop=("LID_STUCK", "LID_SWITCHES"), dish=HALT + ("NO_FINISH",), lasting=True)
    def _(rig, r, which=_which, says=_says):
        rig.world.fault["lid_switch"] = (r.choice(("left", "right")), which, says)

# --- bath ---------------------------------------------------------------------------------------------


@fault("bath gets cold", "bath", "the heater of the bath is broken", stages=("ORDER", "PREPARE", "COOK"), lasting=True,
       dish=("NO_BASKET", "BATH_TOO_LONG", "DRIED_OUT"))
def _(rig, r):
    rig.world.fault["bath_dead"] = True


@fault("bath loses water", "bath", "the drain tap of the bath leaks until a person closes it", stages=("ORDER", "PREPARE", "COOK"),
       stop=("STOPPED_BY_PERSON",), dish=("NO_BASKET", "BATH_TOO_LONG", "DRIED_OUT"))
def _(rig, r):
    rig.world.fault["bath_leak"] = 0.06


def _overflow(rig):
    rig.world.fault["overflow_blocked"] = True
    rig.world.bath_kg = max(rig.world.bath_kg, 12.45)


@fault("overflow of the bath blocked", "bath", "the overflow hose is blocked, the water rises above it", stages=("ORDER", "PREPARE", "COOK"),
       stop=("STOPPED_BY_PERSON",), dish=HALT)
def _(rig, r):
    _overflow(rig)


@fault("high water switch always on", "bath", "the upper float switch of the bath says 'too high' for ever", stages=("ORDER", "PREPARE", "COOK"),
       stop=("STOPPED_BY_PERSON",), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["bath_high_stuck"] = True


@fault("bath level switch dead", "bath", "the level switch of the bath says 'too little water' for ever",
       stages=("ORDER", "COOK"), lasting=True, stop=("STOPPED_BY_PERSON",), dish=("NO_BASKET", "BATH_TOO_LONG", "DRIED_OUT"))
def _(rig, r):
    rig.world.fault["bath_level_dead"] = True


@fault("bath thermometer frozen, bath cold", "bath", "the bath thermometer goes on showing 96 C while the water gets cold",
       stages=("ORDER", "PREPARE", "COOK"), stop=("BATH_SENSOR_DEAD",), dish=("BATH_SENSOR_DEAD",) + HALT, lasting=True)
def _(rig, r):
    rig.world.frozen["bath"] = 96.0
    rig.world.fault["bath_dead"] = True


@fault("basket left behind", "bath", "the tool does not get the basket out of the bath", stages=("COOK",),
       stop=("BASKET_LOST", "CUPS_NOT_FOUND"), dish=HALT)
def _(rig, r):
    w = rig.world

    def watch(rig):
        x, y, z = w.tcp
        near = abs(y - 440) < 5 and x > 1000 and w.tool_cup is None
        if near:
            w.fault["grip_miss"] = True
        elif x < 900:
            w.fault.pop("grip_miss", None)
        if rig.machine and rig.machine.mode == "stopped":
            w.fault.pop("grip_miss", None)
        else:
            rig.later(0.1, watch)
    watch(rig)

# --- used baskets -------------------------------------------------------------------------------------


def _old_baskets(rig, n) -> list:
    from .parts import Cup, Stuff
    return [Cup("basket", "penne", 260.0, Stuff()) for _ in range(n)]


@fault("used baskets not taken out", "used baskets", "somebody presses \"Used baskets taken out\", but the baskets are still there",
       stages=("ORDER",), stop=("USED_BASKETS_BLOCKED",), dish=HALT)
def _(rig, r):
    w = rig.world
    w.used_stack.extend(_old_baskets(rig, r.randint(2, 6)))
    w._stack_height()
    w.stack_lie = True


@fault("used baskets taken out, nobody says so", "used baskets", "the stack is taken out, but the button is not pressed", stages=("ORDER",),
       extra=("let go",), stop=("CUP_STUCK_IN_TOOL",))
def _(rig, r):
    n = r.randint(2, 5)
    rig.machine.store.put("used", {"n": n, "steps": n})
    rig.world.stack_lie = True


@fault("place for used baskets full", "used baskets", "seven baskets stand there and nobody comes for ten minutes", stages=("ORDER",))
def _(rig, r):
    w = rig.world
    w.used_stack.extend(_old_baskets(rig, 7))
    w._stack_height()
    rig.machine.store.put("used", {"n": 7, "steps": 7})
    rig.person.away_until = w.t + 600


@fault("lids have been open for 2 minutes", "lid", "altogether, since the cups were put in", stages=("IDLE",),
       dish=("NO_FINISH",))
def _(rig, r):
    rig.lids_were_open(115)


@fault("counter air a little too warm", "cup", "the air in the counter rises to 1.7 C, the food stays cold enough", stages=("IDLE", "COOK"),
       lasting=True, dish=("NO_CUP", "NO_FINISH"))
def _(rig, r):
    rig.world.fault["counter_warm"] = 1.7
    rig.world.air = 1.7

# --- heat ---------------------------------------------------------------------------------------------

HEATING = {"COOK": (5.0, 120.0)}


@fault("food thermometer frozen", "heat", "infrared sensor keeps sending the same value", stages=("COOK", "MIX"),
       stop=("IR_BROKEN", "IR_DOUBT"), dish=("IR_BROKEN",), window={"COOK": (5.0, 130.0)}, lasting=True)
def _(rig, r):
    rig.world.frozen["ir"] = round(rig.world.read_sensor("ir"), 1)


@fault("food thermometer wild", "heat", "infrared sensor sends nonsense", stages=("COOK", "MIX"), stop=("IR_BROKEN", "IR_DOUBT"),
       dish=("IR_BROKEN",), window={"COOK": (5.0, 130.0)}, lasting=True)
def _(rig, r):
    rig.world.fault["ir_wild"] = r.choice((-40.0, 0.0, 650.0, 3276.7))


for _d in (20, -20):
    @fault(f"food thermometer {_d:+d} C", "heat", f"infrared sensor reads {abs(_d)} C too {'high' if _d > 0 else 'low'} (dirty lens)",
           stages=("ORDER", "COOK"), stop=("IR_BROKEN", "IR_DOUBT", "HEATER_WEAK"), dish=("IR_BROKEN", "HEATER_WEAK"),
           window={"COOK": (5.0, 130.0)})
    def _(rig, r, d=_d):
        rig.world.fault["ir_shift"] = float(d)
        rig.world.fault["ir_dirt"] = True


@fault("heater dead", "heat", "cook head does not heat", stages=("ORDER", "COOK"), stop=("HEATER_DEAD", "HEATER_WEAK", "USED_BASKETS_NO_ROOM"),
       dish=("HEATER_DEAD", "HEATER_WEAK"), window=HEATING, quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["heater"] = "dead"


@fault("heater weak", "heat", "cook head gives only 40 % of its power", stages=("ORDER", "COOK"),
       stop=("HEATER_WEAK", "HEATER_DEAD", "USED_BASKETS_NO_ROOM"), dish=("HEATER_WEAK", "HEATER_DEAD"), window={"COOK": (5.0, 60.0)}, lasting=True)
def _(rig, r):
    rig.world.fault.update(heater="weak", heater_share=0.4)


@fault("heater stuck on", "heat", "cook head heats with 3 kW whenever it has power", stages=("COOK", "SERVE", "MIX", "POUR", "WASH"),
       stop=("HEATER_STUCK", "IR_BROKEN"), dish=("IR_BROKEN", "TOO_HOT", "INTERRUPTED"), window=HEATING, lasting=True)
def _(rig, r):
    rig.world.fault["heater"] = "stuck"


@fault("heat relay welded", "heat", "contact of the heat relay stays closed", stages=("COOK", "SERVE", "MIX", "POUR", "WASH"),
       stop=("HEATER_STUCK",), dish=("INTERRUPTED",), window=HEATING, lasting=True)
def _(rig, r):
    rig.world.welded.add("heat")


@fault("contactor K5 sticks", "safety", "one of the two contactors of the 24 V branch does not open in an emergency stop",
       stages=("PREPARE", "FILL", "COOK", "POUR", "WASH"), stop=("EMERGENCY_STOP", "CHAIN_OPEN"), dish=HALT,
       quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["k5_sticks"] = True
    rig.later(r.uniform(0, 4), lambda rig: setattr(rig.world, "estop", True))


@fault("contactors K5 and K7 stick", "safety", "the 24 V branch keeps its power in an emergency stop",
       stages=("PREPARE", "FILL", "COOK", "POUR", "WASH"), stop=("EMERGENCY_STOP", "CONTACTOR_STUCK", "USED_BASKETS_NO_ROOM"), dish=HALT,
       quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault.update(k5_sticks=True, k7_sticks=True)
    rig.later(r.uniform(0, 4), lambda rig: setattr(rig.world, "estop", True))


@fault("thermostat trips", "heat", "the overheating protection of the cook head opens", stages=("COOK", "WASH"),
       stop=("THERMOSTAT",), dish=HALT, extra=("thermostat",), quiet_ok=False)
def _(rig, r):
    rig.world.thermostat_ok = False


@fault("air of the lenses fails", "heat", "the small air pump that keeps the two infrared lenses clean stops", stages=("COOK", "POUR", "WASH"),
       stop=("THERMOSTAT",), dish=HALT, quiet_ok=False)
def _(rig, r):
    rig.world.fault["lens_air"] = True


# The check of the infrared sensors in the morning, with the first order of the day.


def _morning(rig):
    rig.machine.store.update({"lens_t": rig.machine.clock.wall() - 86400.0, "lens_air_t": None})


@fault("lens check due", "heat", "nothing is broken, a new day has begun", stages=("IDLE",))
def _(rig, r):
    _morning(rig)


for _share, _text in ((0.5, "half"), (0.85, "85 % of the radiation"), (0.0, "nothing")):
    @fault(f"lens of the pot sensor lets {_text} through", "heat", f"limit relay would trip at {'about 365 C' if _share == 0.5 else 'about 260 C' if _share else 'no temperature'} "
           "instead of 230 C; the morning check is due", stages=("IDLE",), stop=("LENS_DOUBT",), quiet_ok=False)
    def _(rig, r, share=_share):
        rig.world.pot_glass, rig.world.fault["pot_dirt"] = share, True
        _morning(rig)


@fault("limit relay shows a wrong value", "heat", "the pot sensor itself is broken, wiping does not help; the morning check is due",
       stages=("IDLE",), stop=("LENS_DOUBT",), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.pot_glass = 0.6
    _morning(rig)


@fault("lens air button does nothing", "heat", "the pressure switch of the lens air is stuck closed; the morning check is due", stages=("IDLE",),
       stop=("LENS_AIR_FAILED",), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["air_switch"] = True
    _morning(rig)


@fault("lens air does not come back", "heat", "the air pump stops for good when the button is pressed in the morning", stages=("IDLE",),
       stop=("THERMOSTAT",), quiet_ok=False, lasting=True)
def _(rig, r):
    _morning(rig)

    def watch(rig):
        if rig.world.air_button:
            rig.world.fault["lens_air"] = True
            rig.after_scan.remove(watch)
    rig.after_scan.append(watch)


@fault("heater dead in the morning", "heat", "cook head does not heat; the morning check is due", stages=("IDLE",), stop=("LENS_NO_BOIL", "HEATER_DEAD"),
       quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["heater"] = "dead"
    _morning(rig)


@fault("heater weak in the morning", "heat", "cook head gives only 40 % of its power; the morning check is due", stages=("IDLE",),
       stop=("LENS_NO_BOIL", "LENS_IR", "HEATER_WEAK"), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault.update(heater="weak", heater_share=0.4)
    _morning(rig)


@fault("food thermometer sees half in the morning", "heat", "a film on the lens of the food thermometer: right in cold water, far too low in hot; "
       "the morning check is due", stages=("IDLE",), stop=("LENS_NO_BOIL", "LENS_IR", "IR_DOUBT"), quiet_ok=False)
def _(rig, r):
    rig.world.fault.update(ir_glass=0.5, ir_dirt=True)
    _morning(rig)


@fault("food thermometer frozen in the morning", "heat", "infrared sensor keeps sending the same value; the morning check is due", stages=("IDLE",),
       stop=("IR_BROKEN", "IR_DOUBT", "LENS_NO_BOIL"), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.frozen["ir"] = 57.0
    _morning(rig)


@fault("nobody looks at the limit relay", "heat", "the person has gone away when the water boils in the morning", stages=("IDLE",), stop=("LENS_LATE",),
       quiet_ok=False)
def _(rig, r):
    _morning(rig)

    def watch(rig):
        if rig.person.asks("LENS_CHECK"):
            rig.person.job, rig.person.away_until, rig.person.wake = None, rig.world.t + 240.0, 0.0
            rig.after_scan.remove(watch)
    rig.after_scan.append(watch)


def _while_boiling(rig, r, action):
    """action(rig) at some moment while the drum is heated for the morning check."""
    _morning(rig)

    def watch(rig):
        if rig.machine and rig.machine.content.state == "water" and rig.world.heat_w > 0:
            rig.after_scan.remove(watch)
            rig.later(r.uniform(1, 90), action)
    rig.after_scan.append(watch)


@fault("emergency stop while the water boils", "safety", "red button during the check of the infrared sensors", stages=("IDLE",), stop=("EMERGENCY_STOP",),
       quiet_ok=False)
def _(rig, r):
    _while_boiling(rig, r, lambda rig: setattr(rig.world, "estop", True))


@fault("power cut while the water boils", "power", "20 s without mains during the check of the infrared sensors", stages=("IDLE",), stop=POWER,
       quiet_ok=False)
def _(rig, r):
    _while_boiling(rig, r, lambda rig: rig.blackout(20.0))


@fault("drum stops while the water boils", "drum", "the drum motor dies during the check of the infrared sensors", stages=("IDLE",),
       stop=("DRUM_NOT_TURNING",), quiet_ok=False, lasting=True)
def _(rig, r):
    _while_boiling(rig, r, lambda rig: rig.world.fault.__setitem__("drum_dead", True))


# The overheat test of the electrician (test S4a). It is asked for while the machine has nothing to do.


def _overheat(rig, during=None, r=None):
    rig.world.electrician_here = True
    p = rig.person
    p.job, p.wake = p.overheat_test(), 0.0
    if during:
        def watch(rig):
            if rig.world.heat_w > 0 and rig.world.drum.water + rig.world.drum.food.mass < 20:
                rig.after_scan.remove(watch)
                rig.later(r.uniform(5, 60), during)
        rig.after_scan.append(watch)


OVERHEAT = ("OVERHEAT_PASSED", "OVERHEAT_FAILED")


@fault("overheat test", "service", "nothing is broken, the electrician does test S4(a)", stages=("IDLE",), stop=("OVERHEAT_PASSED",), quiet_ok=False)
def _(rig, r):
    _overheat(rig)


@fault("overheat test, protection too late", "service", "the pot sensor sees only half: the person at the stop button has to act at 260 C", stages=("IDLE",),
       stop=("EMERGENCY_STOP", "OVERHEAT_FAILED"), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.pot_glass = 0.5
    _overheat(rig)


@fault("overheat test, cooker weak", "service", "the pot does not get hot enough within 240 s", stages=("IDLE",), stop=("OVERHEAT_FAILED",), quiet_ok=False,
       lasting=True)
def _(rig, r):
    rig.world.fault.update(heater="weak", heater_share=0.45)
    _overheat(rig)


@fault("overheat test, contactors K1 and K2 slow", "service", "the cooker keeps its supply for 4 s after the cut, and the heat relay has welded, too",
       stages=("IDLE",), stop=("OVERHEAT_FAILED", "HEATER_STUCK"), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["k1k2_slow"] = 4.0
    _overheat(rig, lambda rig: rig.world.welded.add("heat"), r)


@fault("emergency stop in the overheat test", "service", "red button while the empty drum is heated", stages=("IDLE",),
       stop=("EMERGENCY_STOP", "OVERHEAT_FAILED"), quiet_ok=False)
def _(rig, r):
    _overheat(rig, lambda rig: setattr(rig.world, "estop", True), r)


@fault("power cut in the overheat test", "service", "20 s without mains while the empty drum is heated", stages=("IDLE",),
       stop=POWER + ("OVERHEAT_FAILED",), quiet_ok=False)
def _(rig, r):
    _overheat(rig, lambda rig: rig.blackout(20.0), r)


@fault("drum stops in the overheat test", "service", "the drum motor dies while the empty drum is heated", stages=("IDLE",),
       stop=("DRUM_NOT_TURNING", "OVERHEAT_FAILED"), quiet_ok=False, lasting=True)
def _(rig, r):
    _overheat(rig, lambda rig: rig.world.fault.__setitem__("drum_dead", True), r)

# --- drum ---------------------------------------------------------------------------------------------


@fault("drum motor dead", "drum", "the drum stops turning", stop=("DRUM_NOT_TURNING",),
       stages=("FILL", "COOK", "SERVE", "MIX", "POUR", "WASH"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["drum_dead"] = True


@fault("drum tilt stuck", "drum", "the drum cannot tilt any more, wherever it stands", stop=("TILT_STUCK", "TILT_BLIND"),
       stages=("FILL", "COOK", "SERVE", "MIX", "POUR", "WASH"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["tilt_stuck"] = True


@fault("tilt relay welded", "drum", "contact of a tilt relay stays closed", stages=("COOK", "WASH"),
       stop=("TILT_STUCK", "TILT_BLIND", "DRUM_DRIFTS", "DRUM_OFF_LOAD", "TILT_WRONG_WAY", "LOADER_OVER_DRUM"), dish=HALT, lasting=True,
       extra=("runs on",))
def _(rig, r):
    rig.world.welded.add(r.choice(("drum_up", "drum_down")))


@fault("drum sags slowly", "drum", "the drum sinks by 0.5 deg/s all the time", stop=("DRUM_DRIFTS", "DRUM_OFF_LOAD",
       "LOADER_OVER_DRUM", "FOOD_STUCK_IN_DRUM"), dish=HALT, lasting=True, extra=("ran out", "ran out beside", "spilled"))
def _(rig, r):
    rig.world.fault["drum_drift"] = -0.5


@fault("drum falls while the loader is inside", "drum", "the drum leaves LOAD with 3 deg/s while the loader is above it (rule 11)",
       stages=("FILL", "SERVE"), window={"FILL": (3.0, 9.0), "SERVE": (3.0, 9.0)},
       stop=("DRUM_OFF_LOAD", "LOADER_OVER_DRUM", "DRUM_DRIFTS", "FOOD_STUCK_IN_DRUM"), dish=HALT, lasting=True,
       extra=("spilled", "ran out", "ran out beside"))
def _(rig, r):
    rig.world.fault["drum_drift"] = -3.0


@fault("angle sensor frozen", "drum", "inclinometer keeps sending the same angle", lasting=True,
       stop=("TILT_STUCK", "TILT_BLIND", "ANGLE_UNKNOWN", "DRUM_DRIFTS", "LOADER_OVER_DRUM"), dish=HALT)
def _(rig, r):
    rig.world.frozen["incl"] = round(rig.world.read_sensor("incl"), 2)


@fault("angle sensor slips", "drum", "inclinometer has come loose and reads 6 deg wrong", stages=("PREPARE", "COOK", "WASH"),
       stop=("ANGLE_SLIPPED", "DRUM_DRIFTS", "DRUM_OFF_LOAD", "TILT_STUCK", "ANGLE_UNKNOWN", "LOADER_OVER_DRUM"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["incl_shift"] = r.choice((-6.0, 6.0))

# --- trough, wheel, bowls -----------------------------------------------------------------------------


@fault("trough stuck", "trough", "the trough stops half way", stages=("MIX", "POUR", "WASH"), stop=("TROUGH_STUCK",),
       dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["trough_stuck"] = r.uniform(30, 175)


for _end in ("wash", "park"):
    @fault(f"trough switch '{_end}' dead", "trough", f"the end switch '{_end}' of the trough never closes again",
           stages=("COOK", "MIX", "POUR", "WASH"), stop=("TROUGH_STUCK", "TROUGH_LOST"), dish=HALT, lasting=True)
    def _(rig, r, end=_end):
        rig.world.fault["trough_switch"] = end


@fault("bowl jams the wheel", "bowl", "a bowl jams the wheel until a person frees it", stages=("COOK", "MIX", "POUR", "WASH"),
       stop=("WHEEL_BLOCKED",), dish=HALT)
def _(rig, r):
    rig.world.wheel.blocked = rig.world.wheel.obstacle = True


@fault("wheel switch dead", "bowl", "home switch of the wheel never closes again", stages=("COOK", "WASH"),
       stop=("WHEEL_HOME",), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["wheel_home_dead"] = True


@fault("bowls missing", "bowl", "nobody has put bowls on the wheel", stages=("ORDER",))
def _(rig, r):
    rig.world.pockets[:] = [None] * 5


@fault("bowl stolen", "bowl", "somebody has taken all empty bowls off the wheel", stages=("COOK", "MIX"))
def _(rig, r):
    rig.world.pockets[:] = [b if b and b.food.mass > 5 else None for b in rig.world.pockets]


@fault("two bowls stuck together", "bowl", "every place holds two bowls stuck together", stages=("ORDER",))
def _(rig, r):
    for i, b in enumerate(rig.world.pockets):
        if b and b.food.mass < 5:
            rig.world.pockets[i] = rig.make_bowl(2)


@fault("bowl not taken", "bowl", "nobody takes the finished bowl for 25 minutes", stages=("WASH",), dish=("NOBODY_TAKES",))
def _(rig, r):
    rig.person.away_until = rig.world.t + 1500


@fault("no bowls and nobody there", "bowl", "all bowls are gone and nobody comes for 20 minutes", stages=("COOK",),
       dish=("NOBODY_TAKES",))
def _(rig, r):
    rig.world.pockets[:] = [None] * 5
    rig.person.away_until = rig.world.t + 1200

# --- water --------------------------------------------------------------------------------------------


@fault("no wash water", "water", "the hot water tap is closed", stages=("COOK", "WASH"), stop=("NO_WATER",))
def _(rig, r):
    rig.world.fault["no_water"] = "tap"


@fault("drain blocked", "water", "the trough does not empty any more", stages=("COOK", "WASH"), stop=("DRAIN_BLOCKED",))
def _(rig, r):
    rig.world.fault["drain_blocked"] = True


@fault("water valve stuck open", "water", "the wash water valve does not close", stages=("WASH",), stop=("WATER_RUNS", "DRAIN_BLOCKED"))
def _(rig, r):
    def when_open(rig):
        if rig.world.flow > 0:
            rig.world.fault["valve_stuck"] = True
        else:
            rig.later(0.1, when_open)
    when_open(rig)


@fault("wash water too hot", "water", "the hot water comes with 75 C", stages=("COOK",), stop=("WATER_TOO_HOT",))
def _(rig, r):
    rig.world.fault["water_hot"] = 18.0

# --- scales -------------------------------------------------------------------------------------------

for _s, _label in (("wrist", "loader scale"), ("bowl", "bowl scale")):
    @fault(f"{_label} drifts", "scale", f"{_label} drifts by 1 g per second", stages=("ORDER",), lasting=True,
           stop=("WRIST_ZERO", "CUP_STUCK_IN_TOOL", "UNKNOWN_CUP", "SCALE_RESTLESS"), dish=("FOOD_STUCK_IN_CUP", "WEIGHT_OFF", "SAUCE_AMOUNT"))
    def _(rig, r, s=_s):
        rig.world.fault[s + "_drift"] = r.choice((-1.0, 1.0))

    @fault(f"{_label} frozen", "scale", f"{_label} keeps sending the same weight", lasting=True,
           stop=("SCALE_BROKEN", "CUP_STUCK_IN_TOOL"), dish=HALT + ("WEIGHT_OFF", "FOOD_STUCK_IN_CUP"))
    def _(rig, r, s=_s):
        rig.world.frozen[s] = round(rig.world.read_sensor(s), 1)

    @fault(f"{_label} reports an error", "scale", f"{_label} sets its error bit", stages=("PREPARE", "COOK", "POUR", "WASH"),
           stop=("SCALE_BROKEN",), dish=HALT, lasting=True)
    def _(rig, r, s=_s):
        rig.world.fault[s + "_error"] = True

# --- people and power ---------------------------------------------------------------------------------


@fault("door forced open", "safety", "somebody opens the locked loading door by force", stop=("DOOR_OPEN",), dish=HALT,
       quiet_ok=False)
def _(rig, r):
    rig.world.open_door(force=True)


def _pulls(rig, then=None):
    """Somebody pulls at the door without a pause until it opens, and closes it again some seconds later."""
    def pull(rig):
        if rig.world.open_door():
            rig.later(5.0, lambda rig: rig.world.close_door())
        else:
            rig.later(0.1, pull)
    pull(rig)


def _fast(rig):
    return abs(rig.world.x.speed) > 250.0


@fault("stop at full speed, door pulled at once", "safety", "the red button is hit while the loader runs, and somebody pulls at the door without a pause",
       stages=ARM, stop=("EMERGENCY_STOP", "DOOR_OPEN"), dish=HALT)
def _(rig, r):
    def act(rig):
        rig.world.estop = True
        _pulls(rig)
    _when(rig, _fast, act)


@fault("door lock timer missing", "safety", "the hardware timer of the door locks does not work; somebody presses Stop and pulls at the door at once",
       stages=ARM, stop=("STOPPED_BY_PERSON", "DOOR_OPEN"), dish=HALT, lasting=True)
def _(rig, r):
    def act(rig):
        rig.world.fault["door_timer"] = True
        rig.press("stop_now")
        _pulls(rig)
    _when(rig, _fast, act)


@fault("drive X does not brake", "safety", "the quick-stop input of drive X is not connected, the red button is hit at full speed and somebody "
       "pulls at the door", stages=ARM, stop=("EMERGENCY_STOP", "DOOR_OPEN", "DRIVE_NO_BRAKE"), dish=HALT, lasting=True)
def _(rig, r):
    def act(rig):
        rig.world.x.faults.add("no_brake")
        rig.world.estop = True
        _pulls(rig)
    _when(rig, _fast, act)


@fault("drive X does not brake, door lock timer missing", "safety", "both at the same time, after Stop on the screen", stages=ARM,
       stop=("STOPPED_BY_PERSON", "DOOR_OPEN", "DRIVE_NO_BRAKE"), dish=HALT, lasting=True)
def _(rig, r):
    def act(rig):
        rig.world.x.faults.add("no_brake")
        rig.world.fault["door_timer"] = True
        rig.press("stop_now")
        _pulls(rig)
    _when(rig, _fast, act)


@fault("emergency stop", "safety", "somebody presses the red button", stop=("EMERGENCY_STOP",), dish=HALT, quiet_ok=False)
def _(rig, r):
    rig.world.estop = True


def _open(rig, seconds, force=False):
    w = rig.world
    if not w.flap_open and w.open_flap(force):
        rig.later(seconds, lambda rig: w.close_flap())


@fault("window opened and closed", "safety", "somebody opens the window as soon as it is unlocked and closes it after some seconds")
def _(rig, r):
    s = r.uniform(0.3, 8.0)
    _when(rig, lambda rig: not rig.world.bolt, lambda rig: _open(rig, s))


@fault("window opened again and again", "safety", "somebody opens the window every few seconds whenever it is unlocked, for three minutes",
       stages=("PREPARE", "COOK", "POUR", "WASH"))
def _(rig, r):
    for i in range(30):
        rig.later(i * r.uniform(5, 7), lambda rig: _open(rig, r.uniform(0.2, 3.0)))


@fault("window left open", "safety", "somebody opens the window as soon as it is unlocked and leaves it open for 20 minutes",
       dish=("NOBODY_TAKES",) + HALT, stages=("PREPARE", "COOK", "MIX", "POUR", "WASH"))
def _(rig, r):
    def act(rig):
        rig.person.away_until = rig.world.t + 1210
        _open(rig, 1200.0)
    _when(rig, lambda rig: not rig.world.bolt and not rig.world.flap_open, act)


@fault("window torn open during a move", "safety", "somebody tears the locked window open while the wheel or the trough moves, for some seconds",
       stages=("PREPARE", "MIX", "POUR", "WASH"))
def _(rig, r):
    s, wait = r.uniform(1.0, 8.0), r.uniform(0.0, 1.5)

    def moving(rig):
        w = rig.world
        return abs(w.wheel.speed) > 0.5 or abs(w.trough_v) > 1.0
    _when(rig, moving, lambda rig: rig.later(wait, lambda rig: _open(rig, s, True)))


@fault("window switch stays open", "safety", "the switch of the window never says any more that it is closed and locked",
       stages=("PREPARE", "COOK", "POUR", "WASH"), stop=("FLAP_NOT_LOCKED",), dish=HALT, quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["flap_switch"] = "open"


@fault("window switch stays closed", "safety", "the switch of the window says closed and locked all the time",
       stages=("PREPARE", "COOK", "POUR", "WASH"), stop=("FLAP_SWITCHES", "FLAP_STUCK"), dish=HALT, quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["flap_switch"] = "locked"


@fault("window does not unlock", "safety", "the unlock relay or the magnet of the window lock is dead",
       stages=("COOK", "WASH"), stop=("FLAP_STUCK",), dish=HALT + ("NOBODY_TAKES",), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["flap_magnet"] = True


@fault("window unlock relay welded", "safety", "the contact of the unlock relay stays closed: the window cannot be locked any more",
       stages=("PREPARE", "COOK", "POUR", "WASH"), stop=("FLAP_NOT_LOCKED",), dish=HALT, quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.welded.add("flap_unlock")


@fault("pump drives without power", "device", "the fuse of the four sauce pumps blows", stages=("PREPARE", "COOK", "WASH"),
       stop=("DEVICE_LOST", "DRIVE_SILENT"), dish=HALT + ("PUMP_BLOCKED",), quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["pump_fuse"] = True


@fault("pump supply dips", "device", "the four sauce pumps lose their supply for half a second while one of them runs",
       stages=("PREPARE", "COOK"), stop=("DEVICE_LOST", "DRIVE_SILENT"), dish=HALT + ("PUMP_BLOCKED",))
def _(rig, r):
    def act(rig):
        rig.world.fault["pump_fuse"] = True
        rig.later(0.5, lambda rig: rig.world.fault.pop("pump_fuse", None))
    _when(rig, lambda rig: any(p.motor.move for p in rig.world.pumps.values()), act)


@fault("program killed", "power", "the control program dies and is started again after some seconds", stop=POWER, dish=HALT,
       quiet_ok=False)
def _(rig, r):
    rig.crash(r.uniform(2, 20))


@fault("power cut 10 s", "power", "the mains fail for 10 seconds", stop=POWER, dish=HALT, quiet_ok=False)
def _(rig, r):
    rig.blackout(10.0)


@fault("power cut 15 min", "power", "the mains fail for 15 minutes", stop=POWER, dish=HALT, quiet_ok=False)
def _(rig, r):
    rig.blackout(900.0)


def _when(rig, condition, action, tries=3000) -> None:
    if condition(rig):
        action(rig)
    elif tries:
        rig.later(0.2, lambda rig: _when(rig, condition, action, tries - 1))


for _s in (10, 900):
    @fault(f"power cut {_s} s with a basket in the bath", "power", f"the mains fail for {_s} s while pasta is in the hot water",
           stages=("PREPARE",), stop=POWER, dish=HALT, quiet_ok=False)
    def _(rig, r, s=_s):
        wait = r.uniform(3, 40)
        _when(rig, lambda rig: rig.world.rack["B1"] is not None and rig.world.rack["B1"].bath_s > wait,
              lambda rig: rig.blackout(float(s)))

    @fault(f"power cut {_s} s with a full jug", "power", f"the mains fail for {_s} s while the weighed sauce waits in the jug",
           stages=("PREPARE",), stop=POWER, dish=HALT, quiet_ok=False)
    def _(rig, r, s=_s):
        _when(rig, lambda rig: rig.machine is not None and rig.machine.jug.state == "full", lambda rig: rig.blackout(float(s)))


def _jug_low(rig):
    """The jug in the tool at the dosing place, not yet clear of the nozzles."""
    w = rig.world
    return w.tool_cup is not None and w.tool_cup.kind == "jug" and w.tcp[2] < 1060


@fault("power cut with the jug below the nozzles", "power", "the mains fail while the tool holds the full or the empty jug at the dosing place",
       stages=("FILL", "COOK"), window={"FILL": (0.0, 0.1), "COOK": (0.0, 0.1)}, stop=POWER, dish=HALT, quiet_ok=False)
def _(rig, r):
    wait = r.uniform(0.0, 1.5)
    _when(rig, _jug_low, lambda rig: rig.later(wait, lambda rig: rig.blackout(20.0)))


@fault("emergency stop with the jug below the nozzles", "power", "the red button is hit while the tool holds the jug at the dosing place",
       stages=("FILL", "COOK"), window={"FILL": (0.0, 0.1), "COOK": (0.0, 0.1)}, stop=("EMERGENCY_STOP",), dish=HALT, quiet_ok=False)
def _(rig, r):
    wait = r.uniform(0.0, 1.5)
    _when(rig, _jug_low, lambda rig: rig.later(wait, lambda rig: setattr(rig.world, "estop", True)))


for _s in (10, 900):
    @fault(f"power cut {_s} s with a used basket in the tool", "power", f"the mains fail for {_s} s while the empty wet basket is on its way out",
           stages=("SERVE",), window={"SERVE": (0.0, 0.1)}, stop=POWER, dish=HALT, quiet_ok=False)
    def _(rig, r, s=_s):
        wait = r.uniform(0.0, 9.0)
        _when(rig, lambda rig: rig.world.tool_cup is not None and rig.world.tool_cup.kind == "basket"
              and rig.world.tool_cup.food.mass < 40 and rig.world.tilt.mech < 5,
              lambda rig: rig.later(wait, lambda rig: rig.blackout(float(s))))


@fault("power cut while swimming pasta is lifted", "power", "the mains fail for 10 s while the loader moves the ravioli up and down in the bath",
       stages=("PREPARE",), window={"PREPARE": (0.0, 0.1)}, recipe="ravioli_cream", stop=POWER, dish=HALT, quiet_ok=False)
def _(rig, r):
    wait = r.uniform(0.0, 4.0)
    _when(rig, lambda rig: rig.world.tool_cup is not None and rig.world.tool_cup.bath_s > 30 and not rig.world.lifted,
          lambda rig: rig.later(wait, lambda rig: rig.blackout(10.0)))


@fault("food sticks to the drum wall, comes off", "drum", "70 to 123 g hang on the wall of the drum, the second turn brings most of it",
       stages=("SERVE",))
def _(rig, r):
    rig.world.fault.update(sticky_drum=r.uniform(70, 123), sticky_share=0.17)


@fault("food sticks to the drum wall, stays", "drum", "70 to 123 g hang on the wall of the drum and do not come off", stages=("SERVE",),
       stop=("FOOD_STUCK_IN_DRUM",), dish=("WEIGHT_OFF",) + HALT, quiet_ok=False)
def _(rig, r):
    rig.world.fault.update(sticky_drum=r.uniform(70, 123), sticky_share=0.0)


@fault("memory unreadable", "power", "power cut, and the journal is damaged in the middle",
       stop=POWER + ("UNKNOWN_CUP", "LOADER_OVER_DRUM"), dish=HALT,
       quiet_ok=False)
def _(rig, r):
    rig.blackout(20.0, damage=True)


@fault("disk full", "power", "the controller cannot write to its disk any more", stop=("STORAGE",) + POWER, dish=HALT,
       quiet_ok=False, stages=("PREPARE", "COOK", "POUR", "WASH"))
def _(rig, r):
    rig.disk_full()


# --- the sauce of the next dish waits for its cups ------------------------------------------------------


def _sold_out(rig) -> None:
    """Only the cups of the first dish are left in the counter: the sauce of the second one is weighed, then it waits for the loading."""
    m, w = rig.machine, rig.world
    keep = {*m.line.reserved(), (m.store["held"] or {}).get("home")}
    for n in w.slots:
        if n not in keep and w.rack[n] is not None:
            w.rack[n] = None
            m.inventory.set_slot(n, "empty")


def _sauce_waits(rig) -> bool:
    m = rig.machine
    return m is not None and m.line.next is not None and m.line.next.parked and m.jug.state == "full"


def _doors_open(rig) -> bool:
    """Somebody loads cups, and the weighed sauce stands beside them."""
    m = rig.machine
    return m is not None and m.mode == "loading" and rig.world.door_open and m.jug.state == "full"


WAITING = {"stages": ("FILL",), "window": {"FILL": (0.0, 0.1)}, "recipe": "cream_mushroom", "second": "tomato"}


@fault("cups of the next dish missing", "jug", "only the cups of the first dish are in the counter", **WAITING)
def _(rig, r):
    _sold_out(rig)


def _hand_in_jug(rig, grams: float, what: str = "parmesan") -> None:
    from .parts import Stuff
    jug = rig.world.rack["J"]
    if grams > 0:
        jug.food.add(Stuff({what: grams}, 10.0))
    else:
        jug.food.take(-grams / jug.food.mass)
    jug.hand_g += abs(grams)


for _what, _lo, _hi in (("something falls into the filled jug while cups are loaded", 6, 40),
                        ("sauce is spilled from the filled jug while cups are loaded", -80, -6)):
    @fault(_what, "jug", f"{abs(_lo) if _lo > 0 else abs(_hi)} to {_hi if _lo > 0 else abs(_lo)} g, and nobody says so", **WAITING)
    def _(rig, r, lo=_lo, hi=_hi):
        _sold_out(rig)
        grams = r.uniform(lo, hi)
        _when(rig, _doors_open, lambda rig: _hand_in_jug(rig, grams), 6000)


@fault("filled jug taken out and put back while cups are loaded", "jug", "somebody lifts it out to reach something and puts it back, nothing is spilled", **WAITING)
def _(rig, r):
    _sold_out(rig)

    def act(rig):
        jug, rig.world.rack["J"] = rig.world.rack["J"], None
        rig.later(1.0, lambda rig: rig.world.rack.__setitem__("J", jug))
    _when(rig, _doors_open, act, 6000)


@fault("filled jug exchanged while cups are loaded", "jug", "somebody puts a clean jug there without being asked, and does not press the button", **WAITING)
def _(rig, r):
    _sold_out(rig)
    _when(rig, _doors_open, lambda rig: rig.world.put_cup("J", rig.make_jug()), 6000)


@fault("clean jug confirmed, but the filled one still stands there", "jug", "the button is pressed although nobody has changed the jug", **WAITING)
def _(rig, r):
    _sold_out(rig)
    _when(rig, _doors_open, lambda rig: rig.press("clean_jug"), 6000)


@fault("missing cups do not come", "jug", "nobody loads for 25 to 40 minutes", dish=("CUPS_LATE",), **WAITING)
def _(rig, r):
    _sold_out(rig)
    rig.person.cups = False
    rig.later(r.uniform(1500, 2400), lambda rig: setattr(rig.person, "cups", True))


@fault("order cancelled while its sauce waits for cups", "jug", "the person presses \"Cancel\"", dish=("CANCELLED",), **WAITING)
def _(rig, r):
    _sold_out(rig)
    wait = r.uniform(0, 120)

    def act(rig):
        if _sauce_waits(rig):                                    # else the cups have come meanwhile
            rig.press("cancel", order=rig.machine.line.next.r["order"])
    _when(rig, _sauce_waits, lambda rig: rig.later(wait, act))


for _s in (10, 900, 1800):
    @fault(f"power cut {_s} s while the sauce waits for cups", "power", f"the mains fail for {_s} s, the weighed sauce of the next dish stands in the jug",
           stop=POWER, dish=HALT + ("SAUCE_STOOD", "CUPS_LATE"), quiet_ok=False, **WAITING)
    def _(rig, r, s=_s):
        _sold_out(rig)
        wait = r.uniform(0, 100)
        _when(rig, _sauce_waits, lambda rig: rig.later(wait, lambda rig: rig.blackout(float(s))))

    @fault(f"power cut {_s} s while cups are loaded", "power", f"the mains fail for {_s} s, the doors are open and the weighed sauce stands in the jug",
           stop=POWER, dish=HALT + ("SAUCE_STOOD", "CUPS_LATE"), quiet_ok=False, **WAITING)
    def _(rig, r, s=_s):
        _sold_out(rig)
        wait = r.uniform(0, 8)
        _when(rig, _doors_open, lambda rig: rig.later(wait, lambda rig: rig.blackout(float(s))), 6000)


@fault("emergency stop while the sauce waits for cups", "power", "the red button is hit, the weighed sauce of the next dish stands in the jug",
       stop=("EMERGENCY_STOP",), dish=HALT, quiet_ok=False, **WAITING)
def _(rig, r):
    _sold_out(rig)
    wait = r.uniform(0, 100)
    _when(rig, _sauce_waits, lambda rig: rig.later(wait, lambda rig: setattr(rig.world, "estop", True)))


@fault("program killed while the sauce waits for cups", "power", "the control program dies, the weighed sauce of the next dish stands in the jug",
       stop=POWER, dish=HALT, quiet_ok=False, **WAITING)
def _(rig, r):
    _sold_out(rig)
    wait = r.uniform(0, 100)
    _when(rig, _sauce_waits, lambda rig: rig.later(wait, lambda rig: rig.crash(r.uniform(2, 20))))
