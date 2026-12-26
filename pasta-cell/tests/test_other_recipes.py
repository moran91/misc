"""A recipe file with other loads, dishes and ingredients than config/recipes.demo.yaml."""

import random
import re
import subprocess
import sys

import pytest
import yaml

from pasta_cell import config
from pasta_cell.sim import soak
from pasta_cell.sim.live import Live
from pasta_cell.sim.operator import Person
from pasta_cell.sim.rig import Rig

RECIPES = """
version: 2
liquids: [cream, tomato, spice, brine]
loads:
  spirals:  {cup: basket, label: Spirals, net_g: 260, tol_g: 14, contents_g: {spirals: 260}, dip_s: 90, dip_max_s: 180, strokes: 1, cold_class: pasta}
  pockets:  {cup: basket, label: Pockets, net_g: 210, tol_g: 12, contents_g: {pockets: 190, leeks: 20}, dip_s: 300, dip_max_s: 380, strokes: 3, cold_class: filled}
  stew:     {cup: pan, label: Bean stew, net_g: 180, tol_g: 12, contents_g: {beans: 150, onions: 30}, cold_class: extras}
  crumbs:   {cup: small, label: Hard cheese, net_g: 25, tol_g: 4, contents_g: {hard_cheese: 25}, cold_class: small}
dishes:
  bean_bowl:
    label: Spirals with beans
    basket: spirals
    extras: stew
    finish: crumbs
    jug_g: {tomato: 180, spice: 12, brine: 5}
    cook: {sauce_c: 90, sauce_hold_s: 20, power: high, mix_s: 30}
    allergens: [gluten, milk]
  pocket_bowl:
    label: Pockets in cream
    basket: pockets
    finish: crumbs
    jug_g: {cream: 190, spice: 14, brine: 5}
    cook: {sauce_c: 90, sauce_hold_s: 5, power: medium, mix_s: 30, gentle: true}
    allergens: [gluten, milk, egg]
"""


@pytest.fixture
def recipes(tmp_path):
    def write(change=lambda r: None):
        r = yaml.safe_load(RECIPES)
        change(r)
        path = tmp_path / "other.yaml"
        path.write_text(yaml.safe_dump(r), encoding="utf-8")
        return str(path)
    return write


def cook(path, dishes, seed=3):
    with Rig(seed=seed, cfg=config.load(recipes=path)) as rig:
        rig.person = Person(rig, random.Random(seed))
        rig.fill_everything()
        rig.machine.content.set_clean()
        assert rig.run(1500, lambda: rig.machine.mode == "ready")
        for d in dishes:
            rig.press("order", dish=d)
        rig.run(3000, lambda: all(o["s"] in ("served", "failed") for o in rig.machine.orders.all()) and rig.machine.line.dish is None)
        rig.check_records()
        return [d for _, d, _ in rig.monitor.served], rig.monitor.found, rig.person.alarms[1:], [r for r in rig.machine.records.read_all() if "event" not in r]


def test_two_dishes_of_another_file_from_order_to_bowl(recipes):
    served, found, alarms, records = cook(recipes(), ["bean_bowl", "pocket_bowl"])
    assert len(served) == 2 and found == [] and alarms == []
    assert [r["result"] for r in records] == ["ready", "ready"] and all(r["temp_final_c"] >= 78 for r in records)


def test_the_page_and_the_long_run_take_the_file(recipes):
    path = recipes()
    live = Live(person=True, seed=2, cfg=config.load(recipes=path))
    try:
        assert {m["id"] for m in live.rig.machine.snapshot()["menu"]} == {"bean_bowl", "pocket_bowl"}
    finally:
        live.rig.close()
    r = soak.run(4, 3, recipes=path)
    assert r["served"] == 3 and r["finished"] and r["violations"] == []


@pytest.mark.parametrize("command", [["-m", "pasta_cell", "--recipes", "{}", "check"], ["-m", "pasta_cell.sim.soak", "--runs", "1", "--dishes", "1", "--jobs", "1", "--recipes", "{}"]])
def test_from_the_command_line(recipes, command):
    path = recipes()
    p = subprocess.run([sys.executable, *(c.format(path) for c in command)], capture_output=True, text=True, timeout=200, cwd=config.DEFAULT_DIR.parent)
    assert p.returncode == 0, p.stdout + p.stderr


def test_the_monitor_is_strict_where_the_file_says_nothing(recipes):
    """Without `strokes` the machine leaves the basket alone. The check of the file says so, and the monitor reports the dish."""
    path = recipes(lambda r: r["loads"]["pockets"].pop("strokes"))
    assert any("pockets" in w and "strokes" in w for w in config.load(recipes=path).warnings)
    served, found, _, _ = cook(path, ["pocket_bowl"])
    assert any(rule == "3" and "up and down only 0 times" in text for _, rule, text in found)


def test_the_most_used_loads_come_first(recipes):
    def many(r):
        for i in range(14):                                                # more kinds of pasta than places
            r["loads"][f"kind_{i}"] = {**r["loads"]["spirals"], "label": f"Kind {i}"}
            r["dishes"][f"dish_{i}"] = {**r["dishes"]["pocket_bowl"], "basket": f"kind_{i}", "label": f"Dish {i}"}
        r["loads"]["never"] = {**r["loads"]["crumbs"], "label": "Nobody needs it"}
        r["dishes"]["again"] = {**r["dishes"]["bean_bowl"], "label": "Again"}
    with Rig(seed=1, cfg=config.load(recipes=recipes(many))) as rig:
        cups = rig.default_cups()
        big = [t for s, t in cups.items() if not s.endswith(("F1", "F2"))]
        assert len(big) == len(set(big)) == 12 and big[:2] == ["spirals", "stew"] and "never" not in cups.values()


def test_only_big_cups(recipes):
    """A file whose dishes need no small cup leaves these places empty."""
    def big_only(r):
        r["loads"]["crumbs"].update(cup="pan", net_g=60, tol_g=6, contents_g={"hard_cheese": 60})
    with Rig(seed=1, cfg=config.load(recipes=recipes(big_only))) as rig:
        assert rig.usual_cups(False, 12) == [] and set(rig.default_cups().values()) == {"spirals", "pockets", "stew", "crumbs"}


@pytest.mark.parametrize("change,text", [
    (lambda r: r["loads"]["stew"].pop("contents_g"), "stew: contents_g"),
    (lambda r: r["loads"]["stew"].pop("label"), "stew: label"),
    (lambda r: r["loads"]["stew"].pop("cold_class"), "stew: cold_class"),
    (lambda r: (r["liquids"].append("pesto"), r["dishes"]["bean_bowl"]["jug_g"].update(pesto=20)), "pesto"),
])
def test_a_mistake_in_the_file_is_named(recipes, change, text):
    with pytest.raises(config.ConfigError, match=re.escape(text)):
        config.load(recipes=recipes(change))


def test_contents_that_do_not_add_up_are_mentioned(recipes):
    path = recipes(lambda r: r["loads"]["stew"]["contents_g"].update(beans=100))
    assert any("stew" in w and "130" in w for w in config.load(recipes=path).warnings)
