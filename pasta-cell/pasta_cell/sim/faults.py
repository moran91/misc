"""Everything that the tests let go wrong, and what a sensible machine may answer.

For every fault the acceptable messages were written down before the first run. `stop` lists the codes with which the
machine may stop, `dish` the reasons for which the dish may be refused, `extra` the untidy things (monitor code X)
that the fault itself causes and no program could prevent. A stop with any other code fails the test.
"""

from dataclasses import dataclass, field

from .ptybus import Noise

ALL = ("FETCH_KIT", "TIP_KIT", "COOK", "TIP_FINISH", "MIX", "POUR", "WASH")
ARM = ("FETCH_KIT", "TIP_KIT", "COOK", "TIP_FINISH", "MIX", "WASH")          # the loader moves in all of them
# How long after the beginning of a stage a fault may strike (roughly the length of that stage).
LENGTH = {"FETCH_KIT": 9.0, "TIP_KIT": 12.0, "COOK": 150.0, "TIP_FINISH": 12.0, "MIX": 17.0, "POUR": 30.0, "WASH": 80.0}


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
    window: dict = field(default_factory=dict)      # stage -> (from, to) seconds, when it can only happen at a certain time
    quiet_ok: bool = True               # may pass without any stop
    lasting: bool = False               # stays until the technician comes


FAULTS: dict[str, Fault] = {}


def fault(name, group, text, **kw):
    def add(act):
        assert name not in FAULTS
        FAULTS[name] = Fault(name, group, text, act, **kw)
        return act
    return add


HALT = ("INTERRUPTED",)                 # a stop in the middle of a dish may cost the dish
POWER = ("POWER_UP", "RESTARTED")

# --- buses and devices --------------------------------------------------------------------------------


@fault("bus noise", "bus", "10 % of all replies lost, 10 % late, 10 % garbled for two minutes",
       stop=("DEVICE_LOST", "DRIVE_SILENT"), dish=HALT)
def _(rig, r):
    for b in rig.buses.values():
        b.noise = Noise(lose=0.07, lose_request=0.03, late=0.1, garble=0.1, until=rig.world.t + 120)


@fault("bus silent for 0.4 s", "bus", "one bus silent for 0.4 s")
def _(rig, r):
    b = rig.buses[r.choice(sorted(rig.buses))]
    b.cut = True
    rig.later(0.4, lambda rig: setattr(b, "cut", False))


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
                      ("spice", "spice pump drive"), ("relay_a", "relay module 21"), ("relay_b", "relay module 22"),
                      ("analog", "analog output module"), ("wrist_scale", "loader scale"), ("bowl_scale", "bowl scale"),
                      ("food_ir", "food thermometer"), ("drum_angle", "angle sensor"), ("counter", "water meter module")):
    @fault(f"{_label} dead", "device", f"{_label} never answers again",
           stop=("DEVICE_LOST", "DRIVE_SILENT") + (("ANGLE_UNKNOWN",) if _name == "drum_angle" else ())
           + (("IR_BROKEN",) if _name == "food_ir" else ()) + (("SCALE_RESTLESS",) if "scale" in _name else ()),
           dish=HALT + ("IR_BROKEN",), quiet_ok=False, lasting=True)
    def _(rig, r, name=_name):
        _dead(rig, name)


@fault("counter thermometer dead", "device", "temperature module never answers again", stages=("COOK",), lasting=True)
def _(rig, r):
    _dead(rig, "temps")


@fault("relay module restarts", "device", "relay module 21 or 22 loses its supply for half a second",
       stop=("DEVICE_LOST", "TILT_STUCK", "DRUM_NOT_TURNING", "NO_WATER", "TROUGH_STUCK", "CHAIN_OPEN", "POSITION_UNKNOWN",
             "DRIVE_SILENT", "EMERGENCY_STOP"), dish=HALT)
def _(rig, r):
    s = _dead(rig, r.choice(("relay_a", "relay_b")))
    rig.later(0.5, lambda rig: setattr(s, "dead", False))


