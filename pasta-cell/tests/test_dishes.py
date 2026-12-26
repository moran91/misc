"""Whole dishes on the simulated machine, judged by the independent monitor."""

import random

import pytest

from pasta_cell import config
from pasta_cell.sim import ptybus
from pasta_cell.sim.operator import Person
from pasta_cell.sim.rig import Rig

CFG = config.load()
DISHES = list(CFG.recipes["dishes"])


def cook(rig, *dishes):
    rig.person = Person(rig, random.Random(rig.seed))
    rig.fill_everything()
    rig.machine.content.set_clean()
    assert rig.run(1500, lambda: rig.machine.mode == "ready")
    orders = [int(rig.press("order", dish=d)) for d in dishes]
    assert rig.run(900 * len(dishes) + 300, lambda: all(rig.machine.orders.get(o)["s"] in ("served", "failed") for o in orders)
                   and rig.machine.line.dish is None)
    rig.check_records()
    return [rig.machine.orders.get(o)["s"] for o in orders]


@pytest.mark.parametrize("dish", DISHES)
@pytest.mark.parametrize("seed", (1, 2))
def test_dish(dish, seed):
    with Rig(seed=seed) as rig:
        assert cook(rig, dish) == ["served"]
        assert rig.monitor.found == []
        bowl = rig.monitor.served[0][0]
        assert bowl.pour_temp >= 75
        recipe, loads = CFG.recipes["dishes"][dish], CFG.recipes["loads"]
        wanted = sum(recipe["jug_g"].values()) + sum(loads[recipe[p]]["net_g"] for p in ("basket", "extras", "finish") if recipe.get(p))
        b = rig.world.batches[0]
        got = sum(b.added.values()) - b.added.get("bath_water", 0.0)
        assert got == pytest.approx(wanted, rel=0.05)
        assert rig.machine.content.state == "clean"                      # washed afterwards
        r = [x for x in rig.machine.records.read_all() if "event" not in x][0]
        assert r["result"] == "ready" and r["basket"]["dip_s"] >= loads[recipe["basket"]]["dip_s"] - 0.5


@pytest.mark.parametrize("switch", ("cheese_before_pasta", "one_wash_cycle"))
def test_kitchen_switches(switch):
    """Both are off in machine.yaml until the kitchen test. Here only: the program can do it and keeps the rules."""
    with Rig(seed=5, overrides={"machine": {"kitchen_tests": {switch: True}}}) as rig:
        assert cook(rig, "rose", "ragu") == ["served"] * 2
        assert rig.monitor.found == []
        cheese_first = [[c.kind for c in b.cups].index("small") < [c.kind for c in b.cups].index("basket") for b in rig.world.batches[:2]]
        assert cheese_first == [switch == "cheese_before_pasta"] * 2
        assert rig.machine.wash.last["cycles"] == (1 if switch == "one_wash_cycle" else 2)


def test_two_dishes_overlap():
    with Rig(seed=4) as rig:
        assert cook(rig, "rose", "tomato") == ["served"] * 2
        assert rig.monitor.found == []
        steps = {(s["dish"], s["step"]): s for s in rig.machine.timeline}
        assert steps[2, "prepare"]["start"] < steps[1, "pour"]["start"]  # the jug of dish 2 was filled during dish 1


def test_fast_link_gives_the_same_result(monkeypatch):
    """Long runs use a socket pair instead of a pseudo-terminal (PASTA_FAST=1). Nothing else may change."""
    logs = []
    for fast in (False, True):
        monkeypatch.setattr(ptybus, "FAST", fast)
        with Rig(seed=3) as rig:
            for b in rig.buses.values():
                b.noise = ptybus.Noise(lose=0.002, late=0.002, garble=0.002)
            cook(rig, "gnocchi_rose")
            logs.append((list(rig.machine.events), {n: b.frames for n, b in rig.buses.items()}, rig.world.x.pos))
    assert logs[0] == logs[1]
