"""Machine geometry for the physics tests (spec rev C; rev A and rev B can still be replayed for the record).

Frame: the spec's world frame, metres, but x is measured from the drum axis (rev B: x = X - 1320 mm, rev C: x = X - 1680 mm).
y points to the back, z up.  Angles in the spec are degrees.

Everything that is a *guess* about a bought part sits in this file so it can be replaced by a measurement.
"""
from __future__ import annotations
import os
from dataclasses import dataclass, replace
import numpy as np
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "..", "config", "machine.yaml")
RECIPES = os.path.join(HERE, "..", "config", "recipes.demo.yaml")
REVB = os.path.join(HERE, "revb", "machine.yaml")                 # frozen copies for the "before" tests
REVB_RECIPES = os.path.join(HERE, "revb", "recipes.demo.yaml")
X0 = 1.320                      # world X of the drum axis in rev B
X0C = 1.680                     # and in rev C: everything on the cook side moved 360 mm to the right, nothing else


def machine(fn=None):
    with open(fn or CONFIG) as f:
        return yaml.safe_load(f)


# ------------------------------------------------------------------ drum (cook head)
@dataclass(frozen=True)
class Drum:
    pivot_y: float = 0.330
    pivot_z: float = 1.225
    r: float = 0.150            # inner radius
    length: float = 0.300
    pivot_from_closed: float = 0.130
    casing_r: float = 0.195     # assumed in the spec
    coil_below: float = 0.080   # coil box below the casing (assumed)
    coil_halfwidth: float = 0.125   # my guess
    motor_len: float = 0.150    # assumed
    motor_r: float = 0.110      # assumed

    def axis(self, deg):
        """unit vector from closed end to mouth, (y, z)"""
        b = np.radians(deg)
        return np.array([-np.cos(b), np.sin(b)])

    def low(self, deg):
        """unit vector in the drum cross-section pointing to its lowest side, (y, z)"""
        b = np.radians(deg)
        return np.array([-np.sin(b), -np.cos(b)])

    def mouth(self, deg):
        return np.array([self.pivot_y, self.pivot_z]) + (self.length - self.pivot_from_closed) * self.axis(deg)

    def closed(self, deg):
        return np.array([self.pivot_y, self.pivot_z]) - self.pivot_from_closed * self.axis(deg)

    def low_lip(self, deg):
        return self.mouth(deg) + self.r * self.low(deg)

    def high_lip(self, deg):
        return self.mouth(deg) - self.r * self.low(deg)

    def frame(self, p, deg):
        """world points (n,3) -> (s along the axis from the closed end, q towards the low side, x)"""
        p = np.atleast_2d(p)
        d = p[:, 1:3] - self.closed(deg)
        return d @ self.axis(deg), d @ self.low(deg), p[:, 0]

    def local(self, p, deg):
        """world points (n,3) -> (s along axis from closed end, radius)"""
        s, q, x = self.frame(p, deg)
        return s, np.hypot(q, x)


# ------------------------------------------------------------------ cups
@dataclass(frozen=True)
class Cup:
    """Rectangular pan.  x is the 108 mm direction, y the long direction (it is tipped over a short edge)."""
    name: str
    ly_rim: float               # outer rim along y
    lx_rim: float               # outer rim along x
    depth: float
    flange: float = 0.012       # rim flange width (the 1.0 l capacity of a GN 1/9-100 pan forces about 12 mm)
    draft_deg: float = 4.0
    corner_r: float = 0.022     # vertical corner radius
    bottom_r: float = 0.015
    wall: float = 0.0008
    axis_above_rim: float = 0.035
    empty_kg: float = 0.260

    @property
    def iy(self):               # inner half length at the rim
        return self.ly_rim / 2 - self.flange

    @property
    def ix(self):
        return self.lx_rim / 2 - self.flange

    def half(self, d):
        """inner half sizes (x, y) at depth d below the rim"""
        t = np.tan(np.radians(self.draft_deg)) * d
        return self.ix - t, self.iy - t

    def volume(self):
        d = np.linspace(0, self.depth, 200)
        hx, hy = self.half(d)
        a = 4 * hx * hy - (4 - np.pi) * self.corner_r ** 2
        return np.trapezoid(a, d)


KIT = Cup("kit", 0.176, 0.108, 0.100)
FINISH = Cup("finish", 0.072, 0.108, 0.060, flange=0.009, corner_r=0.012, bottom_r=0.008, empty_kg=0.090)


def tip(yz, tilt_deg, dirn=-1):
    """turn a point (y, z) measured from the tilt axis.  dirn -1: cup tips to the back (rev B), +1: to the front (rev A)"""
    t = np.radians(tilt_deg) * dirn
    y, z = yz
    return np.array([y * np.cos(t) - z * np.sin(t), y * np.sin(t) + z * np.cos(t)])


