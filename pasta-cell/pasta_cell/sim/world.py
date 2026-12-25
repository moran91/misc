"""The simulated machine: what is really there and what really happens to it.

Nothing in here knows what the control software believes. The emulators (emulators.py) let the software
see this world through Modbus registers only; the monitor (monitor.py) judges it from the true state.
Physical numbers that are not in docs/spec.md are assumptions; docs/software-test-log.md lists them.
"""

import math
import random
from dataclasses import dataclass, field

from .parts import Bowl, Cup, Motor, Pump, Stuff

AMBIENT = 24.0


@dataclass
class Wiring:
    """How the simulated machine is wired. Default: with the small additions README recommends."""

    permits: bool = True          # two spare relays in the contactor coils: heat permit (K1/K2), motion permit (K3/K4/K5)
    turn_sensor: bool = True      # switch that sees the drum turning, on a spare input
    tube_sensors: bool = True     # "liquid present" at the end of each sauce tube, on the pump drive's own input
    relay_timers: bool = True     # relay module can open a relay by itself after a set time
    brake_by_drive: bool = True   # Z brake also closes when the Z drive reports an alarm
    shared_supply: bool = True    # a drive without motor power goes completely dark and forgets its position
    counter: bool = True          # water meter on the counter module; otherwise on a digital input
    pulses_per_l: float = 660.0

    @classmethod
    def as_specified(cls):
        """Exactly docs/spec.md, nothing added."""
        return cls(permits=False, turn_sensor=False, tube_sensors=False, relay_timers=False, brake_by_drive=False)


@dataclass
class Truth:
    """Physical numbers of this one machine. `random` draws a machine from the tolerance range."""

    tilt_speed: float = 8.5           # deg/s
    tilt_lag: float = 0.12            # s until the motor is up to speed or stands
    trough_speed: float = 23.3        # mm/s, 12 s for the whole way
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
    pump_cal: dict = field(default_factory=dict)
    clump_odds: float = 0.12          # cups with a clump that needs shaking

    @classmethod
    def random(cls, rng: random.Random, liquids):
        u = rng.uniform
        return cls(tilt_speed=u(7.5, 9.5), tilt_lag=u(0.08, 0.2), trough_speed=u(20, 26), water_l_min=u(5.2, 6.8),
                   water_temp=u(54, 60), heater_eta=u(0.84, 0.94), wall_j_per_k=u(1900, 2700), h_a=u(30, 42),
                   steam_bias=u(0.5, 2.5), wall_view=u(0.02, 0.06), ir_offset=u(-0.7, 0.7), incl_offset=u(-0.3, 0.3),
                   wrist_noise=u(0.15, 0.4), bowl_noise=u(0.1, 0.3),
                   pump_cal={k: rng.gauss(1.0, 0.008) for k in liquids}, clump_odds=u(0.05, 0.2))


