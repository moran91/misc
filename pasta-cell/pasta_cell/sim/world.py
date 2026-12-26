"""The simulated machine: what is really there and what really happens to it.

Nothing in here knows what the control software believes. The emulators (emulators.py) let the software
see this world through Modbus registers only; the monitor (monitor.py) judges it from the true state.
Physical numbers that are not in docs/spec.md are assumptions; docs/software-test-log.md lists them.
"""

import math
import random
from dataclasses import dataclass, field

from .parts import Bowl, Cup, Motor, Pump, Stuff, warm_up

AMBIENT = 24.0


@dataclass
class Wiring:
    """How the simulated machine is wired. Default: with the small additions README recommends."""

    permits: bool = True          # two spare relays in the contactor coils: heat permit (K1/K2), motion permit (K3/K4/K5)
    turn_sensor: bool = True      # switch that sees the drum turning, on a spare input
    relay_timers: bool = True     # relay module can open a relay by itself after a set time
    brake_by_drive: bool = True   # Z brake also closes when the Z drive reports an alarm
    shared_supply: bool = True    # a drive without motor power goes completely dark and forgets its position
    counter: bool = True          # water meter on the counter module; otherwise on a digital input
    pulses_per_l: float = 660.0

    @classmethod
    def as_specified(cls):
        """Exactly docs/spec.md, nothing added."""
        return cls(permits=False, turn_sensor=False, relay_timers=False, brake_by_drive=False)


@dataclass
class Truth:
    """Physical numbers of this one machine. `random` draws a machine from the tolerance range."""

    tilt_speed: float = 8.5           # deg/s
    tilt_lag: float = 0.12            # s until the motor is up to speed or stands
    trough_speed: float = 23.3        # mm/s, 9 s for the whole way
    lid_s: float = 5.5                # one way of a half lid
    water_l_min: float = 6.0
    water_temp: float = 57.0
    heater_eta: float = 0.90
    wall_j_per_k: float = 2300.0
    h_a: float = 36.0                 # W/K between wall and 600 g of tumbling food
    steam_bias: float = 1.5           # deg C the infrared sensor reads low in steam at 85 C, on average
    wall_view: float = 0.04           # share of the hot wall in the infrared picture
    ir_offset: float = 0.0
    incl_offset: float = 0.0
    wrist_noise: float = 0.25
    bowl_noise: float = 0.2
    jug_noise: float = 0.12
    pump_cal: dict = field(default_factory=dict)      # true grams per revolution against machine.yaml
    hose: dict = field(default_factory=dict)          # true volume of the sauce hoses against machine.yaml
    coast_s: float = 1.5              # the loader runs on this long from full speed when its supply is cut without braking
    bath_kg: float = 10.0
    bath_w: float = 3000.0
    bath_c: float = 96.0              # its own thermostat
    clump_odds: float = 0.12          # cups with a clump that needs shaking
    air_c: float = 0.5                # air in the counter with closed lids ...
    air_open_c: float = 2.0           # ... and where it would go with an open lid (assumed)
    jug_film_g: float = 30.0          # what a tomato sauce leaves in the jug: depends on the sauce of the day (assumed)

    @classmethod
    def random(cls, rng: random.Random, liquids):
        u = rng.uniform
        return cls(tilt_speed=u(7.5, 9.5), tilt_lag=u(0.08, 0.2), trough_speed=u(20, 26), water_l_min=u(5.2, 6.8),
                   water_temp=u(54, 60), heater_eta=u(0.84, 0.94), wall_j_per_k=u(1900, 2700), h_a=u(30, 42),
                   steam_bias=u(0.5, 2.5), wall_view=u(0.02, 0.06), ir_offset=u(-0.7, 0.7), incl_offset=u(-0.3, 0.3),
                   wrist_noise=u(0.15, 0.4), bowl_noise=u(0.1, 0.3),
                   jug_noise=u(0.08, 0.2), pump_cal={k: u(0.9, 1.1) for k in liquids},
                   hose={k: u(0.94, 1.06) for k in liquids}, coast_s=u(1.0, 1.9), lid_s=u(4.5, 6.5), bath_kg=u(9, 11), bath_w=u(2700, 3200),
                   bath_c=u(95, 97), clump_odds=u(0.05, 0.2), air_c=u(0.2, 0.6), air_open_c=u(1.0, 5.0),
                   jug_film_g=u(20, 42))


class Batch:
    """Everything that went into the drum between two washes, as it really was."""

    _next = 1

    def __init__(self, t):
        self.id = Batch._next
        Batch._next += 1
        self.t = t
        self.added = {}
        self.sauce_s = 0.0              # how long its sauce had stood in the jug
        self.hand_g = 0.0               # grams that a person had put into the filled jug or taken out of it
        self.cups = []
        self.evaporated = 0.0
        self.t_max = -99.0
        self.out_g = 0.0
        self.out_heat = 0.0
        self.to_trough = 0.0
        self.to_deck = 0.0
        self.water = 0.0                # wash water that got into the food
        self.seconds_at = {}            # sauce before the pasta: whole degrees -> seconds

    @property
    def pour_temp(self) -> float | None:
        return self.out_heat / self.out_g if self.out_g > 1 else None


class Drum:
    def __init__(self):
        self.angle = 60.0
        self.rate = 0.0
        self.rpm = 0.0
        self.turned = 0.0               # revolutions
        self.food = Stuff()
        self.water = 0.0
        self.wall = 30.0
        self.clump = 0.0
        self.batch = None
        self.soaked = 0.0               # seconds of spinning with enough water since the last emptying
        self.rinses = 0


