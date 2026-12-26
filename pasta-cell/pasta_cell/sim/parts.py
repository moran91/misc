"""Moving parts, food and pumps of the simulated machine."""

import math

# J/(g K); anything not listed counts as 3.4
CP = {"water": 4.18, "tomato": 3.95, "cream": 3.35, "brine": 3.9, "spice": 3.6, "truffle_oil": 2.0, "parmesan": 2.3,
      "mozzarella": 2.7, "pasta": 3.3, "gnocchi": 3.4, "ravioli": 3.2, "mushrooms": 3.9, "cherry_tomatoes": 4.0}


class Stuff:
    """A heap of food: grams per ingredient and one temperature."""

    __slots__ = ("g", "temp")

    def __init__(self, grams=None, temp=4.0):
        self.g = dict(grams or {})
        self.temp = temp

    @property
    def mass(self) -> float:
        return sum(self.g.values())

    @property
    def heat_capacity(self) -> float:
        return sum(m * CP.get(k, 3.4) for k, m in self.g.items())

    def add(self, other: "Stuff") -> None:
        c1, c2 = self.heat_capacity, other.heat_capacity
        if c1 + c2 > 0:
            self.temp = (c1 * self.temp + c2 * other.temp) / (c1 + c2)
        for k, m in other.g.items():
            self.g[k] = self.g.get(k, 0.0) + m

    def take(self, fraction: float) -> "Stuff":
        fraction = min(max(fraction, 0.0), 1.0)
        part = Stuff({k: m * fraction for k, m in self.g.items()}, self.temp)
        for k in self.g:
            self.g[k] *= 1.0 - fraction
        return part

    def clear(self) -> None:
        self.g.clear()


# How food in the counter warms up, per cold_class: (air to top, top to middle layer, that one to the core, open lid, shut lid, air to core), per
# second. Fitted to the 3-D cold model of sim_physics for a kitchen that is worse than about 98.5 % of its 600 random kitchens (29 to 31 C,
# weak air flow), with lids that open for 18 to 55 s at a time and air that moves; error 0.03 to 0.07 C on average, 0.13 C at most on the low side.
COLD = {"pasta": (0.002735, 0.0003117, 0.001452, 0.0768, 0.009448, 1.1e-07), "filled": (0.004822, 0.0005633, 0.002604, 0.1345, 0.01822, 1.1e-07),
        "extras": (0.01873, 0.0002824, 0.009454, 0.949, 0.08125, 1.1e-07), "small": (0.00334, 0.006291, 0.00181, 0.06558, 0.01206, 1.1e-07)}


def warm_up(cup: "Cup", cold_class: str, dt: float, air: float, open_share: float) -> None:
    ka, k1, k2, lid, leak, side = COLD.get(cold_class, COLD["small"])
    top, mid, core = cup.layers
    cup.layers = [top + dt * (ka * (air - top) + k1 * (mid - top) + lid * open_share + leak), mid + dt * (k1 * (top - mid) + k2 * (core - mid)),
                  core + dt * (k2 * (mid - core) + side * (air - core))]


class Cup:
    """Basket, pan, small cup or jug. `stuck` is the part that needs shaking, `glued` never comes out."""

    _next = 1

    def __init__(self, kind, type_, tare, food: Stuff, stuck=0.0, glued=0.0):
        self.id = Cup._next
        Cup._next += 1
        self.kind, self.type, self.tare, self.food = kind, type_, tare, food
        self.stuck, self.glued = stuck, glued
        self.loaded_t = 0.0
        self.open_since = None          # when its lid had been open for a minute, for the first time
        self.warmest = food.temp        # highest product temperature it has stood in
        self.net_at_load = food.mass
        self.water = 0.0                # bath water hanging in the basket
        self.keeps = 25.0               # ... and how much of it stays after draining
        self.hot_s = 0.0                # seconds in water of at least 92 C
        self.bath_s = 0.0               # seconds in the water altogether
        self.dose_s = None              # jug: when the first sauce went in
        self.hand_g = 0.0               # jug: grams that a person has put in or taken out since it was filled
        self.thick = 0.0                # jug: grams that stay in it after a tomato sauce, on top of `glued`
        self.lid0 = self.lid_s = 0.0    # seconds its half lid has been open: when it was put in, and from then until it was taken out
        self.air0 = (0.0, 0.0)          # when it was put in: (time, sum of the air temperature)
        self.air_mean = 0.0             # average of the counter air from then until it was taken out
        self.out_t = None               # when it was last lifted out of its place in the counter
        self.layers = [3.0, 3.0, 3.0]   # true temperature of the food: top, below, middle (see COLD)
        self.lifts: list = []           # times at which the basket was lifted a little in the bath
        self.up = False

    @property
    def gross(self) -> float:
        return self.tare + self.food.mass + self.water


