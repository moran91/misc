"""All interlocks in one place.

Whatever moves, heats or lets water run asks here first, in automatic mode as well as when a person jogs the machine
by hand. A refusal in automatic mode means a mistake in the sequence; the machine then stops (code INTERLOCK).
The numbers behind "rule" are those of docs/spec.md.
"""

from .errors import Refused, StopFault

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

    def flap(self) -> None:
        """Rule 6."""
        if not self.m.flap.locked or self.io.on("flap_unlock"):
            raise Refused("the bowl window is not closed and locked")

    def _content(self) -> str:
        return self.m.content.state

    # --- loader ---------------------------------------------------------------------------------------

    def _located(self):
        lo = self.m.loader
        lost = next((a for a in (lo.x, lo.y, lo.z, lo.tilt) if not a.known), None)
        if lost:
            raise StopFault("POSITION_UNKNOWN", axis=lost.label)
        return lo

    def loader_z(self, z: float) -> None:
        """Rules 5 and 12: down only above a place for cups, over the rack only below a lid that is confirmed open."""
        self.motion()
        lo = self._located()
        g, (x, y, z0) = lo.geo, lo.here
        held = lo.m.store["held"]
        full = held and held["phase"] != "placing"
        if lo.x.busy or lo.y.busy:
            raise Refused("the loader is moving sideways")
        if held and held["kind"] == "jug" and x > g.jug_x and z < g.jug_z:
            raise Refused("the jug must stay high above the drip shield")
        if z >= g.travel_z - 0.5:
            if z > z0 and full and x > g.rack_x_max and z0 < g.travel_z - 5:
                p = g.place_at(x, y)
                if p is not None and p.back_y is not None and abs(y - p.y) < 1:
                    raise Refused("the jug stands below the nozzles")
            return
        if x > g.zone_x:
            if z < g.pour_z - 0.5:
                raise Refused("not that low above the cook head")
            return
        p = g.place_at(x, y)
        if x <= g.rack_x_max:
            self._lid_open(x)
            if z >= g.hover_z - 0.5:
                return
        if p is None:
            raise Refused("going down is only possible above a place for a cup")
        if z < p.free_z - 0.5 and abs(lo.tilt.pos) > 1.0:
            raise Refused("the cup tool is not upright")
        if p.shut and self.m.lids.contradicts(p.shut):
            raise StopFault("LID_SWITCHES", side=p.shut)
        if p.shut and (not self.m.lids.is_closed(p.shut) or self.m.lids.want[p.shut] != "closed"):
            raise Refused(f"the {p.shut} lid is not closed")
        if z < lo.pick_z(p) - 0.5:
            raise Refused("lower than the pick height")
        if p.back_y is not None:                                       # the dosing place
            at_back = abs(y - p.back_y) < 1
            if at_back and z < p.pick_z + p.lift - 0.5:
                raise Refused("not that low behind the dosing place")
            if not at_back and full and z > p.pick_z + p.lift + 0.5:
                raise Refused("the jug stands below the nozzles")

    def _lid_open(self, x: float) -> None:
        lids, half = self.m.lids, self.m.loader.geo.half_at(x)
        if half and (not lids.is_open(half) or lids.want[half] != "open"):
            raise Refused(f"the {half} lid is not open")

    def loader_xy(self, x: float, y: float) -> None:
        """Rules 5, 11 and 12."""
        self.motion()
        lo = self._located()
        g, (x0, y0, z) = lo.geo, lo.here
        if lo.z.busy:
            raise Refused("the loader is moving up or down")
        if abs(lo.tilt.pos) > 1.0:
            raise Refused("the cup must be upright on the way")
        if z < g.travel_z - 0.5:
            self._low_way(g, x0, y0, z, x, y)
        held = self.m.store["held"] or {}
        if held.get("wet"):
            self._wet_way(g, x0, y0, x, y)
        if held.get("kind") == "jug" and max(x0, x) > g.jug_x + 1 and z < g.jug_z:
            raise Refused("the jug must stay high above the drip shield")
        if x > g.zone_x or x0 > g.zone_x:
            if x > g.zone_x and not self.m.drum.at_load:
                raise Refused("the drum is not in the loading position")
            lo_y, hi_y = g.zone_y
            if not lo_y - 0.5 <= y0 <= hi_y + 0.5 or not lo_y - 0.5 <= y <= hi_y + 0.5:
                raise Refused("the cook head may only be approached straight from the left")

    def _wet_way(self, g, x0, y0, x, y) -> None:
        """A basket that was in the water must not drip into the jug."""
        a, b = g.wet_x
        if min(x0, x) < b - 0.5 and max(x0, x) > a + 0.5 and max(abs(y0 - g.wet_y), abs(y - g.wet_y)) > 1.0:
            raise Refused("a wet basket would drip into the jug on this way")
        if max(x0, x) >= b and abs(y - y0) > 1.0 and not (g.change_x[0] <= min(x0, x) and max(x0, x) <= g.change_x[1]) \
                and min(y0, y) < g.zone_y[0] - 0.5:
            raise Refused("a wet basket may go to the back only above the drip shield")

    def _low_way(self, g, x0, y0, z, x, y) -> None:
        """Sideways below the travel height."""
        if max(x0, x) <= g.rack_x_max:
            if z < g.hover_z - 0.5:
                raise Refused("too low to move sideways")
            self._lid_open(x0)
            self._lid_open(x)
            return
        p = g.place_at(x0, y0)
        if p is not None and p.back_y is not None and abs(x - p.x) < 1.0:
            low, high = min(p.y, p.back_y) - 1, max(p.y, p.back_y) + 1
            if low <= y0 <= high and low <= y <= high and z >= p.pick_z + p.lift - 0.5:
                return                                                 # the jug on its way out from below the nozzles
        raise Refused("too low to move sideways")

    def cup_tilt(self, deg: float) -> None:
        self.motion()
        if abs(deg) <= 1.0:                     # upright is always right
            return
        lo = self._located()
        g, (x, y, z) = lo.geo, lo.here
        if lo.x.busy or lo.y.busy or lo.z.busy:
            raise Refused("the loader is moving")
        if abs(x - g.pour_x) < 1.5 and abs(y - g.pour_y) < 1.5 and abs(z - g.pour_z) < 1.5:
            if not self.m.drum.at_load:
                raise Refused("the drum is not in the loading position")
            return
        p = g.place_at(x, y)
        drain = lo.drain
        if p is not None and p.area == "bath" and deg <= drain["tilt_deg"] + 1 and z >= p.pick_z + drain["lift_mm"] - 1:
            return                                                     # shaking off the water above the bath
        if self.m.store["held"]:
            raise Refused("a cup may only be tipped above the drum")
        if z < g.travel_z - 1:
            raise Refused("too low to turn the tool")

    def tool_open(self) -> None:
        self.motion()
        held = self.m.store["held"]
        if held and held["phase"] not in ("picking", "placing"):
            raise Refused("there is a cup in the tool")

    def homing(self) -> None:
        self.motion()
        if self.m.drum.tilting:
            raise Refused("the drum is moving")

    # --- drum -----------------------------------------------------------------------------------------

    def _loader_outside(self) -> None:
        """Rule 11."""
        x = self.m.loader.x
        if self.m.loader.inside:
            if not x.known:
                raise StopFault("POSITION_UNKNOWN", axis=x.label)
            if not x.fresh:
                raise StopFault("DRIVE_SILENT", axis=x.label)
            raise Refused("the loader is above the cook head")

    def drum_tilt(self, deg: float) -> None:
        """Rules 2 and 11."""
        self.motion()
        self._loader_outside()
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
        self._loader_outside()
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
        if self.m.overheat.active:                                # the only time an empty drum may be heated, see overheat.py
            self.flap()
            if not self.io.get("door_closed") or not self.io.get("pump_door_closed") or self.m.mode != "overheat":
                raise Refused("a door is open")
        elif not self.m.content.heatable or self.m.content.grams < 150:
            raise Refused("there is no food in the drum")
        if not d.turning:
            raise Refused("the drum is not turning")
        a = d.angle
        if a is None or abs(a - d.cook) > 6 or d.too_low:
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

    def drum_shut(self) -> bool:
        a = self.m.drum.angle
        return a is not None and a >= SPILL_DEG and self.m.drum.tilting >= 0

    def _drum_shut(self) -> None:
        if not self.drum_shut():
            raise Refused("the drum is not upright")

    def trough(self) -> None:
        """Rules 2 and 6."""
        self.motion()
        self.flap()
        if self.io.on("water") or self.m.wash.running_by_itself:
            raise Refused("water is running")
        self._drum_shut()

    def wheel(self) -> None:
        """Rule 6. Below a trough under the funnel the wheel may turn at any time."""
        self.motion()
        self.flap()
        if self.m.trough.place != "wash":
            self._drum_shut()

    def pump(self, back: bool = False) -> None:
        """back: towards the container, for that no jug is needed."""
        self.motion()
        if not self.io.get("pump_door_closed"):
            raise Refused("the door in front of the pumps is open")
        if back:
            return
        jug = self.m.jug
        if jug.reading is None and not jug.held:
            w = self.io.sensors["jug"].value
            if w is not None and not w.ok:
                raise StopFault("SCALE_BROKEN", scale="jug scale")
            raise StopFault("DEVICE_LOST", device="jug scale")      # it does not answer: that is not the same
        if not jug.standing:
            raise Refused("the jug does not stand on its scale")