class World:
    TROUGH_PARK = 203.0
    WASHED_G = 0.3                      # food left in the drum below which it counts as washed
    BATH_FULL_KG = 12.0                 # here it runs over into the drain ...
    BATH_RIM_KG = 14.0                  # ... and here onto the floor
    BATH_LEVEL_KG = 8.4                 # below this the level switch opens
    NOZZLES = 14.0                      # mm between a jug in its place (lifted by nothing) and the sauce nozzles
    HOLD_CONTACT = 1.0                  # mm per side at which the paddles meet a cup

    def __init__(self, cfg: dict, seed: int = 0, wiring: Wiring | None = None, truth: Truth | None = None,
                 drum_deg: float | None = None):
        self.cfg = cfg
        self.t = 0.0
        self.rng = random.Random(seed)
        self.wiring = wiring or Wiring()
        liquids = list(cfg["pumps"])
        self.truth = truth or Truth.random(self.rng, liquids)
        ax = cfg["axes"]
        self.offset = {k: ax[k]["world_offset"] for k in ("x", "y", "z", "tilt")}

        def motor(name, start, home):
            c = ax[name]
            m = Motor(name, c["unit_per_rev"], start, home, c["min"] - 4, c["max"] + 4)
            m.quick_dec = 1.6 * c["a"] / c["unit_per_rev"]
            if name in ("x", "y"):                                        # belts and rails, no brake
                m.friction = c["v"] / c["unit_per_rev"] / self.truth.coast_s
            return m

        r = self.rng
        self.x = motor("x", r.uniform(50, 800), ax["x"]["min"])
        self.y = motor("y", r.uniform(20, 400), ax["y"]["min"])
        self.z = motor("z", r.uniform(300, 700), ax["z"]["max"])
        self.tilt = motor("tilt", 0.0, ax["tilt"]["min"])
        self.grip = Motor("grip", 2.0, 12.0, 12.0, 0.0, 12.3)
        self.grip.contact = self._grip_contact
        self.wheel = Motor("wheel", ax["wheel"]["unit_per_rev"], r.uniform(0, 360), friction=4.0)
        self.wheel.quick_dec = 1.6 * ax["wheel"]["a"] / ax["wheel"]["unit_per_rev"]
        self.pumps = {k: Pump(k, cfg["pumps"][k], self.truth.pump_cal.get(k, 1.0), self.truth.hose.get(k, 1.0)) for k in liquids}
        self.arm = [self.x, self.y, self.z, self.tilt, self.grip]
        self.drives = {m.name: m for m in self.arm + [self.wheel]}
        self.drives.update({k: p.motor for k, p in self.pumps.items()})

        # relays and analog outputs, set by the emulators
        self.out = dict.fromkeys(("drum_up", "drum_down", "drum_run", "drum_reverse", "heat", "water", "to_park",
                                  "to_wash", "ready_light", "beeper", "alarm_light", "door_unlock", "brake_release",
                                  "permit_heat", "permit_motion", "lid_left_open", "lid_left_close", "lid_right_open",
                                  "lid_right_close", "bath_heat", "bath_water", "flap_unlock"), False)
        self.welded = set()             # fault: contacts that stay closed
        self.heat_mv = 0.0
        self.speed_mv = 0.0

        # electricity and doors
        self.mains = True
        self.estop = False
        self.door_open = False
        self.flap_open = False          # the clear flap in front of the bowl window
        self.bolt = True                # its lock: a spring pushes it in, the relay pulls it out
        self.bolt_t = -1e9              # since when it is on its way to the other position
        self.flap_t = -1e9              # since when the flap has not been closed and locked
        self.pump_door_open = False     # right door of the chilled counter, in front of the pumps and the containers
        self.dead48_t = 0.0             # since when the 48 V are off; a hardware timer lets the door locks open 2 s later
        self.chain = True
        self.chain_changed = -1e9
        self.head_on = False            # contactors K1 and K2: 230 V of the whole cook head (heat, tilt, turning)
        self.head_seen = -1e9           # when K1 and K2 were last ordered closed
        self.head_t = -1e9              # since when
        self.k48 = False                # contactors K3 and K4: lift, X, Y, wheel, pumps, lift brake
        self.k24 = False                # contactor K5: tilt and grip motor, trough, water valve
        self.thermostat_ok = True       # both overheat cut-outs of the drum closed
        # The infrared sensor at the pot wall with its limit relay. Glass: share of the radiation that comes through its lens.
        own = random.Random(self.truth.heater_eta)
        self.pot_glass, self.pot_offset = 1.0, own.uniform(-1.5, 1.5)
        self.pot_view = own.uniform(0.1, 0.3)             # how much of the hotter wall shows through the film of water on it (assumed)
        self.air_latches = own.random() < 0.5             # on this machine the limit relay needs its reset after every loss of the lens air
        self.air_button = False                           # the spring-return button beside the limit relay is pressed
        self.lens_air = 1.0                               # pressure of the lens air, share of normal
        self.technician_here = self.electrician_here = False

        # food, cups and bowls
        self.spots: dict[str, tuple] = {}                 # every place for a cup: x, y, height of the tool there
        r_ = cfg["rack"]
        for row, y in r_["rows_y"].items():
            for i, x in enumerate(r_["columns_x"]):
                self.spots["ABCDEFGH"[i] + "-" + row] = (x, y, r_["pick_z"])
        self.slots = list(self.spots)
        for name, p in cfg["bath"]["places"].items():
            self.spots[name] = (p["x"], p["y"], cfg["bath"]["pick_z"])
        self.spots["J"] = (cfg["jug"]["x"], cfg["jug"]["y"], cfg["jug"]["pick_z"])
        self.used = u = cfg["used_baskets"]
        self.spots["E"] = (u["x"], u["y"], u["first_z"])                  # its height grows with the stack
        self.used_stack: list[Cup] = []
        self.stack_lie = False          # the count of the machine is wrong because of what a person did
        self.rack: dict[str, Cup | None] = dict.fromkeys(self.spots)      # all places, also bath and jug
        self.lid = {"left": 0.0, "right": 0.0}            # 0 closed, 1 open
        z0 = self.z.mech + self.offset["z"]
        if z0 < 1500:                                     # stopped in the middle of a pick: that lid is still open
            half = self.half_of(self.x.mech + self.offset["x"])
            if half:
                self.lid[half] = 1.0
        self.lid_v = {"left": 0.0, "right": 0.0}
        self.lid_open_t: dict = {"left": None, "right": None}             # since when it is not closed
        self.lid_opens = {"left": 0, "right": 0}          # how often it has opened
        self.lid_s = {"left": 0.0, "right": 0.0}          # how long it has been open altogether
        self.air_sum = 0.0                                # counter air, degrees times seconds
        self.warmed = {"t": 0.0, "air": 0.0, "left": 0.0, "right": 0.0}       # the same sums when the food in the cups was last looked at
        self.bath_c = 96.0
        self.bath_kg = self.truth.bath_kg
        self.bath_on = False                              # its thermostat calls for heat
        self.bath_heating = 0.0                           # W
        self.tool_cup: Cup | None = None
        self.lifted = False
        self.mess = []                  # things a person has to clean up
        self.spilled = 0.0
        self.drum = Drum()
        self.drum.angle = drum_deg if drum_deg is not None else cfg["drum"]["load_deg"]
        self.trough = 0.0
        self.trough_v = 0.0
        self.trough_water = 0.0
        self.trough_food = 0.0
        self.flood = 0.0
        self.flow = 0.0
        self.litres = 0.0
        self.water_in_total = 0.0
        self.pockets: list[Bowl | None] = [None] * cfg["wheel"]["stations"]
        self.wheel_slack = 0.0          # deg the disc sits beside where the motor believes it is
        self.air = self.truth.air_c
        self.product = self.air + 0.5
        self.heat_w = 0.0

        # sensors
        self.ir = 25.0
        self.steam = 0.5
        self.incl = self.drum.angle
        self.wrist = 0.0
        self.bowl_w = 0.0
        self.jug_w = 0.0
        self.jug_moved = -9.0
        self.jug_zero = r.uniform(-8, 8)
        self.wrist_zero = r.uniform(-20, 20)
        self.bowl_zero = r.uniform(-1.5, 1.5)
        self.arm_moved = self.wheel_moved = self.bowl_moved = -9.0
        self.frozen: dict[str, float] = {}
        self.last_read: dict[str, float] = {}       # when the controller last asked for a sensor

        self.fault: dict[str, object] = {}
        self.fall_v = 0.0
        self.z_fell = 0.0
        self.reversals = 0
        self._tilt_v = 0.0
        self._slow = 0.0
        self.observers = []
        self.batches: list[Batch] = []

    # --- where things are -----------------------------------------------------------------------------

    @property
    def tcp(self):
        o = self.offset
        return self.x.mech + o["x"], self.y.mech + o["y"], self.z.mech + o["z"]

    def slot_at(self, x, y, dx=4.0, dy=8.0):
        """The place for a cup below the tool, if any: rack slot, bath place or J."""
        for name, (cx, cy, _) in self.spots.items():
            if abs(x - cx) <= dx and abs(y - cy) <= dy:
                return name
        return None

    def half_of(self, x) -> str | None:
        """The half lid above which x is."""
        lids = self.cfg["lids"]
        for name in self.lid:
            cols = [self.cfg["rack"]["columns_x"]["ABCDEFGH".index(c)] for c in lids[name]["columns"]]
            if min(cols) - 65 <= x <= max(cols) + 65:
                return name
        return None

    @property
    def jug(self) -> Cup | None:
        """The jug standing on its scale."""
        return self.rack["J"]

    @property
    def over_drum(self) -> bool:
        x, y, z = self.tcp
        p = self.cfg["pour"]
        return abs(x - p["x"]) < 25 and abs(y - p["y"]) < 25 and abs(z - p["z"]) < 35 \
            and abs(self.drum.angle - self.cfg["drum"]["load_deg"]) < 7

    def pocket_at(self, station: int) -> tuple[int, float]:
        """(pocket number, deviation in deg) of the pocket nearest to a station; 0 = pour point, 1 = window."""
        n = len(self.pockets)
        step = 360.0 / n
        a = self.wheel.mech + self.wheel_slack
        k = station - a / step
        i = round(k)
        return i % n, (i - k) * step

    @property
    def window_bowl(self) -> Bowl | None:
        i, err = self.pocket_at(1)
        return self.pockets[i] if abs(err) < 15 else None

    @property
    def pour_bowl(self) -> Bowl | None:
        i, err = self.pocket_at(0)
        return self.pockets[i] if abs(err) < 8 else None

    def relay(self, name) -> bool:
        return self.mains and (self.out[name] or name in self.welded)

    # --- time -----------------------------------------------------------------------------------------

    def advance_to(self, t: float) -> None:
        while t - self.t > 0.008:
            left = t - self.t
            h = 0.02 if self._lively() else 0.05
            self.step(left if left < h * 1.3 else h)

    def _lively(self) -> bool:
        if self.x.move or self.y.move or self.z.move or self.tilt.move or self.wheel.move or self.grip.move:
            return True
        if self.lid_v["left"] or self.lid_v["right"]:
            return True
        return self.drum.rate != 0.0 or self.trough_v != 0.0 or (self.drum.angle < 3 and self.drum.food.g) \
            or bool(self.x.homing or self.y.homing or self.z.homing or self.fall_v)

    def step(self, dt: float) -> None:
        self.t = t = self.t + dt
        self._power(t)
        self._gravity(dt)
        tilt_before = self.tilt.mech
        moved = False
        for m in self.arm:
            if m.move or m.homing:
                m.step(t, dt)
                moved = True
            else:
                m.v = 0.0
        if moved:
            self.arm_moved = t
            self._cup_and_tool()
        if self.tool_cup is not None:
            self._tip(dt, tilt_before)
        self._drum(t, dt)
        for p in self.pumps.values():
            if p.motor.move or p.drop:
                out = p.step(t, dt)
                if any(out.values()):
                    self._sauce(p, out)
            else:
                p.motor.v = 0.0
        self._trough(dt)
        self._lids(t, dt)
        self._bath(t, dt)
        self._water(dt)
        if self.wheel.move:
            self.wheel.step(t, dt)
            self.wheel_moved = t
        else:
            self.wheel.v = 0.0
        self._air(dt)
        self._heat(dt)
        self._sensors(t, dt)
        self._slow += dt
        if self._slow >= 1.0:
            self._counter(self._slow)
            self._slow = 0.0
        for o in self.observers:
            o.on_step(self, dt)

    def tell(self, kind: str, **data) -> None:
        for o in self.observers:
            o.on_event(self, kind, data)

    # --- electricity ----------------------------------------------------------------------------------

    def _power(self, t) -> None:
        chain = self.mains and not self.estop and not self.door_open
        if not chain and self.mains and self.chain and ("k5_sticks" in self.fault or "k7_sticks" in self.fault):
            self.fault["no_reset"] = True                                 # its feedback contact keeps the safety relay from closing again
        chain = chain and "no_reset" not in self.fault
        if chain != self.chain:
            self.chain, self.chain_changed = chain, t
        w = self.wiring
        # A stop has two steps: at once the heat, the 24 V and the quick-stop inputs of the 48 V drives, 0.5 s later their supply.
        for m in (self.x, self.y, self.z, self.wheel):
            m.halt(t, not chain)
        head = chain and self.heat_loop and (self.relay("permit_heat") or not w.permits)
        if head:
            self.head_seen = t
        elif self.head_on and self.mains and t - self.head_seen < self.fault.get("k1k2_slow", 0.0):
            head = True                                                   # its contactors stick for a while
        if head and not self.head_on:
            self.head_t = t
        self.head_on = head
        permit = self.relay("permit_motion") or not w.permits
        k48 = self.mains and permit and (chain or self.k48 and t - self.chain_changed < 0.5)
        if k48:
            self.dead48_t = t
        k24 = chain and permit or self.mains and "k5_sticks" in self.fault and "k7_sticks" in self.fault      # K5 and K7 in series
        self._flap(t)
        wheel_on = k48 and self.flap_safe
        pumps_on = k24 and "pump_fuse" not in self.fault and self.pump_door_switch
        if k48 != self.k48 or k24 != self.k24 or pumps_on != self._pumps_on or wheel_on != self.wheel.motor_power or self.mains != self._mains_seen:
            self.k48, self.k24, self._mains_seen, self._pumps_on = k48, k24, self.mains, pumps_on

            def logic(on):
                return self.mains and (on or not w.shared_supply)
            for m in self.arm:
                on = k24 if m in (self.tilt, self.grip) else k48
                m.set_power(t, on, logic(on))
            for p in self.pumps.values():
                p.motor.set_power(t, pumps_on, logic(pumps_on))
            self.wheel.set_power(t, wheel_on, logic(wheel_on))

    _mains_seen, _pumps_on = True, False

    @property
    def heat_loop(self) -> bool:
        """Both overheat cut-outs and the pressure switch of the air that keeps the lenses clean: one line, one input."""
        return self.thermostat_ok and (self.lens_air > 0.5 or "air_switch" in self.fault)

    def _air(self, dt) -> None:
        """The small air pump. Its pressure is gone about a second after it has stopped, and back as fast."""
        runs = "lens_air" not in self.fault and (not self.air_button or "air_button" in self.fault)
        before = self.lens_air
        self.lens_air = max(0.0, min(1.0, self.lens_air + (dt if runs else -dt) / 1.2))
        if before > 0.5 >= self.lens_air and self.air_latches and "air_switch" not in self.fault:
            self.thermostat_ok = False

    @staticmethod
    def _through(celsius: float, share: float) -> float:
        """What an infrared sensor (8 to 14 um) shows when only this share of the radiation reaches it; the rest comes from the
        lens itself, at room temperature. T ** 2.2 fits a lens with 50 % that shows 230 C at 365 C."""
        return (share * (celsius + 273.0) ** 2.2 + (1.0 - share) * (AMBIENT + 273.0) ** 2.2) ** (1 / 2.2) - 273.0

    @property
    def pot_display(self) -> float:
        """The display of the limit relay. A film of water hides the wall, food does not lie everywhere."""
        d = self.drum
        seen = d.food.temp + self.pot_view * (d.wall - d.food.temp) if d.water > 100 and d.food.mass < 25 else d.wall
        if d.angle < 24.0:
            seen = 0.7 * AMBIENT + 0.3 * d.wall
        return self._through(seen, self.pot_glass) + self.pot_offset

    def reset_relay(self) -> None:
        """The reset button at the limit relay: holds only when the reason is gone."""
        if (self.lens_air > 0.5 or "air_switch" in self.fault) and self.pot_display < 220.0:
            self.thermostat_ok = True

    @property
    def pump_door_switch(self) -> bool:
        return not self.pump_door_open and "pump_door_switch" not in self.fault

    @property
    def door_magnet(self) -> bool:
        """The locks of the doors get current: the program wants it, and the hardware timer has run out."""
        timer = self.t - self.dead48_t > 2.0 or "door_timer" in self.fault
        return self.relay("door_unlock") and timer

    @property
    def drives_move(self) -> list[str]:
        """Drives that turn, whether they are driven or only coast."""
        return [n for n, m in self.drives.items() if abs(m.v) * abs(m.unit) > 2.0 or abs(m.v) > 0.05]

    @property
    def flap_safe(self) -> bool:
        """What the safety relay of the window sees: closed and locked. Otherwise wheel and trough have no power."""
        return not self.flap_open and self.bolt and self.fault.get("flap_switch") != "open"

    @property
    def flap_says_locked(self) -> bool:
        return self.flap_safe or self.fault.get("flap_switch") == "locked"

    def _flap(self, t) -> None:
        pull = self.relay("flap_unlock") and "flap_magnet" not in self.fault
        if self.bolt != pull or not pull and self.flap_open:             # already there, or held back by the open flap
            self.bolt_t = t
        elif t - self.bolt_t > 0.15:
            self.bolt, self.bolt_t = not pull, t
        if self.flap_safe:
            self.flap_t = t

    def power_again(self, motor) -> None:
        """A drive that had lost its supply gets it back, if its contactor is closed."""
        on = {self.tilt: self.k24, self.grip: self.k24, self.wheel: self.k48 and self.flap_safe}.get(motor, self.k48)
        if any(motor is p.motor for p in self.pumps.values()):
            on = self._pumps_on
        motor.set_power(self.t, on, self.mains and (on or not self.wiring.shared_supply))

    @property
    def head_ready(self) -> bool:
        """The cook head's own electronics need a moment after its supply has come back."""
        return self.head_on and self.t - self.head_t > 1.5

    @property
    def tilt_driven(self) -> bool:
        return self.head_ready and self.relay("drum_up") != self.relay("drum_down")

    def _gravity(self, dt) -> None:
        z = self.z
        opened = self.k48 and self.relay("brake_release") and (z.holding or not self.wiring.brake_by_drive)
        z.brake_closed = not opened
        if opened and not z.holding:
            self.fall_v += 2000.0 * dt                  # ball screw: heavy friction, but it does run down
            d = min(self.fall_v * dt, max(0.0, z.mech - z.lo))
            z.push(-d)
            self.z_fell += d
            self.arm_moved = self.t
            self._cup_and_tool()
        else:
            self.fall_v = 0.0

    # --- cup tool -------------------------------------------------------------------------------------

    def _cup_below(self):
        """The cup standing between the open paddles, if the tool is in the right place."""
        x, y, z = self.tcp
        slot = self.slot_at(x, y)
        if slot is None or abs(z - self.spots[slot][2]) > 5:
            return None, None
        return slot, self.rack.get(slot)

    def _grip_contact(self):
        if self.tool_cup is not None:
            return self.HOLD_CONTACT
        slot, cup = self._cup_below()
        if cup is None or self.fault.get("grip_miss") == "beside":
            return None
        return self.HOLD_CONTACT

    def _cup_and_tool(self) -> None:
        x, y, z = self.tcp
        g = self.grip
        if self.tool_cup is None:
            if g.touching and g.mech <= self.HOLD_CONTACT + 0.05:
                slot, cup = self._cup_below()
                if cup is not None:
                    if self.fault.get("grip_miss"):
                        return                                  # closed, but the hook is not under the flange
                    self.tool_cup, self.lifted = cup, False
        elif g.mech > self.HOLD_CONTACT + 2.0:
            self._let_go(x, y, z)
        slot = self.slot_at(x, y)
        pick = self.spots[slot][2] if slot else None
        if self.tool_cup is not None:
            if not self.lifted:
                home = next((s for s, c in self.rack.items() if c is self.tool_cup), None)
                bath = home in self.cfg["bath"]["places"]
                if bath:
                    self._swim(self.tool_cup, z - self.spots[home][2])
                if home is None or z > self.spots[home][2] + (60 if bath else 3):    # up to there it still hangs in the water
                    if home:
                        self.rack[home] = None
                    if home in self.slots:
                        self.tool_cup.lid_s = self.lid_s[self.half_of(x)] - self.tool_cup.lid0
                        self.tool_cup.air_mean = self._mean_air(self.tool_cup)
                        self.tool_cup.out_t = self.t
                    elif bath:
                        self._out_of_bath(self.tool_cup)
                    self.lifted = True
            elif slot and z <= pick + 2 and self.rack[slot] is None:
                self.rack[slot] = self.tool_cup
                self.lifted = False
                if slot in ("B1", "B2") and self.tool_cup.bath_s < 1.0:
                    self.tell("basket_into_bath", place=slot)
                if self.tool_cup.kind == "jug" and self.tool_cup.food.mass < 75:
                    self.tool_cup.dose_s, self.tool_cup.hand_g = None, 0.0          # empty again
        self._z_obstacle(x, y, z, slot, pick)

    @staticmethod
    def _swim(cup, height) -> None:
        if height > 30 and not cup.up:
            cup.up = True
            cup.lifts.append(height)
        elif height < 5:
            cup.up = False

    def _out_of_bath(self, cup) -> None:
        """Pasta that was not moved up and down in the water has a cold, sticky upper side (assumed: up to 15 C colder)."""
        cup.lifts.pop()                                                   # the last one was the way out
        if want := self.loads.get(cup.type, {}).get("strokes"):
            missing = max(0.0, 1.0 - len(cup.lifts) / want)
            cup.food.temp -= 15.0 * missing
            cup.stuck = max(cup.stuck, 0.3 * missing * cup.food.mass)

    def _stack(self, cup) -> None:
        """A used basket stands on the others now."""
        self.used_stack.append(cup)
        self.rack["E"] = None
        self.tell("basket_on_stack", cup=cup, steps=self.used_steps)
        self._stack_height()

    @property
    def used_steps(self) -> int:
        return sum(self.used["full_counts"] if c.food.mass > 60 else 1 for c in self.used_stack)

    def _stack_height(self) -> None:
        u = self.used
        self.spots["E"] = (u["x"], u["y"], u["first_z"] + self.used_steps * u["step_mm"])

    def take_used_baskets(self) -> int:
        """A person takes the whole stack out."""
        n = len(self.used_stack)
        self.used_stack.clear()
        self._stack_height()
        return n

    def _z_obstacle(self, x, y, z, slot, pick) -> None:
        """What the tool or the cup lands on when it goes down in the wrong place, and the nozzles above the jug."""
        floor, full = -math.inf, self.tool_cup is not None and self.lifted
        rack = x < 900
        half = self.half_of(x) if rack else None
        if half and self.lid[half] < 0.97:
            floor = 1040.0 if full else 940.0                          # the lid
        elif z < (1000 if rack else 1112) and x < 1330:
            if slot is None:
                floor = 885.0 if rack else 1040.0 if abs(x - self.cfg["jug"]["x"]) < 60 and y < 300 else 1100.0
            elif full:
                if slot == "E":
                    floor = pick - 2.0                                 # it stands on the stack
                elif self.rack[slot] is not None:
                    floor = pick + 90
            elif self.tool_cup is None and self.rack[slot] is not None and self.grip.mech < 8:
                if not (self.grip.touching or z <= pick + 5):
                    floor = pick + 12
        axis = self.cfg["axes"]["z"]
        lo = axis["min"] - 4
        self.z.lo = max(lo, min(floor - self.offset["z"], self.z.mech)) if floor > -math.inf else lo
        self.z.hi = axis["max"] + 4
        if self.tool_cup is not None and self.tool_cup.kind == "jug" and slot == "J":
            self.z.hi = max(pick + self.NOZZLES - self.offset["z"], self.z.mech)

    def _let_go(self, x, y, z) -> None:
        cup, self.tool_cup = self.tool_cup, None
        slot = self.slot_at(x, y)
        if self.lifted:
            if slot and self.rack[slot] is None and z <= self.spots[slot][2] + 30:
                self.rack[slot] = cup
            else:
                self.drop_cup(cup)
                self.tell("cup_let_go_in_the_air", z=z)
        self.lifted = False
        if self.rack["E"] is cup:
            self._stack(cup)

    def drop_cup(self, cup=None) -> None:
        """The cup falls out of the tool."""
        cup = cup or self.tool_cup
        if cup is None:
            return
        if cup is self.tool_cup:
            self.tool_cup = None
            if not self.lifted:
                return
            self.lifted = False
        self.mess.append(("cup", cup))
        self.spilled += cup.food.mass

    def _tip(self, dt, tilt_before) -> None:
        a = self.tilt.mech
        v = (a - tilt_before) / dt if dt else 0.0
        cup = self.tool_cup
        if a > 95 and self.lifted and cup.food.mass > 0:
            if v * self._tilt_v < 0 and abs(v) > 10 and cup.stuck > 0:
                cup.stuck *= self.rng.uniform(0.15, 0.6)        # a jerk loosens part of the clump
                if cup.stuck < 1.0:
                    cup.stuck = 0.0
            stays = cup.glued
            if cup.thick and "tomato" in cup.food.g:
                stays += cup.thick * min(1.0, cup.food.g["tomato"] / cup.food.mass * 1.2)
            loose = cup.food.mass - cup.stuck - stays
            if loose > 0.02:
                k = 3.0 * min(1.0, (a - 90) / 40)
                share = 1 - math.exp(-k * dt)
                part = cup.food.take(loose * share / cup.food.mass)
                if cup.water:
                    part.add(Stuff({"bath_water": cup.water * share}, cup.food.temp))
                    cup.water *= 1 - share
                if self.over_drum:
                    b = self._into_drum(part, "cup")
                    if cup not in b.cups:
                        b.cups.append(cup)
                else:
                    self.spilled += part.mass
                    self.tell("food_spilled", what="cup", grams=part.mass)
        if abs(v) > 10:
            self._tilt_v = v

    # --- drum -----------------------------------------------------------------------------------------

    def _into_drum(self, part: Stuff, what: str) -> Batch:
        d = self.drum
        new = d.batch is None
        if new:
            d.batch = Batch(self.t)
            d.rinses, d.soaked = 0, 0.0
            self.batches.append(d.batch)
        self.tell("food_into_drum", what=what, grams=part.mass, new=new, batch=d.batch,
                  old=d.batch.out_g > 5 or d.water > 20)
        b = d.batch
        if d.water > 0:                                         # rests of wash water become part of the dish
            b.water += d.water
            d.food.add(Stuff({"wash_water": d.water}, d.food.temp))
            d.water = 0.0
        for k, m in part.g.items():
            b.added[k] = b.added.get(k, 0.0) + m
        d.food.add(part)
        return b

    def _sauce(self, pump: Pump, out: dict) -> None:
        jug, g, water = self.jug, out.get("liquid", 0.0), out.get("water", 0.0)
        if pump.hose_off or jug is None:
            self.spilled += g + water
            self.tell("sauce_beside_jug", what=pump.name, grams=g + water)
            return
        if water:
            jug.food.add(Stuff({"rinse_water": water}, 55.0))
        if g:
            self.tell("sauce_into_jug", what=pump.name, grams=g, jug=jug, pump=pump)
            jug.food.add(Stuff({pump.name: g}, 6.0))
            if jug.dose_s is None:
                jug.dose_s = self.t

    # --- lids and bath --------------------------------------------------------------------------------

    def _lids(self, t, dt) -> None:
        for h in self.lid:
            v = 0.0
            if self.k24:
                v = (self.relay(f"lid_{h}_open") - self.relay(f"lid_{h}_close")) / self.truth.lid_s
            if v and self.fault.get("lid_stuck") == h:
                v = 0.0
            if v:
                goal = min(max(self.lid[h] + v * dt, 0.0), 1.0)
                v = (goal - self.lid[h]) / dt
                self.lid[h] = goal
            self.lid_v[h] = v
            self.lid_s[h] += dt * (self.lid[h] > 0.015)
            if self.lid[h] <= 0.015:                                  # shut, as its switch sees it
                self.lid_open_t[h] = None
            elif self.lid_open_t[h] is None:
                self.lid_open_t[h] = t
                self.lid_opens[h] += 1
            elif t - self.lid_open_t[h] > self.cfg["lids"]["max_open_s"]:
                for s in self.slots:
                    c = self.rack[s]
                    if c is not None and c.open_since is None and self.half_of(self.spots[s][0]) == h:
                        c.open_since = t

    def lid_switch(self, half: str, which: str) -> bool:
        lie = self.fault.get("lid_switch")                      # (half, which switch, what it says)
        if lie and lie[0] == half and lie[1] == which:
            return lie[2]
        return self.lid[half] >= 0.985 if which == "open" else self.lid[half] <= 0.015

    @property
    def bath_high(self) -> bool:
        """The second float switch: water above the rim of the overflow."""
        return self.bath_kg > self.BATH_FULL_KG + 0.4

    @property
    def bath_level(self) -> bool:
        """The float switch; it also interrupts the coil of the heater contactor K6."""
        return self.bath_kg > self.BATH_LEVEL_KG

    def _bath(self, t, dt) -> None:
        tr = self.truth
        if self.bath_c < tr.bath_c - 0.4:
            self.bath_on = True
        elif self.bath_c > tr.bath_c + 0.3:
            self.bath_on = False
        allowed = self.k24 and self.relay("bath_heat") and self.bath_level and self.mains
        self.bath_heating = w = tr.bath_w if allowed and self.bath_on and "bath_dead" not in self.fault else 0.0
        cap = self.bath_kg * 4180.0
        steam = 900.0 * math.exp((self.bath_c - 96.0) / 18.0)               # W; the bath is open
        w -= steam + 3.0 * (self.bath_c - AMBIENT)
        self.bath_kg -= steam / 2.26e6 * dt
        if "bath_leak" in self.fault:
            self.bath_kg = max(0.5, self.bath_kg - self.fault["bath_leak"] * dt)
        for name in self.cfg["bath"]["places"]:
            c = self.rack[name]
            if c is None:
                continue
            load = self.loads.get(c.type, {})
            tau = load.get("dip_s", 60) / 3.3                               # assumes that the recipe's times are right
            heat = c.food.heat_capacity * (self.bath_c - c.food.temp) / tau
            c.food.temp += (self.bath_c - c.food.temp) * dt / tau
            w -= heat * 1.12                                                # the steel basket as well
            c.bath_s += dt
            if self.bath_c >= 92.0:
                c.hot_s += dt
            c.water = 140.0
        if self.k24 and self.relay("bath_water") and "no_water" not in self.fault:
            kg = 2.0 / 60.0 * dt
            self.bath_c += (tr.water_temp - self.bath_c) * kg / (self.bath_kg + kg)
            self.bath_kg += kg
        if self.bath_kg > self.BATH_FULL_KG and "overflow_blocked" not in self.fault:
            self.bath_kg = max(self.BATH_FULL_KG, self.bath_kg - 0.1 * dt)
        if self.bath_kg > self.BATH_RIM_KG:
            self.flood += 1000 * (self.bath_kg - self.BATH_RIM_KG)
            self.bath_kg = self.BATH_RIM_KG
        self.bath_c = min(100.0, self.bath_c + w * dt / cap)
        c = self.tool_cup
        if c is not None and self.lifted and c.water > c.keeps:
            faster = 2.5 if abs(self.tilt.mech) > 5 else 1.0
            drip = (c.water - c.keeps) * (1 - math.exp(-dt * faster / 1.6))
            c.water -= drip
            x, y, _ = self.tcp
            if self.slot_at(x, y, 80, 80) not in self.cfg["bath"]["places"]:
                self.spilled += drip

    loads: dict = {}                                                        # set by the rig: recipes, for the dip times

    def _drum(self, t, dt) -> None:
        d, tr = self.drum, self.truth
        want = 0.0
        if self.head_ready:
            want = tr.tilt_speed * (self.relay("drum_up") - self.relay("drum_down"))
        if want or d.rate:
            if self.fault.get("tilt_stuck"):
                want = d.rate = 0.0
            step = tr.tilt_speed * dt / tr.tilt_lag
            d.rate += min(max(want - d.rate, -step), step)
            d.angle = min(max(d.angle + d.rate * dt, -58.0), 78.0)
        drift = self.fault.get("drum_drift")
        if drift and not want and d.angle > -50:
            d.angle += drift * dt
        run = self.head_ready and (self.relay("drum_run") or self.relay("drum_reverse")) and "drum_dead" not in self.fault
        rpm = 5.0 + 25.0 * self.speed_mv / 10000.0 if run else 0.0
        if d.rpm != rpm:
            d.rpm += (rpm - d.rpm) * min(1.0, dt / 0.4)
            if abs(d.rpm - rpm) < 0.05:
                d.rpm = rpm
        d.turned += d.rpm / 60.0 * dt
        if d.angle < 3 and (d.food.g or d.water):
            self._out_of_drum(dt)

    def _out_of_drum(self, dt) -> None:
        d = self.drum
        slope = min(1.0, (3.0 - d.angle) / 45.0)
        food = Stuff()
        m = d.food.mass
        if m > 0:
            if d.batch is not None and d.batch.out_g == 0 and m > 100:
                d.clump = self.fault.get("sticky_drum") or min(25.0, max(0.0, self.rng.gauss(0, 9)))    # it hangs on the blades
            if d.clump > 0 and d.rpm > 3:
                d.clump *= math.exp(-0.25 * d.rpm / 8 * dt * self.fault.get("sticky_share", 1.0))
                if d.clump < 0.5:
                    d.clump = 0.0
            rest = min(m, 4.0 + 0.008 * m + d.clump)                       # a film always stays
            k = 1.1 * slope * (1.0 if d.rpm > 3 else 0.6)
            if m - rest > 0.02:
                food = d.food.take((m - rest) * (1 - math.exp(-k * dt)) / m)
        water = 0.0
        if d.water > 5.0:
            water = (d.water - 5.0) * (1 - math.exp(-2.5 * slope * dt))
            d.water -= water
            if d.water < 6.0:
                water += d.water - 5.0
                d.water = 5.0
                if d.soaked:                                                # one rinse finished
                    if d.food.g:
                        food.add(d.food.take(0.94 if d.soaked > 4 else 0.5))
                    d.rinses += d.soaked > 4
                    d.soaked = 0.0
        grams = food.mass
        if d.batch is not None and d.rinses and d.food.mass < self.WASHED_G:
            d.batch, d.food, d.clump, d.rinses = None, Stuff(temp=d.wall), 0.0, 0     # clean again
        if grams <= 0 and water <= 0:
            return
        b = d.batch
        if b is not None and grams > 0:
            b.out_g += grams
            b.out_heat += grams * (food.temp - 1.0)
        if self.trough <= 15:
            self.trough_food += grams
            self.trough_water += water
            if b is not None:
                b.to_trough += grams
            self.tell("drum_to_trough", grams=grams, water=water, batch=b)
        elif self.trough >= self.TROUGH_PARK - 15:
            bowl = self.pour_bowl
            self.tell("drum_to_bowl", grams=grams, water=water, batch=b, bowl=bowl)
            if bowl is None:
                self.spilled += grams + water
                if b is not None:
                    b.to_deck += grams
                if grams + water > 1:
                    self.mess.append(("deck", None))
            else:
                food.temp -= 1.0
                bowl.food.add(food)
                bowl.water += water
                if b is not None and bowl.batch is not b and grams > 0:
                    bowl.batch, bowl.batch_t = b, self.t
        else:
            self.spilled += grams + water
            if b is not None:
                b.to_deck += grams
            self.tell("drum_beside_trough", grams=grams, water=water, batch=b)
            self.mess.append(("deck", None))

    # --- trough and water -----------------------------------------------------------------------------

    def _trough(self, dt) -> None:
        v = 0.0
        if self.k24 and self.flap_safe:
            v = self.truth.trough_speed * (self.relay("to_park") - self.relay("to_wash"))
        if v:
            goal = self.trough + v * dt
            stop = self.fault.get("trough_stuck")
            if stop is not None and (self.trough - stop) * (goal - stop) <= 0:
                goal = stop
            goal = min(max(goal, 0.0), self.TROUGH_PARK)
            v = (goal - self.trough) / dt
            self.trough = goal
        self.trough_v = v

    @property
    def trough_at_wash(self) -> bool:
        return self.trough < 4 and self.fault.get("trough_switch") != "wash"

    @property
    def trough_at_park(self) -> bool:
        return self.trough > self.TROUGH_PARK - 4 and self.fault.get("trough_switch") != "park"

    def _water(self, dt) -> None:
        on = self.k24 and self.relay("water") and self.trough_at_wash or self.mains and "valve_stuck" in self.fault
        self.flow = 0.0
        if on and "no_water" not in self.fault:
            self.flow = self.truth.water_l_min / 60.0
            litres = self.flow * dt
            self.litres += litres
            d = self.drum
            if 10 < d.angle < 75:
                c1 = d.food.heat_capacity + d.water * 4.18
                c2 = litres * 1000 * 4.18
                d.food.temp = (c1 * d.food.temp + c2 * self.truth.water_temp) / (c1 + c2)
                d.water += litres * 1000
                if d.batch is not None and d.batch.out_g < 5 and d.food.mass > 20:
                    d.batch.water += litres * 1000
                self.tell("water_into_drum", litres=litres)
                if d.water > 5500:
                    self.flood += d.water - 5500
                    d.water = 5500.0
            elif self.trough <= 15:
                self.trough_water += litres * 1000
            else:
                self.tell("water_beside", litres=litres)
                b = self.pour_bowl
                if b is not None:
                    b.water += litres * 1000
        if self.drum.water > 400 and self.drum.rpm > 15:
            self.drum.soaked += dt
        if self.trough_water > 0:
            if "drain_blocked" not in self.fault:
                self.trough_water = max(0.0, self.trough_water - 250.0 * dt)
            if self.trough_water > 3000:
                self.flood += self.trough_water - 3000
                self.trough_water = 3000.0

    # --- heat -----------------------------------------------------------------------------------------

    def heater_electric(self) -> float:
        """Watt drawn by the cook head."""
        f = self.fault.get("heater")
        if not self.head_ready or f == "dead":
            return 0.0
        on = self.relay("heat")
        if f == "stuck":
            return 3000.0
        w = 700.0 + 2800.0 * min(max(self.heat_mv, 0.0), 10000.0) / 10000.0 if on else 0.0
        return w * (self.fault.get("heater_share", 0.5) if f == "weak" else 1.0)

    def _heat(self, dt) -> None:
        d, tr = self.drum, self.truth
        self.heat_w = w = self.heater_electric()
        c = d.food.heat_capacity + d.water * 4.18
        q = 0.0
        temp = d.food.temp
        if c > 40:
            m = d.food.mass + d.water
            ha = tr.h_a * min(1.3, (m / 600.0) ** 0.6) * (1.0 if d.rpm > 2 else 0.35)
            if d.food.mass < 25 and w:                              # lens check: plain water is thin, and it boils at the wall (assumed)
                ha *= 6.0 if temp > 99.0 else 4.0
            q = ha * (d.wall - temp)
            loss = 0.0
            if temp > 45:
                steam = 0.25 * math.exp((temp - 85.0) / 15.0) * dt           # g
                if temp >= 99.5 and q > 0:
                    steam += q / 2260.0 * dt
                loss = steam * 2260.0 / dt + 0.6 * (temp - AMBIENT)
                if d.food.mass > 20 and d.batch is not None:
                    d.food.take(min(0.5, steam / d.food.mass))
                    d.batch.evaporated += steam
                elif temp > 90:                                     # boiling water of the lens check
                    d.water = max(0.0, d.water - steam)
            d.food.temp = min(100.0, temp + (q - loss) * dt / c)
            if d.batch is not None and d.batch.out_g < 5 and d.food.mass > 50:
                d.batch.t_max = max(d.batch.t_max, d.food.temp)
        else:
            d.food.temp = d.wall
        d.wall += (w * tr.heater_eta - q - 1.5 * (d.wall - AMBIENT)) * dt / tr.wall_j_per_k
        # The infrared cut-out sees the wall of the pot only while the drum stands high enough; the bulb on the housing is slow.
        wall = self._through(d.wall, self.pot_glass) + self.pot_offset
        if (wall > 230.0 and d.angle > 24.0 or d.wall > 320.0) and self.thermostat_ok:
            self.thermostat_ok = False
            self.tell("thermostat_tripped")

    # --- sensors --------------------------------------------------------------------------------------

    def _sensors(self, t, dt) -> None:
        d, tr, r = self.drum, self.truth, self.rng
        self.steam += -self.steam * dt / 3.0 + 0.6 * math.sqrt(dt) * r.gauss(0, 1) * 0.5
        food = d.food.mass > 25 or d.water > 100
        if abs(d.angle - 25) < 10:
            if food:
                seen = d.food.temp + tr.wall_view * (d.wall - d.food.temp)
                if d.food.temp > 55:
                    seen -= (d.food.temp - 55) / 30.0 * tr.steam_bias * max(0.0, 1.0 + self.steam)
            else:
                seen = AMBIENT + 0.9 * (d.wall - AMBIENT)
        else:
            seen = 0.7 * AMBIENT + 0.3 * d.wall
        self.ir += (seen + tr.ir_offset - self.ir) * min(1.0, dt / 0.4)
        self.incl += (d.angle + tr.incl_offset - self.incl) * min(1.0, dt / 0.1)
        x, cup = 0.0, self.tool_cup
        if cup is not None and self.lifted:
            x = cup.gross
        elif cup is not None and (home := next((s for s, c in self.rack.items() if c is cup), None)) in self.cfg["bath"]["places"] \
                and self.tcp[2] > self.spots[home][2] + 3:
            x = 0.87 * cup.tare + 0.03 * cup.food.mass          # hangs in the water: a steel basket keeps most of its weight
        self.wrist += (x - self.wrist) * min(1.0, dt / 0.12)
        jug = self.rack["J"]
        x = jug.gross if jug is not None and not (jug is self.tool_cup and self.lifted) else 0.0
        x += self.fault.get("jug_load", 0.0)
        step = (x - self.jug_w) * min(1.0, dt / 0.15)
        self.jug_w += step
        if abs(step) > 1.0 * dt:
            self.jug_moved = t
        i, err = self.pocket_at(0)
        b = self.pockets[i]
        x = b.weight * max(0.0, 1.0 - max(0.0, abs(err) - 6) / 20.0) if b is not None else 0.0
        step = (x - self.bowl_w) * min(1.0, dt / 0.15)
        self.bowl_w += step
        if abs(step) > 1.5 * dt:
            self.bowl_moved = t

    def read_sensor(self, name) -> float:
        """What the transmitter puts on the bus, with noise and faults."""
        self.last_read[name] = self.t
        if name in self.frozen:
            return self.frozen[name]
        g = self.rng.gauss
        if name == "ir":
            wild = self.fault.get("ir_wild")
            if wild is not None:
                return wild
            seen = self._through(self.ir, self.fault["ir_glass"]) if "ir_glass" in self.fault else self.ir
            return seen + self.fault.get("ir_shift", 0.0) + g(0, 0.15)
        if name == "incl":
            return self.incl + self.fault.get("incl_shift", 0.0) + g(0, 0.03)
        if name == "wrist":
            busy = self.t - self.arm_moved
            shake = 12.0 * math.exp(-busy / 0.15) if busy < 1.0 else 0.0
            return self.wrist + self.wrist_zero + g(0, self.truth.wrist_noise + shake)
        if name == "bowl":
            busy = self.t - self.wheel_moved
            shake = 5.0 * math.exp(-busy / 0.15) if busy < 1.0 else 0.0
            return self.bowl_w + self.bowl_zero + g(0, self.truth.bowl_noise + shake)
        if name == "jug":
            shake = 1.5 * math.exp(-(self.t - self.jug_moved) / 0.2)
            return self.jug_w * self.fault.get("jug_gain", 1.0) + self.jug_zero + g(0, self.truth.jug_noise + shake)
        if name == "bath":
            return self.bath_c + g(0, 0.08)
        if name == "air":
            return self.air + g(0, 0.1)
        if name == "product":
            return self.product + g(0, 0.05)
        if name == "water":
            return self.truth.water_temp + self.fault.get("water_hot", 0.0) + g(0, 0.3)
        return AMBIENT

    def is_settled(self, name) -> bool:
        if name == "wrist":
            return self.t - self.arm_moved > 0.6
        if name == "jug":
            return self.t - self.jug_moved > 0.5
        return self.t - self.wheel_moved > 0.6 and self.t - self.bowl_moved > 0.5

    def cold_class(self, type_) -> str:
        return self.loads.get(type_, {}).get("cold_class", "small")

    def _mean_air(self, cup) -> float:
        t0, sum0 = cup.air0
        return (self.air_sum - sum0) / (self.t - t0) if self.t - t0 > 1.0 else self.air

    def _counter(self, dt) -> None:
        for p in self.pumps.values():
            p.stand(dt)
        target = self.fault.get("counter_warm", self.truth.air_c)
        if not self.mains:
            target = max(target, 20.0)
        elif max(self.lid.values()) > 0.05:
            target = max(target, self.truth.air_open_c)
        self.air += (target - self.air) * min(1.0, dt / 240.0)
        self.product += (self.air + 0.5 - self.product) * min(1.0, dt / 2400.0)
        self.air_sum += self.air * dt
        was, h = self.warmed, self.t - self.warmed["t"]
        if h >= 5.0:
            self.warmed = {"t": self.t, "air": self.air_sum, **self.lid_s}
        for s in self.slots:
            c = self.rack[s]
            if c is None:
                continue
            if self.product > c.warmest:
                c.warmest = self.product
            if h >= 5.0:
                half = self.half_of(self.spots[s][0])
                warm_up(c, self.cold_class(c.type), h, (self.air_sum - was["air"]) / h, (self.lid_s[half] - was[half]) / h)
            if self.lid[self.half_of(self.spots[s][0])] > 0.05:
                c.food.temp += (12.0 - c.food.temp) * min(1.0, dt / 12000.0)          # 3 -> 5 C in 50 minutes
            else:
                c.food.temp += (self.product - c.food.temp) * min(1.0, dt / 2400.0)
        for k, rate in (("wrist", "wrist_drift"), ("bowl", "bowl_drift"), ("jug", "jug_drift")):
            v = self.fault.get(rate)
            if v:
                setattr(self, k + "_zero", getattr(self, k + "_zero") + v * dt)
        for b in self.pockets:
            if b is not None and b.food.mass > 20:
                b.food.temp += (AMBIENT - b.food.temp) * dt / 1500.0

    # --- what people do -------------------------------------------------------------------------------

    def open_flap(self, force=False) -> bool:
        """False: it is locked. force: somebody tears it open."""
        if self.bolt and not force:
            return False
        self.flap_open = True
        return True

    def close_flap(self) -> None:
        self.flap_open = False

    def take_bowl(self) -> Bowl | None:
        """Take the bowl out of the window. The flap must be open."""
        i, err = self.pocket_at(1)
        if not self.flap_open or abs(err) > 25:
            return None
        b, self.pockets[i] = self.pockets[i], None
        return b

    def put_bowl(self, bowl: Bowl) -> bool:
        i, err = self.pocket_at(1)
        if not self.flap_open or abs(err) > 25 or self.pockets[i] is not None:
            return False
        self.pockets[i] = bowl
        return True

    def open_door(self, force=False) -> bool:
        """Without mains the locks stay shut: springs. (Outside there is a red pull handle for every door.)"""
        if not (self.door_magnet or force):
            return False
        if self.drives_move and not force:
            self.tell("door_opens_too_early", moving=self.drives_move)
        self.door_open = True
        return True

    def close_door(self) -> None:
        self.door_open = False

    def put_cup(self, slot: str, cup: Cup) -> None:
        cup.loaded_t = self.t
        cup.warmest = self.product
        if slot in self.slots:
            cup.food.temp = self.product
            cup.lid0 = self.lid_s[self.half_of(self.spots[slot][0])]
            cup.air0, cup.layers = (self.t, self.air_sum), [3.0, 3.0, 3.0]
        self.rack[slot] = cup

    def refill(self, liquid: str, grams: float | None = None) -> float:
        p = self.pumps[liquid]
        p.tank = p.capacity if grams is None else grams
        return p.tank

    def empty_drum_by_hand(self) -> None:
        d = self.drum
        rest = d.food.mass
        if rest > 8:
            d.food.take(1 - 8 / rest)
        d.water = min(d.water, 5.0)
        d.clump = 0.0
        if d.batch is not None:
            d.batch.out_g += max(0.0, rest - 8)
            d.batch.to_deck += max(0.0, rest - 8)

    def cut_mains(self) -> None:
        self.mains = False
        for k in self.out:
            self.out[k] = False
        self.heat_mv = self.speed_mv = 0.0

    def restore_mains(self) -> None:
        self.mains = True