# ------------------------------------------------------------------ cup tool, nozzles, funnel, bowl
@dataclass(frozen=True)
class Tool:
    arm_in: float = 0.058       # side arms: inner and outer face, measured from the cup centre
    arm_out: float = 0.085
    arm_r: float = 0.016        # around the axis at the front
    back_from: float = 0.105    # everything else starts here behind the axis ...
    back_up: float = 0.025      # ... and this much above it
    back_half: float = 0.100
    back_top: float = 0.180     # my guess
    back_to: float = 0.350      # my guess (then the Y arm)


@dataclass(frozen=True)
class Post:
    """vertical block: nozzle bundle, wash nozzle, infrared sensor"""
    name: str
    x: float
    y: float
    z: float                    # lower end
    r: float
    h: float = 0.100            # my guess


NOZZLES = Post("sauce nozzles", 1.436 - X0, 0.190, 1.465, 0.022)
WASH = Post("wash nozzle", 1.204 - X0, 0.170, 1.465, 0.012)
INFRARED = Post("infrared sensor", 1.436 - X0, 0.130, 1.480, 0.015)
WASH_C = Post("wash nozzle", 1.564 - X0C, 0.130, 1.465, 0.012)     # rev C: leans 20 deg to the back, no sauce nozzles over the drum any more
INFRARED_C = Post("infrared sensor", 1.796 - X0C, 0.130, 1.480, 0.015)


@dataclass(frozen=True)
class Funnel:
    y: float = 0.245            # outlet centre
    top_z: float = 0.985
    out_z: float = 0.855
    lx: float = 0.300           # inlet: spec does not say which way round the 300 x 220 goes; see test C
    front: float = 0.110        # inlet edge in front of / behind the outlet centre
    back: float = 0.110
    out_d: float = 0.150
    rear_top_z: float | None = None     # top edge at the back, if it is lower than at the front
    square: bool = False                # outlet out_d x out_d instead of round
    rear_lx: float | None = None        # inlet width at the back, if it is narrower than at the front
    ear: float = 0.0                    # rear corners raised by this much ...
    ear_w: float = 0.090                # ... falling to nothing over this width along the rear edge
    lip: float = 0.0                    # rear edge bent inwards (to the front) by this much, level


@dataclass(frozen=True)
class Bowl:
    y: float = 0.245
    rim_z: float = 0.750
    deck_z: float = 0.680
    top_r: float = 0.092
    bot_r: float = 0.075
    height: float = 0.068


# ------------------------------------------------------------------ motion
def trapezoid_time(dist, v, a):
    dist = abs(dist)
    if dist < v * v / a:
        return 2 * np.sqrt(dist / a)
    return v / a + dist / v


def trapezoid(t, dist, v, a):
    """position and velocity at time t of a move of signed length dist"""
    s = np.sign(dist)
    d = abs(dist)
    if d == 0:
        return 0.0, 0.0
    if d < v * v / a:
        tp = np.sqrt(d / a)
        T = 2 * tp
        vp = a * tp
    else:
        tp = v / a
        T = v / a + d / v
        vp = v
    if t <= 0:
        return 0.0, 0.0
    if t >= T:
        return dist, 0.0
    if t < tp:
        return s * 0.5 * a * t * t, s * a * t
    if t < T - tp:
        return s * (0.5 * a * tp * tp + vp * (t - tp)), s * vp
    r = T - t
    return s * (d - 0.5 * a * r * r), s * a * r


class Path:
    """Piecewise trapezoid path for one axis: list of (start_time, target, v, a)"""

    def __init__(self, x0):
        self.x0 = x0
        self.seg = []           # (t0, x0, dist, v, a, T)
        self.end = x0
        self.t = 0.0

    def move(self, target, v, a, t0=None):
        t0 = self.t if t0 is None else t0
        d = target - self.end
        T = trapezoid_time(d, v, a) if d else 0.0
        self.seg.append((t0, self.end, d, v, a, T))
        self.end = target
        self.t = t0 + T
        return self

    def wait(self, dt):
        self.t += dt
        return self

    def at(self, t):
        x, vel = self.x0, 0.0
        for (t0, xs, d, v, a, T) in self.seg:
            if t < t0:
                break
            p, vel = trapezoid(t - t0, d, v, a) if d else (0.0, 0.0)
            x = xs + p
        return x, vel


def wilson(k, n, z=1.96):
    """95 % interval for a pass rate"""
    if n == 0:
        return 0.0, 0.0, 1.0
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return p, max(0.0, c - h), min(1.0, c + h)


if __name__ == "__main__":
    d = Drum()
    for b in (60, 45, 25, 0, -45, -60):
        print(b, "mouth", d.mouth(b).round(4), "front/low lip", d.low_lip(b).round(4), "high lip", d.high_lip(b).round(4))
    print("kit cup volume ml", round(KIT.volume() * 1e6), " finish cup volume ml", round(FINISH.volume() * 1e6))
    for th in (90, 135, 145, 165):
        print(th, "outer pour edge rel. to axis (mm)", (tip((0.088, -0.035), th) * 1000).round(1),
              "inner", (tip((KIT.iy, -0.035), th) * 1000).round(1))
