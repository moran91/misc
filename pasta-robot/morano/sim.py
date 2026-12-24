"""A simulated machine: motors, heat, food, sensors and faults, behind the same tags as the real one.

It keeps its own ground truth and records `violations` (crashes, spills, scorching) by looking at
where things physically are. The controller never sees that list; the tests do.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

CP_FOOD = 3.6        # J/gK, sauce and pasta mix
LATENT = 2257.0      # J/g
TANK_C, ROOM_C = 4.0, 25.0
WATER_G, BOILER_W = 7000.0, 3400.0      # the 7 l / 3.4 kW countertop boiler on the order list
LOW_G, BRIM_G, FILL_G_S, FILL_C = 5000.0, 10000.0, 17.0, 45.0     # low float, too full, top-up of 1 l/min from the mixing valve
DRUM_W = 5000.0                          # rated input of the induction drum cooker, 85% reaches the wall


@dataclass
class Food:
    """What is in a drum or bowl."""
    parts: dict = field(default_factory=dict)
    temp: float = ROOM_C
    pasta: str | None = None
    doneness: float = 0.0
    scorch: float = 0.0
    peak_c: float = 0.0
    double: bool = False         # two portions of pasta went in
    short: bool = False          # part of the pasta fell beside the drum

    @property
    def mass(self):
        return sum(self.parts.values())

    def add(self, what, grams, temp):
        m = self.mass
        self.temp = (self.temp * m + temp * grams) / (m + grams) if m + grams > 0 else temp
        self.parts[what] = self.parts.get(what, 0.0) + grams


class Axis:
    """A motor that moves at a limited speed and may be told to stall.

    Like the real drives it forgets where it is when its power is cut: it then reads 0 wherever it
    stands, until it has gone slowly to its home switch.
    """

    def __init__(self, pos, speed, home=0.0, turn=None):
        self.pos = self.target = float(pos)          # where it really is, and where it is going
        self.speed, self.stalled = speed, False
        self.home_at, self.turn = home, turn         # turn: a wheel, home is every `turn` units
        self.zero, self.homed, self.homing = 0.0, True, False

    def lose_power(self):
        self.target = self.zero = self.pos
        self.homed = self.homing = False

    def halt(self):
        self.homing, self.target = False, self.pos

    def go_home(self):
        self.homing, self.homed = True, False
        self.target = math.ceil(self.pos / self.turn - 1e-9) * self.turn if self.turn else self.home_at

    def read(self):
        return self.pos - self.zero

    def command(self, value):
        self.target = float(value) + self.zero

    def step(self, dt):
        before, speed = self.pos, self.speed * (0.4 if self.homing else 1.0)
        if not self.stalled:
            d = self.target - self.pos
            self.pos += max(-speed * dt, min(speed * dt, d))
        if self.homing and abs(self.pos - self.target) < 1e-9:
            self.homing, self.homed, self.zero = False, True, self.pos - (0.0 if self.turn else self.home_at)
        return abs(self.pos - before) > 1e-9


class Lane:
    def __init__(self, sim, name, x):
        c = sim.cfg["pasta"]
        self.sim, self.name, self.x = sim, name, x
        self.carousel, self.basket = Axis(0, 2.0, turn=12), Axis(0, 45.0)          # cells/s, deg/s
        self.tilt, self.drawer = Axis(35, 40.0), Axis(0, 250.0)           # deg/s, mm/s
        self.gate, self.rpm, self.power, self.rinse = False, 0.0, 0.0, False
        kinds = list(c)
        self.cells = ["pasta", kinds[1], "pasta", kinds[2], "pasta", kinds[3]] * 2
        self.water_c, self.level_ok, self.boil_set = 98.5, True, 0.0          # level_ok = False: the float says low
        self.water_g, self.fill = WATER_G, False
        self.in_basket: str | None = None
        self.doneness = self.basket_water = 0.0
        self.seen = 0
        self.drum, self.wall_c, self.residue, self.rinse_water = Food(), 30.0, 0.0, 0.0
        self.bowl: Food | None = Food()
        self.jam_portion, self.double, self.tipping = 0, False, 0.0
        self.pouring = False
        self.lid_closed = True
        self.staff_at: float | None = None
        self.lamp, self.presses, self.press_at = False, 0, None          # the lit button beside the drawer

    # -- physics ------------------------------------------------------------------------------
    def step(self, dt):
        s, v = self.sim, self.sim.violation
        if not self.lid_closed:                                # the lid switch cuts this motor's power by itself
            self.carousel.lose_power()
        wheel_moved = [a.step(dt) for a in (self.carousel, self.basket, self.tilt, self.drawer)][0]
        ang, tilt = self.basket.pos, self.tilt.pos
        dip_speed = self.basket.speed * (0.4 if self.basket.homing else 1.0)
        if self.basket.target != ang and ang < 30 and dip_speed > 60 and not self.basket.stalled:
            v(f"{self.name}: boiling water splashed")
        self.tipping = self.tipping + dt if ang > 40 else 0.0
        if wheel_moved and not self.lid_closed:
            v(f"{self.name}: carousel turned with the lid open")

        # carousel: a portion falls if a cell is over the hole and the gate is open
        idx = round(self.carousel.pos)
        if self.gate:
            if abs(self.carousel.pos - idx) > 0.05:
                v(f"{self.name}: carousel turned with the gate open")
            elif self.cells[idx % 12] is not None:
                if self.jam_portion > 0:
                    self.jam_portion -= self.carousel.target != self.carousel.pos
                else:
                    kind = self.cells[idx % 12]
                    self.cells[idx % 12] = None
                    self.seen += 1
                    if ang > 5:
                        v(f"{self.name}: pasta dropped while the basket was away")
                    elif self.in_basket:
                        v(f"{self.name}: two portions in one basket")
                        self.double = True
                    else:
                        self.in_basket, self.doneness = kind, 0.0
                        self.water_c -= s.cfg["pasta"][kind]["portion_g"] * 3.4 * 90 / (self.water_g * 4.19)
                        self.water_g -= s.cfg["pasta"][kind]["cooked_g"] - s.cfg["pasta"][kind]["portion_g"]    # soaked up

        # boiler: losses and steam
        heat = BOILER_W if (self.has_water() and self.water_c < self.boil_set and s.safe) else 0.0
        steam = 1300.0 if self.water_c > 97 else 0.0
        self.water_c = min(100.0, self.water_c + (heat - 500.0 - steam) * dt / (self.water_g * 4.19))
        self.water_g -= steam * dt / LATENT
        if self.fill and s.safe:                               # the main valve closes when the machine stops
            g = FILL_G_S * dt
            self.water_c += (FILL_C - self.water_c) * g / (self.water_g + g)
            self.water_g += g
        if self.water_g > BRIM_G:
            v(f"{self.name}: the boiler overflowed")
        if self.water_g < 1500 and heat:
            v(f"{self.name}: the boiler was heated almost dry")
        if self.in_basket:
            if ang < 15:
                self.doneness += dt * max(0.0, (self.water_c - 75) / 23) / s.cfg["pasta"][self.in_basket]["boil_s"]
                self.basket_water = 90.0
            else:                                              # keeps cooking slowly in its own steam
                self.doneness += dt * 0.25 / s.cfg["pasta"][self.in_basket]["boil_s"]
                if ang > 25:
                    self.basket_water *= math.exp(-dt / 2.0)

        # basket tips into the drum
        if self.in_basket and ang > 150:
            p = s.cfg["pasta"][self.in_basket]
            if not 75 <= tilt <= 95:
                v(f"{self.name}: pasta tipped out with the drum at {tilt:.0f} deg")
            else:
                # Tried with loose pieces in the 3D model: a slow flip throws part of the pasta off early.
                self.drum.short = self.tipping > 110 / 60
                self.drum.add("pasta", p["cooked_g"] * (0.5 if self.drum.short else 1.0), 88.0)
                self.drum.add("water", self.basket_water, 88.0)
                self.drum.pasta, self.drum.doneness = self.in_basket, self.doneness
                self.drum.double, self.double = self.double, False
            self.in_basket = None
        if ang > 60 and tilt < 70:
            v(f"{self.name}: basket at {ang:.0f} deg hits the drum (tilt {tilt:.0f})")

        # drum wall and food: 2.4 kg steel wall, heat goes in through the wall
        d = self.drum
        q = DRUM_W * 0.85 * self.power / 100 if s.safe else 0.0
        turning = self.rpm > 5
        area = min(1.0, d.mass / 350)
        ua = (38.0 if turning else 9.0) * area * s.heat_scale
        to_food = ua * (self.wall_c - d.temp) if d.mass > 1 else 0.0
        cool = 1.2 * (self.wall_c - ROOM_C)
        if self.rinse:
            self.rinse_water = min(900.0, self.rinse_water + 70 * dt)
        if self.rinse_water > 1 and d.mass < 1:
            to_food += 60.0 * max(0.0, self.wall_c - 60)
            if self.rpm > 15:
                self.residue *= math.exp(-dt / 6.0)
        self.wall_c += (q - to_food - cool) * dt / (2400 * 0.5)
        if d.mass > 1:
            gain = to_food - 0.35 * (d.temp - ROOM_C)
            if d.temp >= 96 and gain > 0:                      # boiling: water leaves as steam
                d.parts["water"] = d.parts.get("water", 0.0) - gain * dt / LATENT
            else:
                d.temp += gain * dt / (d.mass * CP_FOOD)
            if self.wall_c > 155 or (not turning and self.wall_c > 120):
                d.scorch += dt
            d.peak_c = max(d.peak_c, d.temp)
            self.residue = max(self.residue, 0.03 * d.mass)
            if d.pasta:
                d.doneness += dt * 0.35 * max(0.0, (d.temp - 75) / 23) / s.cfg["pasta"][d.pasta]["boil_s"]
        if self.wall_c > 230:
            v(f"{self.name}: drum overheated ({self.wall_c:.0f} C)")

        # pouring
        if tilt < 5 and d.mass > 1:
            clean = self.bowl is not None and (self.pouring or self.bowl.mass < 1)
            if self.drawer.pos < 390 or not clean:
                v(f"{self.name}: poured food with no empty bowl underneath")
                self.drum = Food(temp=ROOM_C)
            elif tilt < -20 and self.rpm > 15:
                flow = min(1.0, dt * 0.9)
                for k in list(d.parts):
                    g = d.parts[k] * flow
                    d.parts[k] -= g
                    self.bowl.parts[k] = self.bowl.parts.get(k, 0.0) + g
                b, self.pouring = self.bowl, True
                b.temp, b.pasta, b.doneness, b.scorch, b.peak_c = d.temp, d.pasta, d.doneness, d.scorch, d.peak_c
                b.double, b.short = d.double, d.short
                if d.mass < 8:
                    self.drum = Food()
        if tilt > 5:
            self.pouring = False
        if tilt < -20 and self.rinse_water > 0:
            if self.drawer.pos > 20:
                v(f"{self.name}: rinse water poured with the drawer in")
            self.rinse_water *= math.exp(-dt / 0.8)
            if self.rinse_water < 5:
                self.rinse_water = 0.0
        if self.rinse and d.mass > 1:
            v(f"{self.name}: rinsed a drum that still had food in it")

        # staff see the lamp, check that an empty bowl is in and press the button
        if not (self.lamp and self.drawer.pos < 5 and self.bowl and self.bowl.mass < 1):
            self.press_at = None
        elif self.press_at is None:
            self.press_at = s.t + 3
        elif s.t > self.press_at:
            self.presses, self.press_at = self.presses + 1, None

        # staff collect a full bowl and leave an empty one
        if self.drawer.pos < 5 and self.bowl and self.bowl.mass > 50:
            if self.staff_at is None:
                self.staff_at = s.t + s.rng.expovariate(1 / s.staff_delay) + 3 if s.staff_delay else 1e18
            elif s.t >= self.staff_at:
                self.staff_at = None
                s.served.append((s.t, self.name, self.bowl))
                self.bowl = Food() if s.staff_bring_bowl else None

    def has_water(self):
        return self.level_ok and self.water_g > LOW_G


class Sim:
    def __init__(self, machine: dict, lanes=("A", "B"), seed=1, staff_delay=20.0):
        self.cfg, self.rng, self.t = machine, random.Random(seed), 0.0
        self.staff_delay, self.staff_bring_bowl = staff_delay, True
        self.lanes = {n: Lane(self, n, machine["lanes"][n]["x"]) for n in lanes}
        self.shuttle = Axis(0, 500.0, home=300.0)
        self.cup, self.cup_open, self.cup_stuck, self.wasted_g = {}, False, False, 0.0
        self.pump = {k: 0.0 for k in machine["pumps"]}
        self.pumped = {k: 0.0 for k in machine["pumps"]}
        self.pump_err = {k: self.rng.gauss(1.0, 0.012) for k in machine["pumps"]}
        self.tank = {k: float(p["tank_g"]) for k, p in machine["pumps"].items()}
        self.auger = {k: 0.0 for k in machine["augers"]}
        self.hopper = {k: float(a["hopper_g"]) for k, a in machine["augers"].items()}
        self.bridged = {k: 0 for k in machine["augers"]}      # reversals needed to clear a jam
        self.bridge_rate = 0.004                              # chance per second of running
        self.last_dir = {k: 1 for k in machine["augers"]}
        self.fridge_c, self.chill_c = 3.5, 3.8
        self.heat_scale = 1.0                                 # how well heat passes from wall to food
        self.safety_ok, self.refill_door = True, False         # emergency stop chain; the upper pantry door is open
        self.frozen: dict[str, float] = {}                    # tag -> stuck sensor value
        self.violations: list[tuple[float, str]] = []
        self.served: list[tuple[float, str, Food]] = []

    @property
    def safe(self):
        return self.safety_ok and not self.refill_door

    def violation(self, text):
        if not self.violations or self.violations[-1][1] != text:
            self.violations.append((round(self.t, 1), text))

    def refill(self):
        for k, p in self.cfg["pumps"].items():
            self.tank[k] = float(p["tank_g"])
        for k, a in self.cfg["augers"].items():
            self.hopper[k] = float(a["hopper_g"])

    def staff_clean(self, lane):
        """Someone empties and wipes a stopped lane and leaves a clean bowl."""
        ln = self.lanes[lane]
        ln.drum, ln.in_basket, ln.bowl, ln.rinse, ln.rinse_water = Food(), None, Food(), False, 0.0
        ln.pouring, ln.staff_at, ln.gate, ln.double = False, None, False, False

    def lane_under_shuttle(self):
        for ln in self.lanes.values():
            if abs(self.shuttle.pos - ln.x) < 5:
                return ln

    def step(self, dt):
        self.t += dt
        if not self.safe:                                      # safety relay has cut the motor power
            for ln in self.lanes.values():
                ln.power = 0.0
                for a in (ln.carousel, ln.basket, ln.drawer):
                    a.lose_power()
                ln.tilt.target = ln.tilt.pos                   # the bought drum cooker keeps its own angle
            self.shuttle.lose_power()
            self.pump = dict.fromkeys(self.pump, 0.0)
            self.auger = dict.fromkeys(self.auger, 0.0)
        moving = self.shuttle.step(dt)
        here = self.lane_under_shuttle()
        for ln in self.lanes.values():
            if abs(self.shuttle.pos - ln.x) < 260 and ln.basket.pos > 50:
                self.violation(f"{ln.name}: shuttle and basket collided")

        for k, a in self.cfg["augers"].items():
            w = self.auger[k]
            if w < 0 and self.last_dir[k] > 0 and self.bridged[k]:
                self.bridged[k] -= 1
            self.last_dir[k] = 1 if w >= 0 else -1
            if w <= 0:
                continue
            if not self.bridged[k] and self.rng.random() < self.bridge_rate * dt:
                self.bridged[k] = self.rng.choice((1, 1, 2))
            if self.bridged[k]:
                continue
            g = min(self.hopper[k], a["g_s"] * w / 100 * dt * max(0.0, self.rng.gauss(1.0, 0.5)))
            self.hopper[k] -= g
            if abs(self.shuttle.pos - a["x"]) > 15 or self.cup_open:
                self.violation(f"{a['solid']} dropped on the floor")
            else:
                self.cup[a["solid"]] = self.cup.get(a["solid"], 0.0) + g
                density = {b["solid"]: b["g_ml"] for b in self.cfg["augers"].values()}
                if sum(m / density[what] for what, m in self.cup.items()) > self.cfg["cup"]["holds_ml"]:
                    self.violation("toppings fell over the rim of the cup")

        for k, p in self.cfg["pumps"].items():
            w = self.pump[k]
            self.pumped[k] += p["ml_s"] * w / 100 * dt
            if w > 0:
                g = min(self.tank[k], p["ml_s"] * w / 100 * dt * p["density"] * self.pump_err[k])
                self.tank[k] -= g
                if here is None or moving or here.tilt.pos < 25:
                    self.violation(f"{p['fluid']} pumped with no drum underneath")
                else:
                    here.drum.add(p["fluid"], g, TANK_C + 2)

        if self.cup_open and self.cup and not self.cup_stuck:
            if abs(self.shuttle.pos - self.cfg["shuttle"]["waste_x"]) < 5 and not moving:
                self.wasted_g += sum(self.cup.values())
            elif here is None or moving:
                self.violation("solids cup opened with no drum underneath")
            else:
                for what, g in self.cup.items():
                    here.drum.add(what, g, TANK_C + 2)
            self.cup = {}
        for ln in self.lanes.values():
            ln.step(dt)

    # -- the tags the controller reads and writes ----------------------------------------------
    def get(self, tag):
        if tag in self.frozen:
            return self.frozen[tag]
        head, rest = tag.split(".", 1)
        noise = self.rng.gauss
        if rest.endswith("homed"):
            return self.axis(tag).homed
        if head in self.lanes:
            ln = self.lanes[head]
            return {
                "lid.closed": lambda: ln.lid_closed, "carousel.pos": ln.carousel.read, "gate.open": lambda: ln.gate,
                "portion.seen": lambda: ln.seen, "basket.pos": ln.basket.read,
                "drum.tilt": lambda: ln.tilt.pos, "drum.wall_c": lambda: ln.wall_c + noise(0, 1.5),
                "drum.food_c": lambda: ln.drum.temp + noise(0, 1.0), "drawer.pos": ln.drawer.read,
                # the two bowl sensors look at the place under the drum, not at the place where staff put the bowl
                "bowl.present": lambda: ln.bowl is not None and ln.drawer.pos > 390,
                "bowl.empty": lambda: ln.bowl is not None and ln.drawer.pos > 390 and ln.bowl.mass < 1,
                "bowl.presses": lambda: ln.presses, "boiler.full": lambda: ln.water_g >= WATER_G,
                "boiler.temp_c": lambda: ln.water_c + noise(0, 0.2), "boiler.level_ok": ln.has_water,
            }[rest]()
        if head == "pump":
            ch, what = rest.split(".")
            return self.pumped[ch] if what == "ml" else self.tank[ch] > 0.5
        return {
            "shuttle.pos": self.shuttle.read, "safety.ok": lambda: self.safe,
            "cup.mass_g": lambda: sum(self.cup.values()) + noise(0, 0.25),
            "fridge.temp_c": lambda: self.fridge_c, "chill.temp_c": lambda: self.chill_c,
        }[tag]()

    def axis(self, tag):
        """The motor behind a tag such as A.basket.homed or shuttle.home."""
        name = tag.rsplit(".", 1)[0]
        return self.shuttle if name == "shuttle" else getattr(self.lanes[name[0]], name[2:])

    def set(self, tag, value):
        if not self.safe:
            return
        head, rest = tag.split(".", 1)
        if rest == "drawer.stop":
            if value:
                self.lanes[head].drawer.halt()
            return
        if rest.endswith("home"):
            if value:
                self.axis(tag).go_home()
            return
        if head in self.lanes:
            ln = self.lanes[head]
            axis = {"carousel.target": ln.carousel, "basket.target": ln.basket,
                    "drum.tilt_target": ln.tilt, "drawer.target": ln.drawer}.get(rest)
            if axis:
                axis.command(value)
            elif rest == "basket.speed":
                ln.basket.speed = float(value)
            else:
                attr = {"gate.open": "gate", "drum.rpm": "rpm", "drum.power": "power",
                        "rinse.on": "rinse", "boiler.setpoint": "boil_set", "boiler.fill": "fill",
                        "bowl.lamp": "lamp"}[rest]
                setattr(ln, attr, value)
        elif head == "pump":
            self.pump[rest] = float(value)
        elif head == "auger":
            self.auger[rest] = float(value)
        elif tag == "shuttle.target":
            self.shuttle.command(value)
        elif tag == "cup.open":
            self.cup_open = bool(value)
        else:
            raise KeyError(tag)