class Bowl:
    def __init__(self, tare=24.0, count=1):
        self.tare, self.count = tare, count
        self.food = Stuff()
        self.batch = None
        self.batch_t = 0.0              # when the dish was poured
        self.confirmed = False          # a person has promised to throw it away
        self.water = 0.0

    @property
    def weight(self) -> float:
        return self.tare * self.count + self.food.mass + self.water


class _Move:
    """Position over time of one move with constant acceleration (or of braking to a stop)."""

    __slots__ = ("t0", "p0", "s", "v", "a", "d", "t1", "t2", "t3", "target", "brake")

    def __init__(self, t0, p0, target, v, a, d):
        dist = abs(target - p0)
        self.s = 1.0 if target >= p0 else -1.0
        v = min(v, math.sqrt(2 * dist * a * d / (a + d))) if dist > 0 else 0.0
        self.t0, self.p0, self.v, self.a, self.d, self.target, self.brake = t0, p0, v, a, d, target, False
        self.t1 = v / a
        self.t3 = v / d
        self.t2 = (dist - v * v / (2 * a) - v * v / (2 * d)) / v if v > 0 else 0.0

    @classmethod
    def braking(cls, t0, p0, v0, d):
        m = cls.__new__(cls)
        m.t0, m.p0, m.s, m.v, m.a, m.d = t0, p0, (1.0 if v0 >= 0 else -1.0), abs(v0), 1.0, d
        m.t1 = m.t2 = 0.0
        m.t3 = m.v / d
        m.brake = True
        m.target = p0 + m.s * m.v * m.v / (2 * d)
        return m

    def at(self, t):
        """(position, speed, finished)"""
        x = t - self.t0
        if x < self.t1:
            return self.p0 + self.s * 0.5 * self.a * x * x, self.s * self.a * x, False
        s1 = 0.0 if self.brake else self.v * self.v / (2 * self.a)
        x -= self.t1
        if x < self.t2:
            return self.p0 + self.s * (s1 + self.v * x), self.s * self.v, False
        x -= self.t2
        if x < self.t3:
            return self.p0 + self.s * (s1 + self.v * self.t2 + self.v * x - 0.5 * self.d * x * x), \
                self.s * (self.v - self.d * x), False
        return self.target, 0.0, True


