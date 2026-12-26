"""Reads and checks the configuration files."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .devices import RegMap

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "config"
AXES = ("x", "y", "z", "tilt", "wheel")


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    machine: dict
    control: dict
    recipes: dict
    messages: dict
    maps: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def liquids(self) -> list[str]:
        return list(self.machine["pumps"])

    def unverified_maps(self) -> list[str]:
        used = {d["map"] for d in self.control["devices"].values()} | set(self.control["devices"]["axes"]["per_axis"].values())
        return sorted(m for m in used if not self.maps[m].verified)


def _yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"{path} is missing") from None
    except yaml.YAMLError as e:
        raise ConfigError(f"{path} cannot be read: {e}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path} is empty")
    return data


def load(directory=DEFAULT_DIR, recipes=None, overrides: dict | None = None) -> Config:
    """overrides: {"machine": {...}, "control": {...}} merged on top (used by the tests)."""
    d = Path(directory)
    cfg = Config(_yaml(d / "machine.yaml"), _yaml(d / "control.yaml"),
                 _yaml(Path(recipes) if recipes else d / "recipes.demo.yaml"), _yaml(d / "messages.yaml"))
    for part, extra in (overrides or {}).items():
        _merge(getattr(cfg, part), extra)
    for f in sorted((d / "devices").glob("*.yaml")):
        cfg.maps[f.stem] = RegMap.load(f)
    problems = check(cfg)
    if problems:
        raise ConfigError("configuration is wrong:\n  - " + "\n  - ".join(problems))
    return cfg


def _merge(base: dict, extra: dict) -> None:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v


def check(cfg: Config) -> list[str]:
    """Everything that would make the machine misbehave later is refused here, before anything moves."""
    bad: list[str] = []
    m, c = cfg.machine, cfg.control

    def need(cond, text):
        if not cond:
            bad.append(text)

    for a in AXES:
        need(a in m["axes"], f"machine.yaml: axis {a} is missing")
    if bad:
        return bad
    ax, rack, pour, drum, safety = m["axes"], m["rack"], m["pour"], m["drum"], m["safety"]

    def inside(axis, world, what):
        a = ax[axis]
        v = world - a["world_offset"]
        need(a["min"] <= v <= a["max"], f"machine.yaml: {what} ({world}) is outside the travel of axis {axis}")

    for x in rack["columns_x"]:
        inside("x", x, "cup column")
    for y in rack["rows_y"].values():
        inside("y", y, "cup row")
    for k in ("pick_z", "hover_z", "travel_z"):
        inside("z", rack[k], k)
    for k in "xyz":
        inside(k, pour[k], f"pour position {k}")
    need(rack["pick_z"] < rack["hover_z"] < rack["travel_z"], "machine.yaml: pick_z < hover_z < travel_z is required")
    need(pour["z"] <= rack["travel_z"], "machine.yaml: pour z must not be above travel_z")
    bath, jug, lids = m["bath"], m["jug"], {n: v for n, v in m["lids"].items() if isinstance(v, dict)}
    need(1 <= len(bath["places"]) <= 6, "machine.yaml: the bath needs 1 to 6 basket places")
    for n, pl in bath["places"].items():
        inside("x", pl["x"], f"bath place {n}")
        inside("y", pl["y"], f"bath place {n}")
    for v in (bath["pick_z"], bath["pick_z"] + bath["drain"]["lift_mm"], bath["free_z"], jug["pick_z"]):
        inside("z", v, "bath or jug height")
    need(bath["pick_z"] < bath["free_z"] <= rack["travel_z"], "machine.yaml: bath pick_z < free_z <= travel_z is required")
    need(90 <= bath["min_c"] < c["bath"]["start_c"] < bath["set_c"] <= 99, "bath: 90 <= min_c < start_c < set_c <= 99 is required")
    inside("x", jug["x"], "jug")
    inside("y", jug["y"], "jug")
    inside("y", jug["leave"]["back_to_y"], "jug way out")
    need(0 < jug["max_age_min"] <= 120, "machine.yaml: a jug must not be used for more than 120 min")
    need(sorted(x for v in lids.values() for x in v["columns"]) == [chr(65 + i) for i in range(len(rack["columns_x"]))],
         "machine.yaml: every cup column needs exactly one lid")
    need(set(lids) == {"left", "right"}, "machine.yaml: the lids must be called left and right")
    need(rack["hover_z"] < m["lids"]["safe_z"] < rack["travel_z"], "machine.yaml: hover_z < lids safe_z < travel_z is required")
    need(0 < m["lids"]["max_open_s"] <= 60, "machine.yaml: lids max_open_s above 60 is not allowed")
    need(set(rack["slot_types"]) == set(rack["rows_y"]) and set(rack["slot_types"].values()) <= {"big", "small"},
         "machine.yaml: every row needs the slot type big or small")
    need(ax["tilt"]["min"] <= 0 and pour["tilt_deg"] + pour["shake_deg"] <= ax["tilt"]["max"],
         "machine.yaml: pouring with shaking goes beyond the tilt axis")
    zone = m["cook_zone"]["x_min"]
    others = [pl["x"] for pl in bath["places"].values()] + [jug["x"]]
    used, wet = m["used_baskets"], bath["wet_way"]
    others.append(used["x"])
    inside("x", used["x"], "place for used baskets")
    inside("y", used["y"], "place for used baskets")
    inside("z", used["first_z"], "place for used baskets")
    top = used["first_z"] + (used["max"] - 1) * used["step_mm"]
    need(1 <= used["ask_at"] <= used["max"] and 1 <= used["full_counts"] and 0 < used["step_mm"], "machine.yaml: used_baskets makes no sense")
    need(top < used["free_z"] <= rack["travel_z"], "machine.yaml: used_baskets: highest basket < free_z <= travel_z is required")
    need(used["lid"] in lids, "machine.yaml: used_baskets needs the name of a lid")
    gate = zone - c["loader"]["gate_mm"]
    need(used["x"] <= wet["keep_x"][0] < wet["keep_x"][1] <= wet["change_x"][0] <= gate <= wet["change_x"][1],
         "machine.yaml: used baskets, wet_way keep_x, change_x must follow each other, with the gate before the cook head inside change_x")
    need(all(pl["y"] == wet["y"] for pl in bath["places"].values()), "machine.yaml: wet_way y must be the Y of the bath places")
    need(jug["carry"]["z"] <= min(rack["travel_z"], pour["z"]), "machine.yaml: jug carry z must not be above travel_z or pour z")
    need(0 < bath["strokes"]["lift_mm"] < bath["free_z"] - bath["pick_z"] and bath["strokes"]["every_s"] >= 20,
         "machine.yaml: bath strokes make no sense")
    need(max(rack["columns_x"]) <= c["loader"]["rack_x_max"] < min(others) and max(others) < zone - c["loader"]["gate_mm"]
         and zone < pour["x"], "rack, bath and jug, cook-head zone and pour position must follow each other from left to right")
    need(m["cook_zone"]["y"][0] <= pour["y"] <= m["cook_zone"]["y"][1], "machine.yaml: pour y must be inside cook_zone y")
    need(drum["load_deg"] > 10 and drum["cook_deg"] > 10 > 0 > drum["pour_deg"], "machine.yaml: drum angles make no sense")
    need(1 <= drum["tol_deg"] <= 5, "machine.yaml: drum tol_deg must be 1 to 5")
    need(m["safety"]["heat_min_deg"] >= 25 and drum["cook_deg"] - drum["tol_deg"] >= m["safety"]["heat_min_deg"],
         "machine.yaml: cook_deg minus tol_deg must not be below heat_min_deg, and that not below 25")
    need(safety["serve_min_c"] >= 78, "machine.yaml: serve_min_c below 78 is not allowed")
    need(rack["max_product_c"] <= 5, "machine.yaml: max_product_c above 5 is not allowed")
    need(0 < rack["max_age_min"] <= 180 and 0 < rack["max_age_open_min"] <= 40,
         "machine.yaml: max_age_min above 180 or max_age_open_min above 40 is not allowed")
    for k, v in rack["max_open_s_total"].items():
        for air in ("cold", "warm"):
            t, s = [p[0] for p in v[air]], [p[1] for p in v[air]]
            need(t[0] == 0 and t == sorted(set(t)) and s == sorted(s, reverse=True) and 100 <= s[0] <= 600 and s[-1] >= 0,
                 f"machine.yaml: max_open_s_total {k} {air}: minutes must rise from 0, seconds must not rise and begin with 100 to 600")
        need(all(limit_at(v["warm"], m) <= limit_at(v["cold"], m) for m in range(0, 181, 5)), f"machine.yaml: max_open_s_total {k}: warm must not allow more than cold")
    need(rack["air_cold_c"] <= 1.0, "machine.yaml: air_cold_c above 1 has not been tested")
    need(rack["air_cold_c"] < rack["air_hot_c"] <= 2.0 and 0 < rack["hot_max_min"] <= 18 and 0 < rack["hot_max_c_min"] <= 80,
         "machine.yaml: air_hot_c above 2, hot_max_min above 18 or hot_max_c_min above 80 has not been tested")
    pr = drum["pour"]
    need(0 <= pr["pause_s"] <= 10 and 0 < pr["spin_s"] <= 30 and c["cook_head"]["rpm_min"] <= pr["rpm"] <= c["cook_head"]["rpm_max"],
         "machine.yaml: drum pour program makes no sense")
    need(0 <= pr["repeats"] <= 3 and 0 <= pour["jug_hold_s"] <= 20, "machine.yaml: drum pour repeats or jug_hold_s is not possible")
    need(5 <= pour["jug_deg_s"] <= ax["tilt"]["v"], "machine.yaml: jug_deg_s must be 5 up to the speed of the tilt axis")
    for n, p in m["pumps"].items():
        need(0 < p["slow_below_g"] <= 40 and 0 <= p.get("jug_rest_g", 0) <= 60, f"machine.yaml: pump {n}: slow_below_g or jug_rest_g is not possible")
        gear = p.get("gear", 1)
        need(1 <= gear <= 50 and p["rpm"] * gear <= 1500, f"machine.yaml: pump {n}: gear or speed of the motor is not possible")
        need(0 < p["slow_rpm"] <= p["rpm"], f"machine.yaml: pump {n}: slow_rpm must be below rpm")
        need(0 < p["warm_hose_g"] * 1.15 < p["hose_g"], f"machine.yaml: pump {n}: hose_g must be more than warm_hose_g")
    need(all(isinstance(v, bool) for v in m["kitchen_tests"].values()), "machine.yaml: kitchen_tests are true or false")
    need(safety["empty_heat_max_s"] <= 15 and safety["still_heat_max_s"] <= 3, "machine.yaml: heat limits are too long")
    need(m["wash"]["cycles"] >= 2, "machine.yaml: at least 2 wash cycles")
    need(set(m["pumps"]) >= set(cfg.recipes["liquids"]), "recipes use a liquid that has no pump")
    need(m["wheel"]["stations"] * m["wheel"]["station_deg"] == 360, "machine.yaml: wheel stations do not fill the circle")
    for name, b in m["buses"].items():
        need(b.get("baud") in (9600, 19200, 38400, 57600, 115200), f"machine.yaml: bus {name} has an odd baud rate")

    addresses = {}
    for a in AXES:
        addresses.setdefault((ax[a]["bus"], ax[a]["addr"]), []).append(a)
    for p, v in m["pumps"].items():
        addresses.setdefault((c["devices"]["pumps"]["bus"], v["addr"]), []).append(p)
    for n, dv in c["devices"].items():
        need(dv["map"] in cfg.maps, f"control.yaml: no register map {dv['map']!r}")
        if "addr" in dv:
            addresses.setdefault((dv["bus"], dv["addr"]), []).append(n)
    for a, name in c["devices"]["axes"]["per_axis"].items():
        need(a in AXES and name in cfg.maps, f"control.yaml: per_axis {a}: {name} is not possible")
    wm = c["water_meter"]
    need(wm["source"] in ("counter", "input"), "control.yaml: water_meter source must be counter or input")
    need(wm["source"] != "input" or wm["pulses_per_l"] <= 25, "control.yaml: this water meter is too fast for a digital "
         "input, it needs the counter module")
    if wm["source"] == "input":
        addresses = {k: [n for n in v if n != "counter"] for k, v in addresses.items()}
    for (bus, addr), names in addresses.items():
        need(bus in m["buses"], f"unknown bus {bus}")
        need(len(names) <= 1, f"bus {bus}: address {addr} is used by {', '.join(names)}")

    for part in ("relays", "inputs"):
        used = {}
        for n, w in c[part].items():
            if w is not None:
                used.setdefault(tuple(w), []).append(n)
        for w, names in used.items():
            need(len(names) == 1, f"control.yaml: {part} {w} is used by {', '.join(names)}")
    h = c["hold_to_run"]
    need(c["wheel_supply"] in ("shared", "separate") and c["drive_logic_supply"] in ("shared", "separate"),
         "control.yaml: wheel_supply and drive_logic_supply must be shared or separate")
    need(h["refresh_s"] * 2 < h["hold_s"] <= 2.5, "control.yaml: hold_s must be more than twice refresh_s and at most 2.5 s")
    if c["inputs"].get("drum_turning") is None:
        cfg.warnings.append("No drum turning sensor: a dead drum motor under heat will not be noticed within 3 s.")
    if c["inputs"].get("heater_on") is None:
        cfg.warnings.append("No current relay on the cooker: a heater that does not switch off is noticed late.")
    for name in ("heat_permit", "motion_permit", "flap_unlock"):
        need(c["relays"].get(name) is not None, f"control.yaml: the relay {name} is required")
    for name in ("safety_ok", "door_closed", "flap_locked", "flap_closed", "thermostat_ok", "pump_door_closed", "bath_high"):
        need(c["inputs"].get(name) is not None, f"control.yaml: the input {name} is required")
    k = c["lens_check"]
    need(200 <= k["water_g"] <= 600, "control.yaml: lens_check water_g must be 200 to 600")
    need(80 <= k["low_c"] < k["high_c"] <= 106 and k["high_c"] - k["low_c"] <= 20, "control.yaml: lens_check low_c and high_c must enclose the boiling point of water")
    need(60 <= k["time_max_s"] <= 180 and 200 <= k["energy_max_kj"] <= 500, "control.yaml: lens_check may heat for 60 to 180 s and 200 to 500 kJ")
    need(30 <= k["answer_max_s"] <= 120 and 0 < k["simmer_w"] <= 2500, "control.yaml: lens_check answer_max_s must be 30 to 120 s, simmer_w at most 2500")
    o, low = c["overheat_test"], cfg.machine["safety"]["heat_min_deg"]
    need(low + 0.9 <= o["deg"] <= low + 3, f"control.yaml: overheat_test deg must be {low + 0.9:g} to {low + 3:g}")
    need(0 < o["time_max_s"] <= 240 and 0 < o["current_max_s"] <= 2, "control.yaml: overheat_test may last 240 s at most, the current must be gone within 2 s")
    need(o["cool_c"] <= 60, "control.yaml: overheat_test cool_c must not be above 60")
    need(0 < c["manual"]["speed_share"] <= 0.1, "control.yaml: manual speed_share must not be more than 0.1")
    need(0.3 <= c["stop"]["brake_s"] <= 0.5, "control.yaml: stop brake_s must be 0.3 to 0.5 s")
    need(c["stop"]["unlock_s"] >= 2.0, "control.yaml: stop unlock_s must not be less than 2 s")
    lines, hoses = c["lines"], sum(p["hose_g"] for p in cfg.machine["pumps"].values())
    need(0 < lines["rinse_every_min"] <= 240 and 0 <= lines["warn_min"] < lines["rinse_every_min"],
         "control.yaml: the hoses must be rinsed at least every 240 min, with a warning before")
    need(1.5 <= lines["rinse_x"] and lines["rinse_x"] * hoses <= lines["jug_full_g"] - 260, "control.yaml: the rinse water of all hoses must fit into the jug")
    need(set(c["dose_s"]) == set(cfg.machine["pumps"]), "control.yaml: dose_s must name the same liquids as the pumps in machine.yaml")
    for side, p in c["loader"]["park"].items():
        half = cfg.machine["lids"][side]["x"]
        need(half[0] <= p["x"] <= half[1], f"control.yaml: the loader must park over the {side} half of the counter")
    _check_recipes(cfg, need)
    return bad


def limit_at(points: list, x: float) -> float:
    """Straight lines between [[x, y], ...]; before the first and after the last point the value stays."""
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * max(0.0, x - x0) / (x1 - x0)
    return points[-1][1]


def _check_recipes(cfg: Config, need) -> None:
    r, vessels = cfg.recipes, cfg.control["vessels"]
    loads = r["loads"]
    limits = cfg.machine["pumps"]
    for name, ld in loads.items():
        need(ld.get("cup") in ("basket", "pan", "small"), f"load {name}: cup must be basket, pan or small")
        need(0 < ld.get("net_g", 0) <= 650 and 0 < ld.get("tol_g", 0) < ld.get("net_g", 0), f"load {name}: weight is not possible")
        inside = ld.get("contents_g")
        need(isinstance(inside, dict) and inside and all(isinstance(g, (int, float)) and g > 0 for g in inside.values()),
             f"load {name}: contents_g must say how many grams of what are in it")
        need(ld.get("label"), f"load {name}: label is missing")
        need(ld.get("cold_class") in cfg.machine["rack"]["max_open_s_total"], f"load {name}: cold_class must be one of the names in max_open_s_total")
        if ld.get("cup") == "basket":
            need(0 < ld.get("dip_s", 0) < ld.get("dip_max_s", 0) <= 900, f"load {name}: 0 < dip_s < dip_max_s is required")
            need(ld.get("dip_max_s", 0) - ld.get("dip_s", 0) >= 60, f"load {name}: at least 60 s between dip_s and dip_max_s")
            n = ld.get("strokes", 0)
            if "strokes" not in ld:
                cfg.warnings.append(f"load {name}: strokes is not stated, so the basket stands still in the bath. Pasta sticks then: usual are 1 "
                                    "for penne and 3 for filled pasta or gnocchi.")
            need(isinstance(n, int) and 0 <= n <= 6 and ld.get("dip_s", 0) >= 40 * (n + 1), f"load {name}: there is no time for so many strokes")
    for name, d in r["dishes"].items():
        need(loads.get(d.get("basket"), {}).get("cup") == "basket", f"dish {name}: {d.get('basket')!r} is not a basket load")
        for part in ("extras", "finish"):
            need(d.get(part) is None or loads.get(d[part], {}).get("cup") in ("pan", "small"),
                 f"dish {name}: {part} {d.get(part)!r} is not a pan or small cup")
        need(bool(d.get("jug_g")), f"dish {name}: needs sauce (jug_g)")
        for liquid, g in (d.get("jug_g") or {}).items():
            need(liquid in r["liquids"] and liquid in limits, f"dish {name}: unknown liquid {liquid!r}")
            need(limits.get(liquid, {}).get("tol_g", 0) < g <= 600, f"dish {name}: {liquid} {g} g is not possible")
        cook = d.get("cook", {})
        need(cfg.machine["safety"]["serve_min_c"] + 3 <= cook.get("sauce_c", 0) <= 95,
             f"dish {name}: sauce_c must be 3 C above the serving limit and not above 95 C")
        need(0 <= cook.get("sauce_hold_s", -1) <= 300, f"dish {name}: sauce_hold_s must be 0 to 300")
        need(cook.get("power") in cfg.control["thermal"]["power_share"], f"dish {name}: unknown power {cook.get('power')!r}")
        need(5 <= cook.get("mix_s", 0) <= 120, f"dish {name}: mix_s must be 5 to 120")
        sauce = sum((d.get("jug_g") or {}).values())
        total = sauce + sum(loads.get(d.get(k), {}).get("net_g", 0) for k in ("basket", "extras", "finish"))
        need(total <= 1000, f"dish {name}: {total} g does not fit into the bowl")
        need(sauce <= 700, f"dish {name}: {sauce} g does not fit into the jug")
    for name, ld in loads.items():
        total = sum(g for g in (ld.get("contents_g") or {}).values() if isinstance(g, (int, float)))
        if abs(total - ld.get("net_g", 0)) > ld.get("tol_g", 0):
            cfg.warnings.append(f"load {name}: the contents add up to {total:g} g, but net_g says {ld.get('net_g')} g.")
    # The loader scale is the only thing that can tell a wrong cup from a right one.
    items = list(loads.items())
    for i, (a, ka) in enumerate(items):
        for b, kb in items[i + 1:]:
            if vessels[ka["cup"]]["place"] == vessels[kb["cup"]]["place"] \
                    and abs(ka["net_g"] - kb["net_g"]) < ka["tol_g"] + kb["tol_g"]:
                cfg.warnings.append(f"{ka['label']} ({ka['net_g']} g) and {kb['label']} ({kb['net_g']} g) weigh "
                                    "nearly the same: a mix-up of these two cups is not always noticed.")
