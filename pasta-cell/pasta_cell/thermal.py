"""Food temperature: the infrared reading, and a second opinion from the energy put in.

The infrared sensor is the only thing that looks at the food, and rule 3 (nothing below 75 C is served) hangs on
it. So its reading is never believed alone:
  * a value that does not flicker at all is a dead sensor,
  * a jump faster than any food can heat up is a broken one,
  * a simple heat model, fed with the electric power, says how warm the food can be at most; a dish counts as
    hot only when the reading AND the model say so,
  * after every dish the sensor looks at wash water of known temperature (see wash.py).
"""

from collections import deque

CP = {"water": 4.18, "tomato": 3.9, "cream": 3.4, "brine": 3.9, "spice": 3.6}
CP_FOOD = 3.4                    # J/(g K), cooked pasta with solids
CP_CHEESE = 2.6


def steam_w(food_c: float) -> float:
    """Heat that leaves the open drum with the steam."""
    return 560.0 * 2.0 ** ((food_c - 85.0) / 10.4)


class HeatModel:
    """Two lumps: drum wall and food. Start values come from control.yaml and are tuned on the real cooker."""

    def __init__(self, c: dict, wall_c: float):
        self.c = c
        self.wall = wall_c
        self.food = 5.0
        self.cap = 0.0                # J/K of the food
        self.energy = 0.0             # J put into the wall
        self.ua_x = 1.0               # plain water takes the heat better than food (lens check)

    def add(self, grams: float, cp: float, temp: float) -> None:
        c = grams * cp
        if c <= 0:
            return
        self.food = (self.food * self.cap + temp * c) / (self.cap + c) if self.cap else temp
        self.cap += c

    def step(self, dt: float, watt: float, turning: bool = True) -> None:
        c = self.c
        n = max(1, int(dt / 0.5) + 1)
        h = dt / n
        ua = c["wall_to_food_w_per_k"] * min(1.3, (self.cap / 2100.0) ** 0.6) * (1.0 if turning else 0.35) * self.ua_x
        for _ in range(n):
            q = ua * (self.wall - self.food) if self.cap > 100 else 0.0
            loss = 0.0
            if self.food > 60:
                loss = steam_w(self.food)
            self.wall += (watt * c["efficiency"] - q - c["loss_w_per_k"] * (self.wall - 25.0)) * h / c["wall_j_per_k"]
            if self.cap > 100:
                self.food = min(100.0, self.food + (q - loss) * h / self.cap)
        self.energy += watt * c["efficiency"] * dt

    def seconds_to(self, target: float, watt: float, food: float | None = None) -> float:
        """Calculated heating time from now to `target` at constant power. food: a better value of the food temperature."""
        twin = HeatModel(self.c, self.wall)
        twin.food, twin.cap, twin.ua_x = self.food if food is None else food, self.cap, self.ua_x
        t = 0.0
        while twin.food < target and t < 900:
            twin.step(2.0, watt)
            t += 2.0
        return t


class Thermometer:
    """Turns the raw infrared samples into a temperature, a slope and a verdict on the sensor."""

    def __init__(self, c: dict, clock):
        self.c, self.clock = c, clock
        self.reset()

    def reset(self) -> None:
        self.samples = deque(maxlen=160)           # (time, value) while the drum stands at COOK with food in it
        self.last_raw = None
        self.same_since = None
        self.reference = None                      # last value before a suspicious jump
        self.off_since = None

    def feed(self, t: float, raw: float | None) -> None:
        if raw is None:
            return
        if raw != self.last_raw:
            self.last_raw, self.same_since = raw, t
        self.samples.append((t, raw))

    @property
    def value(self) -> float | None:
        """Median of the last second and a half."""
        now = self.clock.now()
        v = sorted(x for t, x in self.samples if now - t < 1.6)
        return v[len(v) // 2] if len(v) >= 3 else None

    @property
    def slope(self) -> float:
        """deg C per second over the last 7 s (least squares)."""
        now = self.clock.now()
        pts = [(t - now, x) for t, x in self.samples if now - t < 7.0]
        if len(pts) < 8 or pts[-1][0] - pts[0][0] < 3.0:
            return 0.0
        n = len(pts)
        mt = sum(p[0] for p in pts) / n
        mx = sum(p[1] for p in pts) / n
        den = sum((p[0] - mt) ** 2 for p in pts)
        return sum((p[0] - mt) * (p[1] - mx) for p in pts) / den if den else 0.0

    @property
    def silent(self) -> float:
        """Seconds since the last sample."""
        return self.clock.now() - self.samples[-1][0] if self.samples else 0.0

    def trouble(self) -> str | None:
        """Why the sensor cannot be believed, or None."""
        now = self.clock.now()
        if not self.samples:
            return None
        if self.silent > 1.5:
            return "does not answer"
        raw = self.samples[-1][1]
        if not -4.0 <= raw <= 160.0:                   # nothing in this machine is colder than the counter
            return f"shows {raw:.0f} C"
        if self.same_since is not None and now - self.same_since > self.c["frozen_s"]:
            return f"stands still at {raw:.1f} C"
        return self._jump(now)

    def _jump(self, now) -> str | None:
        """A step that stays: median before against median after."""
        before = sorted(x for t, x in self.samples if 1.6 <= now - t < 3.2)
        after = sorted(x for t, x in self.samples if now - t < 1.1)
        if len(before) < 5 or len(after) < 5:
            return None
        a, b = before[len(before) // 2], after[len(after) // 2]
        # Nothing between is slow heating: 3.5 kW warm 300 g of food by at most 3 C per second.
        if abs(b - a) > self.c["jump_c"] + 2.0:
            return f"jumped from {a:.0f} to {b:.0f} C"
        return None