class Motor:
    """One integrated stepper together with what it moves.

    `pos` (motor revolutions) is what the drive counts, `mech` (mm or deg) is where the part really is.
    They differ after a slipping belt, after the drive lost its supply, or when somebody pushed the part.
    """

    BOOT_S = 0.8

    def __init__(self, name, unit_per_rev, start=0.0, home_at=None, lo=-math.inf, hi=math.inf, friction=30.0):
        self.name, self.unit = name, unit_per_rev
        self.base = start
        self.pos = 0.0
        self.home_at, self.lo, self.hi = home_at, lo, hi
        self.friction = friction            # rev/s2 when coasting without power
        self.quick_dec = 400.0              # rev/s2 with its quick stop
        self.halted = False                 # its quick-stop input is on: brakes, and takes no new move
        self.motor_power = True
        self.logic = True
        self.boot_until = 0.0
        self.enabled = True
        self.homed = False
        self.alarm = 0
        self.move = None
        self.v = 0.0                        # rev/s
        self.homing = None
        self.path_done = True
        self.status_t = 0.0                 # the status word lags the motor a little
        self.old_status = 0
        self.blocked = False                # fault: the part cannot move
        self.obstacle = False               # ... because something is in the way that a person can take out
        self.brake_closed = False
        self.soft = False                   # current reduced: pushes gently, no alarm
        self.contact = None                 # function -> smallest possible mech, or None
        self.touching = False
        self.stall_t = 0.0
        self.slipped = 0.0                  # belt jumped so far, in mm or degrees
        self.faults: set = set()            # no_brake: does not obey its quick stop
        self.starts = 0                     # how many moves were started, for the monitor

    @property
    def mech(self) -> float:
        return self.base + self.pos * self.unit

    @property
    def speed(self) -> float:
        return self.v * self.unit

    @property
    def holding(self) -> bool:
        return self.motor_power and self.enabled and not self.alarm

    def answers(self, t) -> bool:
        return self.logic and t >= self.boot_until

    def set_power(self, t, motor: bool, logic: bool) -> None:
        if motor != self.motor_power:
            self.motor_power = motor
            if not motor:
                self.homing = None
                if self.v:
                    self.move = _Move.braking(t, self.pos, self.v, self.friction)
                if logic:
                    self.alarm = self.alarm or 0x0002           # under-voltage
        if logic != self.logic:
            self.logic = logic
            if logic:                                           # wakes up without any memory
                self.base, self.pos = self.mech, 0.0
                self.slipped = 0.0
                self.move, self.v = None, 0.0
                self.homed, self.alarm, self.enabled, self.path_done = False, 0, True, False
                self.boot_until = t + self.BOOT_S
                self.soft = False

    def start(self, t, target, rps, acc, dec) -> None:
        if not self.holding or self.halted:
            return                                              # the drive takes the command and does nothing
        if self.move and not self.move.brake and abs(self.move.target - target) < 1e-9:
            return
        self._mark(t)
        self.homing = None
        self.move = _Move(t, self.pos, target, rps, acc, dec)
        self.path_done = False
        self.stall_t = 0.0
        self.starts += 1

    def stop(self, t) -> None:
        if "no_brake" in self.faults:
            return
        self._mark(t)
        self.homing = None
        if self.move and not self.move.brake or self.v and not self.move:
            self.move = _Move.braking(t, self.pos, self.v, self.quick_dec)

    def halt(self, t, on: bool) -> None:
        """The quick-stop input, wired to the safety relay."""
        if on and not self.halted:
            self.stop(t)
        self.halted = on

    def home(self, t, positive, fast_rps, slow_rps) -> None:
        if not self.holding or self.halted or self.home_at is None:
            return
        self._mark(t)
        self.homed = False
        self.path_done = False
        self.homing = (1.0 if positive else -1.0, fast_rps, slow_rps, t + 0.4)
        self.move = None
        self.stall_t = 0.0
        self.starts += 1

    def zero_here(self) -> None:
        self.base, self.pos = self.mech, 0.0
        self.slipped = 0.0

    def push(self, delta) -> None:
        """Somebody moves the part by hand (the motor has no power)."""
        if self.logic:
            self.pos += delta / self.unit
        else:
            self.base += delta

    def slip(self, delta) -> None:
        """Belt or coupling slips: the part moves, the encoder does not see it."""
        self.base += delta
        self.slipped += delta

    def _mark(self, t) -> None:
        self.old_status = self._status_now()
        self.status_t = t + 0.012

    def _status_now(self) -> int:
        running = self.move is not None or self.homing is not None
        return (1 if self.alarm else 0) | (2 if self.enabled and not self.alarm else 0) | (4 if running else 0) \
            | (0x10 if not running else 0) | (0x20 if self.path_done and not running else 0) | (0x40 if self.homed else 0)

    def status_word(self, t) -> int:
        return self.old_status if t < self.status_t else self._status_now()

    @property
    def busy(self) -> bool:
        return self.move is not None or self.homing is not None

    def step(self, t, dt) -> None:
        if self.move is None and self.homing is None:
            self.v = 0.0
            return
        if self.homing:
            s, fast, slow, end = self.homing
            here, goal = self.mech, self.home_at
            left = (goal - here) * s
            if left <= 1e-6:
                self._go(t, dt, self.pos)
                if t >= end:
                    self.base, self.pos = self.mech, 0.0
                    self.slipped = 0.0
                    self.homing, self.homed, self.path_done, self.v = None, True, True, 0.0
                return
            new = self.pos + s * min(fast * dt, left / self.unit)
            self.homing = (s, fast, slow, t + 1.0 / max(slow, 0.05) * 0.3)      # slow second approach
            self._go(t, dt, new)
            return
        p, v, done = self.move.at(t)
        if self._go(t, dt, p) and done:
            self.path_done = not self.move.brake
            self.move, self.v = None, 0.0

    def _go(self, t, dt, new) -> bool:
        """Move to `new` revolutions if nothing is in the way. Returns False when it is."""
        delta = new - self.pos
        if delta and (self.brake_closed or self.blocked and self.motor_power):
            return self._stall(t, dt)
        mech = self.base + new * self.unit
        low = self.lo
        touching = False
        if self.contact is not None:
            c = self.contact()
            if c is not None and c > low:
                low, touching = c, mech < c
        if mech < low or mech > self.hi:
            stop = low if mech < low else self.hi
            self.pos = (stop - self.base) / self.unit
            self.touching = touching
            return self._stall(t, dt)
        self.touching = False
        self.stall_t = 0.0
        self.v = delta / dt if dt > 0 else 0.0
        self.pos = new
        return True

    def _stall(self, t, dt) -> bool:
        self.v = 0.0
        if self.move and self.move.brake:
            self.move = None
            return False
        self.stall_t += dt
        if self.motor_power and self.stall_t > (0.6 if self.touching else 0.12) and not (self.touching and self.soft):
            self.alarm = 0x0020                                 # following error too large
            self.move = self.homing = None
        return False


