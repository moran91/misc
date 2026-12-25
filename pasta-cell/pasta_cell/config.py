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
    need(ax["tilt"]["min"] <= 0 and pour["tilt_deg"] + pour["shake_deg"] <= ax["tilt"]["max"],
         "machine.yaml: pouring with shaking goes beyond the tilt axis")
    zone = m["cook_zone"]["x_min"]
    need(max(rack["columns_x"]) <= c["loader"]["rack_x_max"] < zone - c["loader"]["gate_mm"] < zone < pour["x"],
         "rack, waiting place, cook-head zone and pour position must follow each other from left to right")
    need(drum["load_deg"] > 10 and drum["cook_deg"] > 10 > 0 > drum["pour_deg"], "machine.yaml: drum angles make no sense")
    need(1 <= drum["tol_deg"] <= 5, "machine.yaml: drum tol_deg must be 1 to 5")
    need(safety["serve_min_c"] >= 75, "machine.yaml: serve_min_c below 75 is not allowed")
    need(rack["max_product_c"] <= 5, "machine.yaml: max_product_c above 5 is not allowed")
    need(0 < rack["max_age_min"] <= 120, "machine.yaml: max_age_min above 120 is not allowed")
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
    if c["relays"].get("heat_permit") is None:
        cfg.warnings.append("No heat permit relay: the program cannot cut a cooker that does not switch off.")
    if not c.get("tube_sensor"):
        cfg.warnings.append("No tube sensors: a missing small dose (spice, brine, truffle oil) will not be noticed.")
    _check_recipes(cfg, need)
    return bad


def _check_recipes(cfg: Config, need) -> None:
    r = cfg.recipes
    for name, d in r["dishes"].items():
        need(d.get("kit") in r["kits"], f"dish {name}: unknown kit {d.get('kit')!r}")
        need(d.get("finish") is None or d["finish"] in r["finishes"], f"dish {name}: unknown finish {d.get('finish')!r}")
        for part in ("doses_g", "after_heat_g"):
            for liquid, g in (d.get(part) or {}).items():
                need(liquid in r["liquids"], f"dish {name}: unknown liquid {liquid!r}")
                need(0 < g <= 600, f"dish {name}: {liquid} {g} g is not possible")
        cook = d.get("cook", {})
        need(cook.get("target_c", 0) >= cfg.machine["safety"]["serve_min_c"] + 3,
             f"dish {name}: cook target must be at least 3 C above the serving limit")
        need(cook.get("target_c", 0) <= 92, f"dish {name}: cook target above 92 C burns")
        need(cook.get("power") in cfg.control["thermal"]["power_share"], f"dish {name}: unknown power {cook.get('power')!r}")
        need(5 <= d.get("mix_s", 0) <= 120, f"dish {name}: mix_s must be 5 to 120")
        total = r["kits"].get(d.get("kit"), {}).get("net_g", 0) + sum((d.get("doses_g") or {}).values())
        need(total <= 1000, f"dish {name}: {total} g does not fit into the bowl")
    # The wrist scale is the only thing that can tell a wrong cup from a right one.
    for group in ("kits", "finishes"):
        items = list(r[group].items())
        for i, (a, ka) in enumerate(items):
            for b, kb in items[i + 1:]:
                if abs(ka["net_g"] - kb["net_g"]) < ka["tol_g"] + kb["tol_g"]:
                    cfg.warnings.append(f"{ka.get('label', a)} ({ka['net_g']} g) and {kb.get('label', b)} ({kb['net_g']} g) weigh "
                                        "nearly the same: a mix-up of these two cups is not always noticed.")