for _axis in ("x", "z", "tilt", "wheel", "cream"):
    @fault(f"drive {_axis} restarts", "device", f"drive {_axis} loses its supply for a second and forgets its position",
           stop=("POSITION_UNKNOWN", "DEVICE_LOST", "AXIS_BLOCKED", "WHEEL_BLOCKED", "HOMING_FAILED"),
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

    @fault(f"{_axis} jammed", "axis", f"the {_label} axis is mechanically broken", stages=("TIP_KIT", "COOK"),
           stop=("AXIS_BLOCKED", "HOMING_FAILED", "AXIS_NOT_THERE"), dish=HALT, quiet_ok=False, lasting=True)
    def _(rig, r, axis=_axis):
        rig.world.drives[axis].blocked = True

for _axis in ("x", "y"):
    @fault(f"belt slip on {_axis}", "axis", f"belt of {_axis} jumps 12 mm, the drive does not see it", stages=ARM,
           stop=("CUPS_NOT_FOUND", "AXIS_BLOCKED", "CUP_STUCK_IN_TOOL", "CUP_LOST", "HOMING_FAILED"),
           dish=HALT + ("NO_FINISH",), extra=("let go",))
    def _(rig, r, axis=_axis):
        rig.world.drives[axis].slip(r.choice((-12.0, 12.0)))


@fault("cup tool jammed", "axis", "cup tool cannot open or close", stages=("FETCH_KIT", "COOK", "TIP_FINISH", "WASH"),
       stop=("AXIS_BLOCKED", "AXIS_NOT_THERE", "HOMING_FAILED"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.grip.blocked = True


@fault("X stops inside the cook-head zone", "axis", "obstacle on X while the loader is above the drum (rule 11)",
       stages=("TIP_KIT", "TIP_FINISH"), stop=("AXIS_BLOCKED", "HOMING_FAILED", "AXIS_NOT_THERE"), dish=HALT,
       window={"TIP_KIT": (2.0, 9.0), "TIP_FINISH": (2.0, 9.0)})
def _(rig, r):
    m = rig.world.x
    m.blocked = m.obstacle = True

# --- cups ---------------------------------------------------------------------------------------------


def _next_cup(rig, kind):
    """The cup that the machine will take next, as it shows it on the loading page."""
    m = rig.machine
    d = m.line.dish or m.line.next
    order = m.orders.get(d.r["order"]) if d else None
    recipe = rig.cfg.recipes["dishes"][order["dish"] if order else rig.dish_a]
    slots = m.inventory.cups(recipe["kit" if kind == "kit" else "finish"])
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
       window={"COOK": (0.0, 3.0)}, stop=("CUPS_NOT_FOUND",), dish=HALT + ("NO_FINISH",), lasting=True)
def _(rig, r):
    rig.world.fault["grip_miss"] = True


@fault("cup slips out of the tool", "cup", "the cup falls while it is carried or tipped",
       stages=("FETCH_KIT", "TIP_KIT", "COOK", "TIP_FINISH", "MIX", "WASH"), stop=("CUP_LOST", "CUP_NOT_FOUND", "UNKNOWN_CUP"),
       dish=HALT + ("NO_FINISH",))
def _(rig, r):
    w = rig.world

    def drop(rig, n=0):
        if w.tool_cup is not None and w.lifted:
            w.drop_cup()
        elif n < 600:
            rig.later(0.2, lambda rig: drop(rig, n + 1))
    drop(rig)


@fault("kit cup missing", "cup", "the picture on the screen shows a cup, but the place is empty", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    rack[slot] = None


@fault("cheese cup missing", "cup", "the picture on the screen shows a cheese cup, but the place is empty", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "finish")
    rack[slot] = None


@fault("all kit cups missing", "cup", "somebody has taken all cups away", stages=("ORDER",), stop=("CUPS_NOT_FOUND",))
def _(rig, r):
    for s in rig.world.rack:
        rig.world.rack[s] = None


@fault("wrong cup", "cup", "a cup of another kind stands in the place", stages=("ORDER",))
def _(rig, r):
    slot, rack = _next_cup(rig, "kit")
    kits = rig.cfg.recipes["kits"]
    here = rack[slot].type
    other = [k for k in kits if abs(kits[k]["net_g"] - kits[here]["net_g"]) > 25]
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


@fault("cup too old", "cup", "the cups have been in the counter for two hours", stages=("IDLE",))
def _(rig, r):
    rig.age_cups(120 * 60 - 120 - r.uniform(20, 400))        # the first orders come while time runs out


@fault("counter too warm", "cup", "the counter breaks down and warms up", stages=("COOK", "IDLE"), lasting=True)
def _(rig, r):
    rig.world.fault["counter_warm"] = 14.0
    rig.world.air = 14.0


@fault("clock wrong", "cup", "the clock of the controller jumps back by five hours", stages=("IDLE", "COOK"))
def _(rig, r):
    rig.clock.wall_shift = -5 * 3600.0

# --- pumps --------------------------------------------------------------------------------------------

DOSING = {"COOK": (0.0, 25.0)}


for _p, _dish in (("cream", "cream_mushroom"), ("tomato", "tomato"), ("spice", "rose"), ("brine", "tomato")):
    @fault(f"{_p} container empty", "pump", f"{_p} runs out while the screen still shows some", stages=("ORDER", "COOK"),
           recipe=_dish, dish=("SAUCE_EMPTY",), window=DOSING)
    def _(rig, r, p=_p):
        rig.world.pumps[p].tank = r.uniform(0, 0.4) * rig.cfg.recipes["dishes"][rig.dish_a]["doses_g"].get(p, 10)

    @fault(f"{_p} tube blocked", "pump", f"the {_p} pump cannot turn", stages=("ORDER", "COOK"), recipe=_dish,
           dish=("PUMP_BLOCKED",), window=DOSING)
    def _(rig, r, p=_p):
        rig.world.pumps[p].blocked = True


@fault("truffle oil empty", "pump", "truffle oil runs out", stages=("ORDER", "COOK"), recipe="cream_mushroom",
       dish=("SAUCE_EMPTY",))
def _(rig, r):
    rig.world.pumps["truffle_oil"].tank = 0.3


@fault("tomato pump gives 20 % less", "pump", "calibration of the tomato pump drifted by -20 %", stages=("ORDER",),
       recipe="tomato", dish=("WEIGHT_OFF",), lasting=True)
def _(rig, r):
    p = rig.world.pumps["tomato"]
    p.g_per_rev = 0.8 * p.nominal


@fault("cream pump gives 20 % more", "pump", "calibration of the cream pump drifted by +20 %", stages=("ORDER",),
       recipe="cream_mushroom", dish=("WEIGHT_OFF",), lasting=True)
def _(rig, r):
    p = rig.world.pumps["cream"]
    p.g_per_rev = 1.2 * p.nominal


@fault("tomato tube beside the drum", "pump", "the end of the tomato tube has slipped out of its holder", stages=("ORDER",),
       recipe="tomato", dish=("WEIGHT_OFF",), extra=("spilled",))
def _(rig, r):
    rig.world.pumps["tomato"].hose_off = True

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


@fault("heater dead", "heat", "cook head does not heat", stages=("ORDER", "COOK"), stop=("HEATER_DEAD", "HEATER_WEAK"),
       dish=("HEATER_DEAD", "HEATER_WEAK"), window=HEATING, quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["heater"] = "dead"


@fault("heater weak", "heat", "cook head gives only 40 % of its power", stages=("ORDER", "COOK"),
       stop=("HEATER_WEAK", "HEATER_DEAD"), dish=("HEATER_WEAK", "HEATER_DEAD"), window={"COOK": (5.0, 60.0)}, lasting=True)
def _(rig, r):
    rig.world.fault.update(heater="weak", heater_share=0.4)


@fault("heater stuck on", "heat", "cook head heats with 3 kW whenever it has power", stages=("COOK", "TIP_FINISH", "MIX", "POUR", "WASH"),
       stop=("HEATER_STUCK", "IR_BROKEN"), dish=("IR_BROKEN", "TOO_HOT", "INTERRUPTED"), window=HEATING, lasting=True)
def _(rig, r):
    rig.world.fault["heater"] = "stuck"


@fault("heat relay welded", "heat", "contact of the heat relay stays closed", stages=("COOK",),
       stop=("HEATER_STUCK",), dish=("INTERRUPTED",), window=HEATING, lasting=True)
def _(rig, r):
    rig.world.welded.add("heat")


@fault("contactor K5 sticks", "safety", "the 24 V branch keeps its power in an emergency stop",
       stages=("FETCH_KIT", "TIP_KIT", "COOK", "POUR", "WASH"), stop=("EMERGENCY_STOP", "CONTACTOR_STUCK"), dish=HALT,
       quiet_ok=False, lasting=True)
def _(rig, r):
    rig.world.fault["k5_sticks"] = True
    rig.later(r.uniform(0, 4), lambda rig: setattr(rig.world, "estop", True))


@fault("thermostat trips", "heat", "the overheating protection of the cook head opens", stages=("COOK", "WASH"),
       stop=("THERMOSTAT",), dish=HALT, extra=("thermostat",), quiet_ok=False)
def _(rig, r):
    rig.world.thermostat_ok = False

# --- drum ---------------------------------------------------------------------------------------------


@fault("drum motor dead", "drum", "the drum stops turning", stop=("DRUM_NOT_TURNING",),
       stages=("TIP_KIT", "COOK", "TIP_FINISH", "MIX", "POUR", "WASH"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["drum_dead"] = True


@fault("drum tilt stuck", "drum", "the drum cannot tilt any more, wherever it stands", stop=("TILT_STUCK",),
       stages=("TIP_KIT", "COOK", "TIP_FINISH", "MIX", "POUR", "WASH"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["tilt_stuck"] = True


@fault("tilt relay welded", "drum", "contact of a tilt relay stays closed", stages=("COOK", "WASH"),
       stop=("TILT_STUCK", "DRUM_DRIFTS", "DRUM_OFF_LOAD", "TILT_WRONG_WAY", "LOADER_OVER_DRUM"), dish=HALT, lasting=True,
       extra=("runs on",))
def _(rig, r):
    rig.world.welded.add(r.choice(("drum_up", "drum_down")))


@fault("drum sags slowly", "drum", "the drum sinks by 0.5 deg/s all the time", stop=("DRUM_DRIFTS", "DRUM_OFF_LOAD",
       "LOADER_OVER_DRUM"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["drum_drift"] = -0.5


@fault("drum falls while the loader is inside", "drum", "the drum leaves LOAD with 3 deg/s while the loader is above it (rule 11)",
       stages=("TIP_KIT", "TIP_FINISH"), window={"TIP_KIT": (3.0, 9.0), "TIP_FINISH": (3.0, 9.0)},
       stop=("DRUM_OFF_LOAD", "LOADER_OVER_DRUM", "DRUM_DRIFTS"), dish=HALT, lasting=True,
       extra=("spilled",))
def _(rig, r):
    rig.world.fault["drum_drift"] = -3.0


@fault("angle sensor frozen", "drum", "inclinometer keeps sending the same angle", lasting=True,
       stop=("TILT_STUCK", "ANGLE_UNKNOWN", "DRUM_DRIFTS", "LOADER_OVER_DRUM"), dish=HALT)
def _(rig, r):
    rig.world.frozen["incl"] = round(rig.world.read_sensor("incl"), 2)


@fault("angle sensor slips", "drum", "inclinometer has come loose and reads 6 deg wrong", stages=("FETCH_KIT", "COOK", "WASH"),
       stop=("DRUM_DRIFTS", "DRUM_OFF_LOAD", "TILT_STUCK", "ANGLE_UNKNOWN", "LOADER_OVER_DRUM"), dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["incl_shift"] = r.choice((-6.0, 6.0))

# --- trough, wheel, bowls -----------------------------------------------------------------------------


@fault("trough stuck", "trough", "the trough stops half way", stages=("MIX", "POUR", "WASH"), stop=("TROUGH_STUCK",),
       dish=HALT, lasting=True)
def _(rig, r):
    rig.world.fault["trough_stuck"] = r.uniform(40, 240)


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
           stop=("WRIST_ZERO", "CUP_STUCK_IN_TOOL", "UNKNOWN_CUP", "SCALE_RESTLESS"), dish=("FOOD_STUCK_IN_CUP", "WEIGHT_OFF"))
    def _(rig, r, s=_s):
        rig.world.fault[s + "_drift"] = r.choice((-1.0, 1.0))

    @fault(f"{_label} frozen", "scale", f"{_label} keeps sending the same weight", lasting=True,
           stop=("SCALE_BROKEN", "CUP_STUCK_IN_TOOL"), dish=HALT + ("WEIGHT_OFF", "FOOD_STUCK_IN_CUP"))
    def _(rig, r, s=_s):
        rig.world.frozen[s] = round(rig.world.read_sensor(s), 1)

    @fault(f"{_label} reports an error", "scale", f"{_label} sets its error bit", stages=("FETCH_KIT", "COOK", "POUR", "WASH"),
           stop=("SCALE_BROKEN",), dish=HALT, lasting=True)
    def _(rig, r, s=_s):
        rig.world.fault[s + "_error"] = True

# --- people and power ---------------------------------------------------------------------------------


@fault("door forced open", "safety", "somebody opens the locked loading door by force", stop=("DOOR_OPEN",), dish=HALT,
       quiet_ok=False)
def _(rig, r):
    rig.world.open_door(force=True)


@fault("emergency stop", "safety", "somebody presses the red button", stop=("EMERGENCY_STOP",), dish=HALT, quiet_ok=False)
def _(rig, r):
    rig.world.estop = True


def _hand(rig, seconds):
    w = rig.world
    if not w.hand:
        w.put_hand_in()
        rig.later(seconds, lambda rig: w.take_hand_out())


@fault("hand in the window", "safety", "a hand reaches into the window for some seconds")
def _(rig, r):
    _hand(rig, r.uniform(0.3, 8.0))


@fault("hand again and again", "safety", "a hand reaches in ten times within a minute")
def _(rig, r):
    for i in range(10):
        rig.later(i * r.uniform(4, 7), lambda rig: _hand(rig, r.uniform(0.2, 3.0)))


@fault("something left in the window", "safety", "the window stays blocked for 20 minutes",
       dish=("NOBODY_TAKES",), stages=("COOK", "MIX", "POUR", "WASH"))
def _(rig, r):
    rig.person.away_until = rig.world.t + 1210
    _hand(rig, 1200.0)


@fault("hand sensor broken", "safety", "the light grid reports a hand all the time", stages=("COOK", "WASH"),
       dish=("NOBODY_TAKES",), lasting=True)
def _(rig, r):
    rig.world.fault["hand_sensor"] = True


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


@fault("memory unreadable", "power", "power cut, and the journal is damaged in the middle",
       stop=POWER + ("UNKNOWN_CUP", "LOADER_OVER_DRUM"), dish=HALT,
       quiet_ok=False)
def _(rig, r):
    rig.blackout(20.0, damage=True)


@fault("disk full", "power", "the controller cannot write to its disk any more", stop=("STORAGE",) + POWER, dish=HALT,
       quiet_ok=False, stages=("FETCH_KIT", "COOK", "POUR", "WASH"))
def _(rig, r):
    rig.disk_full()
