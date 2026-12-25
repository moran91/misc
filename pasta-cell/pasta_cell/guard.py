"""All interlocks in one place.

Whatever moves, heats or lets water run asks here first, in automatic mode as well as when a person jogs the machine
by hand. A refusal in automatic mode means a mistake in the sequence; the machine then stops (code INTERLOCK).
The numbers behind "rule" are those of docs/spec.md.
"""

from .errors import Refused

SPILL_DEG = 8.0          # below this angle something may run out of the drum


class Guard:
    def __init__(self, m):
        self.m = m
        self.io = m.io
        self.flowing = False            # food is running into the bowl; stopping half-way would not make it safer

    # --- general --------------------------------------------------------------------------------------

    def motion(self) -> None:
        """Rule 1."""
        if not self.io.get("safety_ok"):
            raise Refused("the safety chain is open")
        if not self.m.power.motors:
            raise Refused("the motors have no power")

    def hand(self) -> None:
        """Rule 6."""
        if self.io.get("hand"):
            raise Refused("there is a hand in the bowl window")

    def _content(self) -> str:
        return self.m.content.state

    # --- loader ---------------------------------------------------------------------------------------

    def _located(self):
        lo = self.m.loader
        if not lo.known:
            raise Refused("the loader does not know where it is")
        return lo

    def loader_z(self, z: float) -> None:
        self.motion()
        lo = self._located()
        g, (x, y, _) = lo.geo, lo.here
        if lo.x.busy or lo.y.busy:
            raise Refused("the loader is moving sideways")
        if x > g.rack_x_max:
            low = g.pour_z if x > g.zone_x else g.travel_z
            if z < low - 0.5:
                raise Refused("not that low beside the cook head")
            return
        if z < g.hover_z - 0.5:
            if not any(abs(x - sx) < 1.0 and abs(y - sy) < 1.0 for sx, sy in g.slots.values()):
                raise Refused("going down is only possible above a cup position")
            if abs(lo.tilt.pos) > 1.0:
                raise Refused("the cup tool is not upright")
            if z < g.pick_z - 0.5:
                raise Refused("lower than the pick height")

    def loader_xy(self, x: float, y: float) -> None:
        """Rules 5 and 11."""
        self.motion()
        lo = self._located()
        g, (x0, y0, z) = lo.geo, lo.here
        if lo.z.busy:
            raise Refused("the loader is moving up or down")
        if z < max(g.lowest_sideways(x0), g.lowest_sideways(x)) - 0.5:
            raise Refused("too low to move sideways")
        if x > g.zone_x:
            if not self.m.drum.at_load:
                raise Refused("the drum is not in the loading position")
            if x0 <= g.zone_x and (abs(y0 - g.pour_y) > 1.0 or abs(y - g.pour_y) > 1.0):
                raise Refused("the cook head may only be approached straight from the left")
        if (x > g.rack_x_max or x0 > g.rack_x_max) and abs(lo.tilt.pos) > 1.0:
            raise Refused("the cup must be upright on the way")

    def cup_tilt(self, deg: float) -> None:
        self.motion()
        if abs(deg) <= 1.0:                     # upright is always right
            return
        lo = self._located()
        g, (x, y, z) = lo.geo, lo.here
        if lo.x.busy or lo.y.busy or lo.z.busy:
            raise Refused("the loader is moving")
        if abs(x - g.pour_x) > 1.5 or abs(y - g.pour_y) > 1.5 or abs(z - g.pour_z) > 1.5:
            if self.m.store["held"]:
                raise Refused("a cup may only be tipped above the drum")
            if z < g.travel_z - 1:
                raise Refused("too low to turn the tool")
        elif not self.m.drum.at_load:
            raise Refused("the drum is not in the loading position")

    def tool_open(self) -> None:
        self.motion()
        held = self.m.store["held"]
        if held and held["phase"] not in ("picking", "placing"):
            lo = self.m.loader
            if not lo.z.known or lo.here[2] > lo.geo.pick_z + 2:
                raise Refused("there is a cup in the tool")

    def homing(self) -> None:
        self.motion()
        if self.m.drum.tilting:
            raise Refused("the drum is moving")

    # --- drum -----------------------------------------------------------------------------------------

    def drum_tilt(self, deg: float) -> None:
        """Rules 2 and 11."""
        self.motion()
        if self.m.loader.inside:
            raise Refused("the loader is above the cook head")
        if self.m.drum.watt and abs(deg - self.m.drum.cook) > 1:
            raise Refused("the heat is on")
        a = self.m.drum.angle
        if a is None:
            raise Refused("the drum angle is unknown")
        if self.io.on("water"):
            raise Refused("the water is running")
        if deg < SPILL_DEG:                     # tilting up again is always allowed
            self._outlet()

    def drum_tilting(self, deg: float) -> None:
        """While the drum is on its way."""
        if self.m.loader.inside:
            raise Refused("the loader is above the cook head")
        a = self.m.drum.angle
        if deg < SPILL_DEG:
            self._outlet()
            if a is not None and a < SPILL_DEG and self._content() == "food":
                self.flowing = True

    def _outlet(self) -> None:
        """Rule 2: what runs out of the drum goes into the trough, or into an empty bowl that has been weighed."""
        io = self.io
        wash, park = io.get("trough_at_wash"), io.get("trough_at_park")
        if wash and not park:
            if self._content() == "food":
                raise Refused("a dish must not be poured into the trough")
            return
        if park and not wash:
            if self._content() != "food":
                raise Refused("only a dish may be poured into a bowl")
            if not self.m.wheel.bowl_ready and not self.flowing:
                raise Refused("no empty bowl has been weighed at the pour point")
            return
        raise Refused("the trough is neither under the funnel nor parked")

    def heat(self) -> None:
        """Rules 1 and 4."""
        self.motion()
        d = self.m.drum
        if self._content() != "food" or self.m.content.grams < 150:
            raise Refused("there is no food in the drum")
        if not d.turning:
            raise Refused("the drum is not turning")
        a = d.angle
        if a is None or abs(a - d.cook) > 6:
            raise Refused("the drum is not in the cooking position")

    def spin(self) -> None:
        self.motion()

    # --- trough, water, wheel -------------------------------------------------------------------------

    def water(self) -> None:
        """Rules 2 and 3 (no water into food)."""
        self.motion()
        if not self.io.get("trough_at_wash") or self.io.get("trough_at_park"):
            raise Refused("the trough is not under the funnel")
        if self._content() == "food":
            raise Refused("there is food in the drum")
        if self.io.get("drain_high"):
            raise Refused("the drain is full")
        a = self.m.drum.angle
        if a is None or not 15 < a < 70 or self.m.drum.tilting:
            raise Refused("the drum is not in the washing position")

    def _drum_shut(self) -> None:
        a = self.m.drum.angle
        if a is None or a < SPILL_DEG or self.m.drum.tilting < 0:
            raise Refused("the drum is not upright")

    def trough(self) -> None:
        """Rules 2 and 6."""
        self.motion()
        self.hand()
        if self.io.on("water") or self.m.wash.running_by_itself:
            raise Refused("water is running")
        self._drum_shut()

    def wheel(self) -> None:
        """Rule 6. Below a trough under the funnel the wheel may turn at any time."""
        self.motion()
        self.hand()
        if self.m.trough.place != "wash":
            self._drum_shut()

    def pump(self) -> None:
        self.motion()
        a = self.m.drum.angle
        if a is None or not 18 < a < 68 or self.m.drum.tilting:
            raise Refused("the drum is not below the sauce nozzles")
