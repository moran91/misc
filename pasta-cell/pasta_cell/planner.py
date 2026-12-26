"""Safe paths for the loader. Pure geometry, no hardware, so that it can be tested with thousands of random paths.

World coordinates in mm of the tool point (paddle axis). From left to right:
    rack      x <= rack_x_max   cup places under two half lids. Sideways at hover height, but only between places whose
                                lids are open; otherwise at travel height
    passage   up to zone_x      water bath and dosing place. Sideways at travel height
    zone      x > zone_x        cook head. Entered only from the gate, straight along X, at travel height, with the drum
                                at LOAD (rule 11)

A basket that was in the water drips. Between wet_x[0] and wet_x[1] it stays at wet_y, away from the jug; to the cook head
it changes its Y at the gate (above the drip shield), to the used baskets only at their own X.
"""

from dataclasses import dataclass

STILL_MM = 3.0        # rule 5 allows this much sideways movement below the free height


@dataclass(frozen=True)
class Place:
    """Somewhere a cup can stand."""

    name: str
    area: str                       # rack, bath, jug or used
    x: float
    y: float
    pick_z: float                   # tool height at which a cup is taken or let go
    free_z: float                   # from here upwards the tool, with a cup in it, may move sideways
    slot_type: str | None = None    # rack: which kinds of cups belong here (control.yaml, cups)
    lid: str | None = None
    lift: float = 0.0               # a cup leaves this place by lifting it so far ...
    back_y: float | None = None     # ... then moving to this Y, then up. None: straight up
    shut: str | None = None         # this lid has to be closed while the tool is low here


@dataclass(frozen=True)
class Geometry:
    hover_z: float
    travel_z: float
    rack_x_max: float
    zone_x: float
    zone_y: tuple
    gate_x: float
    pour_x: float
    pour_y: float
    pour_z: float
    places: dict
    lids: dict                      # name -> (x0, x1) of the half it covers
    lid_z: float                    # the tool must be above this while a lid below it moves or is not open
    tool_left: float
    tool_right: float
    wet_y: float = 440.0
    wet_x: tuple = (1055.0, 1285.0)
    change_x: tuple = (1300.0, 1400.0)
    jug_x: float = 1211.0           # to the right of this the jug is carried at jug_z or higher
    jug_z: float = 1490.0

    @classmethod
    def from_config(cls, cfg) -> "Geometry":
        m, lo = cfg.machine, cfg.control["loader"]
        rack, bath, jug, pour, zone = m["rack"], m["bath"], m["jug"], m["pour"], m["cook_zone"]
        hover = rack["hover_z"] + lo["hover_margin_mm"]
        lid_of = {c: name for name, lid in m["lids"].items() if isinstance(lid, dict) for c in lid["columns"]}
        places = {}
        for i, x in enumerate(rack["columns_x"]):
            col = chr(ord("A") + i)
            for row, y in rack["rows_y"].items():
                name = f"{col}-{row}"
                places[name] = Place(name, "rack", float(x), float(y), rack["pick_z"], hover, rack["slot_types"][row],
                                     lid_of[col])
        for name, p in bath["places"].items():
            places[name] = Place(name, "bath", float(p["x"]), float(p["y"]), bath["pick_z"], bath["free_z"])
        places["J"] = Place("J", "jug", float(jug["x"]), float(jug["y"]), jug["pick_z"], rack["travel_z"],
                            lift=jug["leave"]["lift_mm"], back_y=float(jug["leave"]["back_to_y"]))
        u, wet = m["used_baskets"], bath["wet_way"]
        places["E"] = Place("E", "used", float(u["x"]), float(u["y"]), float(u["first_z"]), float(u["free_z"]), shut=u["lid"])
        lids = {n: tuple(lid["x"]) for n, lid in m["lids"].items() if isinstance(lid, dict)}
        return cls(hover, rack["travel_z"], lo["rack_x_max"], zone["x_min"], tuple(zone["y"]), zone["x_min"] - lo["gate_mm"],
                   pour["x"], pour["y"], pour["z"], places, lids, m["lids"]["safe_z"], *lo["tool_mm"], float(wet["y"]),
                   tuple(wet["keep_x"]), tuple(wet["change_x"]), jug["carry"]["x_min"], jug["carry"]["z"])

    @property
    def slots(self) -> list[str]:
        return [n for n, p in self.places.items() if p.area == "rack"]

    def place_at(self, x: float, y: float, tol: float = 1.0) -> Place | None:
        for p in self.places.values():
            if abs(x - p.x) < tol and (abs(y - p.y) < tol or p.back_y is not None and abs(y - p.back_y) < tol):
                return p
        return None

    def half_at(self, x: float) -> str | None:
        """The lid above which the tool point stands."""
        if x > self.rack_x_max:
            return None
        return min(self.lids, key=lambda n: abs(x - sum(self.lids[n]) / 2))

    def clear_of(self, lid: str, x: float) -> bool:
        """No part of the tool is above this half of the rack."""
        x0, x1 = self.lids[lid]
        return x + self.tool_right < x0 or x - self.tool_left > x1


def _wet_way(g: Geometry, x: float, y: float, tx: float, ty: float) -> list[tuple]:
    """Corners on the way of a dripping basket outside the cook-head zone; (x, y) and (tx, ty) are both outside it."""
    a, b = g.wet_x
    if max(x, tx) <= a or min(x, tx) >= b:
        return [(tx, ty)]
    way = []
    if x >= b:
        way += [(g.gate_x, y), (g.gate_x, g.wet_y)]
    else:
        way.append((x, g.wet_y))
    end = g.gate_x if tx >= b else tx
    return way + [(end, g.wet_y), (end, ty), (tx, ty)]


def plan(g: Geometry, here: tuple, there: tuple, low=lambda x0, x1: False, wet: bool = False) -> list[tuple]:
    """Steps ("z", z) and ("xy", x, y) that lead from here to there without hitting anything.
    low(x0, x1): may the loader move from x0 to x1 above the rack at hover height, because the lids there are open?
    wet: a basket that was in the water hangs in the tool."""
    x, y, z = here
    tx, ty, tz = there
    steps: list[tuple] = []
    if abs(x - tx) <= 0.5 and abs(y - ty) <= 0.5:
        return [("z", tz)] if abs(z - tz) > 0.05 else []

    in_rack = x <= g.rack_x_max and tx <= g.rack_x_max and low(x, tx)
    need = g.hover_z if in_rack else g.travel_z
    if z < need - 0.05:
        steps.append(("z", need))
        z = need
    inside, into = x > g.zone_x, tx > g.zone_x
    if inside and not into:
        steps.append(("xy", g.gate_x, y))                       # straight out first
        x = g.gate_x
    corners = []
    if into and not inside:
        corners.append((g.gate_x, ty))
    elif not into:
        corners.append((tx, ty))
    corners = _wet_way(g, x, y, *corners[0]) if corners and wet else corners
    if into:
        corners.append((tx, ty))
    for cx, cy in corners:
        if abs(x - cx) > 0.5 or abs(y - cy) > 0.5:
            steps.append(("xy", cx, cy))
            x, y = cx, cy
    if abs(z - tz) > 0.05:
        steps.append(("z", tz))
    return steps


def seconds(distance: float, v: float, a: float) -> float:
    """How long one axis needs for a way."""
    d = abs(distance)
    return d / v + v / a if d > v * v / a else 2 * (d / a) ** 0.5