class Tube:
    """What is in the hose of one pump, from the nozzle (front) to the container (back), in gram: sauce, rinse water or air."""

    def __init__(self, grams: float):
        self.size = grams
        self.seg = [["air", grams]]

    def _push(self, end, kind, g) -> None:
        if g <= 0:
            return
        i = 0 if end == "front" else -1
        if self.seg and self.seg[i][0] == kind:
            self.seg[i][1] += g
        elif end == "front":
            self.seg.insert(0, [kind, g])
        else:
            self.seg.append([kind, g])

    def _pop(self, end, g) -> dict:
        """Take g gram off one end; returns how much of it was what."""
        out = {}
        i = 0 if end == "front" else -1
        while g > 1e-12 and self.seg:
            kind, there = self.seg[i]
            part = min(g, there)
            out[kind] = out.get(kind, 0.0) + part
            self.seg[i][1] -= part
            g -= part
            if self.seg[i][1] <= 1e-12:
                self.seg.pop(i)
        return out

    def forward(self, g, kind, grams) -> dict:
        """Pump g gram; `grams` of it is `kind`, the rest air. Returns what leaves the nozzle."""
        out = self._pop("front", g)
        self._push("back", kind, grams)
        self._push("back", "air", g - grams)
        return out

    def backward(self, g) -> dict:
        """Returns what leaves the other end."""
        back = self._pop("back", g)
        self._push("front", "air", g)
        return back

    def in_front(self, depth, kind="liquid") -> float:
        """Gram of `kind` in the first part of the hose."""
        total = 0.0
        for k, g in self.seg:
            part = min(g, depth)
            total += part if k == kind else 0.0
            depth -= part
            if depth <= 0:
                break
        return total


class Pump:
    """A hose pump that pushes a sauce out of a cold container through a short hose into the jug."""

    DRIP_G = 0.35                           # falls down shortly after the pump has stopped
    ROLLERS = 3                             # assumed: with every roller that lets go of the hose the flow nearly stops
    PULSE = 0.8

    def __init__(self, name, cfg, cal=1.0, hose=1.0):
        self.name = name
        self.nominal = cfg["g_per_rev"]
        self.g_per_rev = self.nominal * cal
        self.gear = cfg.get("gear", 1)
        self.motor = Motor(name, 1.0, friction=200.0)
        self.warm = cfg["warm_hose_g"] * hose   # this part of the hose, next to the nozzle, is outside the cold counter
        self.tube = Tube(cfg["hose_g"] * hose)
        self.tube.seg = [["air", self.warm * 1.1], ["liquid", self.tube.size - 1.1 * self.warm]]
        self.source = "tank"                    # where the suction end hangs: tank, water (bucket) or air
        self.warm_s = 0.0                       # so long there has been sauce in the warm part
        self.powered_s = 0.0                    # ... and the pump could have drawn it back
        self.used_t = None                      # first use since the last rinse
        self.rinsed_g = 0.0                     # rinse water that has come out since the last sauce
        self.tank = 0.0
        self.capacity = cfg["tank_g"]
        self.blocked = False
        self.hose_off = False               # delivers beside the jug
        self.drop = 0.0
        self.still = 0.0

    def _pushed(self, turns: float) -> float:
        a = 2 * math.pi * self.ROLLERS
        return turns - self.PULSE * math.sin(a * turns) / a

    def step(self, t, dt) -> dict:
        """Returns the grams that left the nozzle: {"liquid": .., "water": ..}"""
        m = self.motor
        if self.blocked and m.busy:
            m.blocked = True
        before = m.pos
        m.step(t, dt)
        turned = self._pushed(m.pos / self.gear) - self._pushed(before / self.gear)
        if not turned:
            self.still += dt
            if self.drop and self.still > 0.25:
                g, self.drop = self.drop, 0.0
                return {"liquid": g}
            return {}
        self.still = 0.0
        g = turned * self.g_per_rev
        if g > 0:
            got = min(g, self.tank) if self.source == "tank" else g if self.source == "water" else 0.0
            self.tank -= got if self.source == "tank" else 0.0
            out = self.tube.forward(g, "water" if self.source == "water" else "liquid", got)
            sauce, water = out.get("liquid", 0.0), out.get("water", 0.0)
            if sauce:
                self.used_t = t if self.used_t is None else self.used_t
                self.rinsed_g = 0.0
            elif water:
                self.rinsed_g += water
                if self.rinsed_g > 0.8 * self.tube.size:
                    self.used_t = None
            hang = min(self.DRIP_G - self.drop, 0.2 * sauce)
            self.drop += hang
            return {"liquid": sauce - hang, "water": water}
        back = self.tube.backward(-g)
        if self.source == "tank":
            self.tank += back.get("liquid", 0.0)
        return {}

    def stand(self, dt) -> None:
        """Sauce in the warm part of the hose? A film on the wall is always there and does not count."""
        if self.tube.in_front(self.warm) > 0.15 * self.warm:
            self.warm_s += dt
            self.powered_s = self.powered_s + dt if self.motor.motor_power and not self.blocked else 0.0
        else:
            self.warm_s = self.powered_s = 0.0