class Batch:
    """Everything that went into the drum between two washes, as it really was."""

    _next = 1

    def __init__(self, t):
        self.id = Batch._next
        Batch._next += 1
        self.t = t
        self.added = {}
        self.cups = []
        self.evaporated = 0.0
        self.t_max = -99.0
        self.out_g = 0.0
        self.out_heat = 0.0
        self.to_trough = 0.0
        self.to_deck = 0.0
        self.water = 0.0                # wash water that got into the food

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
    TROUGH_PARK = 280.0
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
            return Motor(name, c["unit_per_rev"], start, home, c["min"] - 4, c["max"] + 4)

        r = self.rng
        self.x = motor("x", r.uniform(50, 800), ax["x"]["min"])
        self.y = motor("y", r.uniform(20, 400), ax["y"]["min"])
        self.z = motor("z", r.uniform(300, 700), ax["z"]["max"])
        self.tilt = motor("tilt", 0.0, ax["tilt"]["min"])
        self.grip = Motor("grip", 2.0, 12.0, 12.0, 0.0, 12.3)
        self.grip.contact = self._grip_contact
        self.wheel = Motor("wheel", ax["wheel"]["unit_per_rev"], r.uniform(0, 360), friction=4.0)
        self.pumps = {k: Pump(k, cfg["pumps"][k], self.truth.pump_cal.get(k, 1.0)) for k in liquids}
        self.arm = [self.x, self.y, self.z, self.tilt, self.grip]
        self.drives = {m.name: m for m in self.arm + [self.wheel]}
        self.drives.update({k: p.motor for k, p in self.pumps.items()})

        # relays and analog outputs, set by the emulators
        self.out = dict.fromkeys(("drum_up", "drum_down", "drum_run", "drum_reverse", "heat", "water", "to_park",
                                  "to_wash", "ready_light", "beeper", "alarm_light", "door_unlock", "brake_release",
                                  "permit_heat", "permit_motion"), False)
        self.welded = set()             # fault: contacts that stay closed
        self.heat_mv = 0.0
        self.speed_mv = 0.0

        # electricity and doors
        self.mains = True
        self.estop = False
        self.door_open = False
        self.hand = False
        self.hand_since = -1e9
        self.chain = True
        self.chain_changed = -1e9
        self.head_on = False            # contactors K1 and K2: 230 V of the whole cook head (heat, tilt, turning)
        self.head_t = -1e9              # since when
        self.k48 = False                # contactors K3 and K4: lift, X, Y, wheel, pumps, lift brake
        self.k24 = False                # contactor K5: tilt and grip motor, trough, water valve
        self.thermostat_ok = True

        # food, cups and bowls
        self.rack: dict[str, Cup | None] = {c + "-" + row: None for row in cfg["rack"]["rows_y"]
                                            for c in "ABCDEFGH"[:len(cfg["rack"]["columns_x"])]}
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
        self.air = 2.5
        self.product = 3.0
        self.heat_w = 0.0

        # sensors
        self.ir = 25.0
        self.steam = 0.5
        self.incl = self.drum.angle
        self.wrist = 0.0
        self.bowl_w = 0.0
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
        r = self.cfg["rack"]
        for i, cx in enumerate(r["columns_x"]):
            if abs(x - cx) <= dx:
                for row, cy in r["rows_y"].items():
                    if abs(y - cy) <= dy:
                        return "ABCDEFGH"[i] + "-" + row
        return None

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
            if p.motor.move:
                g = p.step(t, dt)
                if g > 0:
                    self._sauce(p, g)
            else:
                p.motor.v = 0.0
        self._trough(dt)
        self._water(dt)
        if self.wheel.move:
            self.wheel.step(t, dt)
            self.wheel_moved = t
        else:
            self.wheel.v = 0.0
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
        if chain != self.chain:
            self.chain, self.chain_changed = chain, t
        w = self.wiring
        head = chain and self.thermostat_ok and (self.relay("permit_heat") or not w.permits)
        if head and not self.head_on:
            self.head_t = t
        self.head_on = head
        k48 = chain and (self.relay("permit_motion") or not w.permits)
        k24 = k48 or self.mains and "k5_sticks" in self.fault
        wheel_on = k48 and not self.hand
        if k48 != self.k48 or k24 != self.k24 or wheel_on != self.wheel.motor_power or self.mains != self._mains_seen:
            self.k48, self.k24, self._mains_seen = k48, k24, self.mains

            def logic(on):
                return self.mains and (on or not w.shared_supply)
            for m in self.arm:
                on = k24 if m in (self.tilt, self.grip) else k48
                m.set_power(t, on, logic(on))
            for p in self.pumps.values():
                p.motor.set_power(t, k48, logic(k48))
            self.wheel.set_power(t, wheel_on, logic(wheel_on))

    _mains_seen = True

    def power_again(self, motor) -> None:
        """A drive that had lost its supply gets it back, if its contactor is closed."""
        on = {self.tilt: self.k24, self.grip: self.k24, self.wheel: self.k48 and not self.hand}.get(motor, self.k48)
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
        if abs(z - self.cfg["rack"]["pick_z"]) > 5:
            return None, None
        slot = self.slot_at(x, y)
        return slot, self.rack.get(slot) if slot else None

    def _grip_contact(self):
        if self.tool_cup is not None:
            return self.HOLD_CONTACT
        slot, cup = self._cup_below()
        if cup is None or self.fault.get("grip_miss") == "beside":
            return None
        return self.HOLD_CONTACT

    def _cup_and_tool(self) -> None:
        x, y, z = self.tcp
        pick = self.cfg["rack"]["pick_z"]
        g = self.grip
        if self.tool_cup is None:
            if g.touching and g.mech <= self.HOLD_CONTACT + 0.05:
                slot, cup = self._cup_below()
                if cup is not None:
                    if self.fault.get("grip_miss"):
                        return                                  # closed, but the hook is not under the flange
                    self.tool_cup, self.lifted = cup, False
        elif g.mech > self.HOLD_CONTACT + 2.0:
            self._let_go(x, y, z, pick)
        if self.tool_cup is not None:
            slot = self.slot_at(x, y)
            if not self.lifted and z > pick + 3:
                for s, c in self.rack.items():
                    if c is self.tool_cup:
                        self.rack[s] = None
                self.lifted = True
            elif self.lifted and z <= pick + 2 and slot and self.rack[slot] is None:
                self.rack[slot] = self.tool_cup
                self.lifted = False
        self._z_obstacle(x, y, z, pick)

    def _z_obstacle(self, x, y, z, pick) -> None:
        """What the tool or the cup lands on when it goes down in the wrong place."""
        floor = -math.inf
        if x < 900 and z < 1000:
            slot = self.slot_at(x, y)
            if slot is None:
                floor = pick + 20
            elif self.tool_cup is not None and self.lifted:
                if self.rack[slot] is not None:
                    floor = pick + 90
            elif self.tool_cup is None and self.rack[slot] is not None and self.grip.mech < 8:
                if not (self.grip.touching or z <= pick + 5):
                    floor = pick + 12
        lo = self.cfg["axes"]["z"]["min"] - 4
        self.z.lo = max(lo, min(floor - self.offset["z"], self.z.mech)) if floor > -math.inf else lo

    def _let_go(self, x, y, z, pick) -> None:
        cup, self.tool_cup = self.tool_cup, None
        slot = self.slot_at(x, y)
        if self.lifted:
            if slot and self.rack[slot] is None and z <= pick + 30:
                self.rack[slot] = cup
            else:
                self.drop_cup(cup)
                self.tell("cup_let_go_in_the_air", z=z)
        self.lifted = False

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
            loose = cup.food.mass - cup.stuck - cup.glued
            if loose > 0.02:
                k = 3.0 * min(1.0, (a - 90) / 40)
                part = cup.food.take(loose * (1 - math.exp(-k * dt)) / cup.food.mass)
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

    def _sauce(self, pump: Pump, g: float) -> None:
        if pump.hose_off or not 12 < self.drum.angle < 72:
            self.spilled += g
            if not pump.hose_off:
                self.tell("food_spilled", what=pump.name, grams=g)
            return
        self._into_drum(Stuff({pump.name: g}, 6.0), pump.name)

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
                d.clump = min(25.0, max(0.0, self.rng.gauss(0, 9)))         # some of it hangs on the blades
            if d.clump > 0 and d.rpm > 3:
                d.clump *= math.exp(-0.25 * d.rpm / 8 * dt)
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
        if d.batch is not None and d.rinses and d.food.mass < 0.3:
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
        if self.k24 and not self.hand:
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
            d.food.temp = min(100.0, temp + (q - loss) * dt / c)
            if d.batch is not None and d.batch.out_g < 5 and d.food.mass > 50:
                d.batch.t_max = max(d.batch.t_max, d.food.temp)
        else:
            d.food.temp = d.wall
        d.wall += (w * tr.heater_eta - q - 1.5 * (d.wall - AMBIENT)) * dt / tr.wall_j_per_k
        if d.wall > 230.0 and self.thermostat_ok:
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
        x = self.tool_cup.gross if self.tool_cup is not None and self.lifted else 0.0
        self.wrist += (x - self.wrist) * min(1.0, dt / 0.12)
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
            return self.ir + self.fault.get("ir_shift", 0.0) + g(0, 0.15)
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
        return self.t - self.wheel_moved > 0.6 and self.t - self.bowl_moved > 0.5

    def _counter(self, dt) -> None:
        target = self.fault.get("counter_warm", 2.5)
        if not self.mains:
            target = max(target, 20.0)
        elif self.door_open:
            target = max(target, 6.0)
        self.air += (target - self.air) * min(1.0, dt / 240.0)
        self.product += (self.air + 0.5 - self.product) * min(1.0, dt / 2400.0)
        for c in self.rack.values():
            if c is not None:
                c.food.temp = self.product
                if self.product > c.warmest:
                    c.warmest = self.product
        for k, rate in (("wrist", "wrist_drift"), ("bowl", "bowl_drift")):
            v = self.fault.get(rate)
            if v:
                setattr(self, k + "_zero", getattr(self, k + "_zero") + v * dt)
        for b in self.pockets:
            if b is not None and b.food.mass > 20:
                b.food.temp += (AMBIENT - b.food.temp) * dt / 1500.0

    # --- what people do -------------------------------------------------------------------------------

    def put_hand_in(self) -> None:
        self.hand, self.hand_since = True, self.t

    def take_hand_out(self) -> None:
        self.hand = False

    def take_bowl(self) -> Bowl | None:
        """Take the bowl out of the window. The hand must be in."""
        i, err = self.pocket_at(1)
        if not self.hand or abs(err) > 25:
            return None
        b, self.pockets[i] = self.pockets[i], None
        return b

    def put_bowl(self, bowl: Bowl) -> bool:
        i, err = self.pocket_at(1)
        if not self.hand or abs(err) > 25 or self.pockets[i] is not None:
            return False
        self.pockets[i] = bowl
        return True

    def open_door(self, force=False) -> bool:
        if self.mains and not (self.relay("door_unlock") or force):
            return False
        self.door_open = True
        return True

    def close_door(self) -> None:
        self.door_open = False

    def put_cup(self, slot: str, cup: Cup) -> None:
        cup.loaded_t = self.t
        cup.warmest = self.product
        cup.food.temp = self.product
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
