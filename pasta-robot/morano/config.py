"""Turns the chef's recipes (tsp, tbsp, cup, g) into grams per machine channel."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Dose:
    channel: str      # P1..P7 or S1..S7
    grams: float      # grams of what the channel holds (brine, not salt)
    ingredient: str   # what the recipe calls it


@dataclass(frozen=True)
class Recipe:
    key: str
    name: str
    name_he: str
    pasta: str
    sauce: tuple[Dose, ...]
    finish: tuple[Dose, ...]
    garnish: str = ""
    assumed: tuple[str, ...] = ()   # ingredients whose amount is a guess

    @property
    def channels(self) -> set[str]:
        return {d.channel for d in self.sauce + self.finish}


# Paid extras from "תוספות בתשלום" that the machine can add by itself.
EXTRAS = {
    "extra_mozzarella": ("finish", "mozzarella", "50 g"),
    "chestnuts": ("sauce", "chestnuts", "0.25 cup"),
}


@dataclass
class Config:
    machine: dict
    recipes: dict[str, Recipe] = field(default_factory=dict)

    def __post_init__(self):
        self.channel_of = {p["fluid"]: k for k, p in self.machine["pumps"].items()}
        self.channel_of |= {a["solid"]: k for k, a in self.machine["augers"].items()}

    def grams(self, ingredient: str, amount: str) -> float:
        m = re.fullmatch(r"\s*([\d./]+)\s*(g|tsp|tbsp|cup)\s*\??\s*", amount)
        if not m:
            raise ValueError(f"{ingredient}: cannot read amount {amount!r}")
        n, unit = float(Fraction(m[1])), m[2]
        if unit == "g":
            return n
        table = self.machine["grams"]
        for known, factor in ((unit, 1), *{"tbsp": (("tsp", 3),), "tsp": (("tbsp", 1 / 3),)}.get(unit, ())):
            if f"{ingredient}_{known}" in table:
                return n * factor * table[f"{ingredient}_{known}"]
        raise ValueError(f"{ingredient}: no weight for one {unit} in machine.toml [grams]")

    def dose(self, ingredient: str, amount: str) -> Dose:
        g = self.grams(ingredient, amount)
        for liquid, s in self.machine["solutions"].items():
            if s["of"] == ingredient:
                return Dose(self.channel_of[liquid], g / s["strength"], ingredient)
        if ingredient not in self.channel_of:
            raise ValueError(f"no pump or auger holds {ingredient!r}")
        return Dose(self.channel_of[ingredient], g, ingredient)

    def with_changes(self, r: Recipe, extras=(), without=()) -> Recipe:
        """Applies paid extras and 'no mushrooms' style requests to one order."""
        parts = {"sauce": list(r.sauce), "finish": list(r.finish)}
        known = {d.ingredient for d in r.sauce + r.finish}
        for w in without:
            if w not in known:
                raise ValueError(f"{r.name} has no {w}")
            for k in parts:
                parts[k] = [d for d in parts[k] if d.ingredient != w]
        for e in extras:
            if e not in EXTRAS:
                raise ValueError(f"unknown extra {e!r}")
            where, ing, amount = EXTRAS[e]
            add = self.dose(ing, amount)
            for i, d in enumerate(parts[where]):
                if d.channel == add.channel:
                    parts[where][i] = Dose(d.channel, d.grams + add.grams, ing)
                    break
            else:
                parts[where].append(add)
        return Recipe(r.key, r.name, r.name_he, r.pasta, tuple(parts["sauce"]), tuple(parts["finish"]),
                      r.garnish, r.assumed)


def load(machine: Path = HERE / "machine.toml", recipes: Path = HERE / "recipes.toml") -> Config:
    cfg = Config(tomllib.loads(machine.read_text("utf8")))
    for key, r in tomllib.loads(recipes.read_text("utf8")).items():
        if r["pasta"] not in cfg.machine["pasta"]:
            raise ValueError(f"{key}: unknown pasta {r['pasta']!r}")
        doses = {part: tuple(cfg.dose(i, a) for i, a in r[part].items()) for part in ("sauce", "finish")}
        assumed = tuple(i for part in ("sauce", "finish") for i, a in r[part].items() if a.strip().endswith("?"))
        cfg.recipes[key] = Recipe(key, r["name"], r["name_he"], r["pasta"], doses["sauce"], doses["finish"],
                                  r.get("garnish", ""), assumed)
    return cfg
