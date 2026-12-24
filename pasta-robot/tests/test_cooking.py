"""One order at a time: is it the right dish, hot, cooked and in a bowl?"""
import pytest
from helpers import DT, Laggy, build, run
from morano import config
from morano.controller import Controller
from morano.sim import Sim

KEYS = list(config.load().recipes)


@pytest.mark.parametrize("key", KEYS)
def test_each_dish(key):
    cfg, sim, ctl = build(("A",))
    ctl.place(key)
    assert run(sim, ctl, 600, until=lambda: sim.served), ctl.log[-3:]
    food, o = sim.served[0][2], ctl.orders[0]
    assert sim.violations == []
    assert 78 <= food.temp and food.peak_c <= 92  # hot, but the cheese did not go into a boiling pan
    assert food.peak_c >= 80
    assert 0.93 <= food.doneness <= 1.12
    assert food.scorch < 1
    want = {}
    r = o.recipe
    for d in r.sauce + r.finish:
        what = (cfg.machine["pumps"].get(d.channel) or {}).get("fluid") or cfg.machine["augers"][d.channel]["solid"]
        want[what] = want.get(what, 0) + d.grams
    for what, g in want.items():
        assert food.parts[what] == pytest.approx(g, abs=max(1.5, 0.06 * g)), what
    assert set(food.parts) <= set(want) | {"pasta", "water"}      # nothing that is not in the recipe


def test_drum_is_rinsed_between_dishes():
    _, sim, ctl = build(("A",))
    ctl.place("bolognese")
    assert run(sim, ctl, 900, until=lambda: sim.served and not ctl.lanes["A"].drum_busy)
    assert sim.lanes["A"].residue < 1.5          # grams left of a 590 g dish


def test_special_requests_reach_the_bowl():
    _, sim, ctl = build(("A",))
    ctl.place("rosa", extras=["extra_mozzarella"], without=["mushrooms"])
    assert run(sim, ctl, 600, until=lambda: sim.served)
    parts = sim.served[0][2].parts
    assert parts["mozzarella"] == pytest.approx(70, abs=4) and "mushrooms" not in parts


@pytest.mark.parametrize("lag", [0.1, 0.4, 0.8])
@pytest.mark.parametrize("key", KEYS)
def test_doses_are_right_even_when_readings_are_late(key, lag):
    """Compares what really left each tank and hopper with the recipe, not what the controller noted."""
    cfg = config.load()
    sim = Sim(cfg.machine, ("A",), 1)
    hal = Laggy(sim)
    ctl = Controller(hal, cfg, ("A",), clock=lambda: sim.t)
    ctl.place(key)
    tank, hopper, n = dict(sim.tank), dict(sim.hopper), 0
    while sim.t < 900 and ctl.orders[0].state != "ready":
        if n % round(lag / DT) == 0:
            hal.seen.clear()
            ctl.tick()
        sim.step(DT)
        n += 1
    want = {}
    for d in cfg.recipes[key].sauce + cfg.recipes[key].finish:
        want[d.channel] = want.get(d.channel, 0) + d.grams
    for ch, grams in want.items():
        got = tank[ch] - sim.tank[ch] if ch[0] == "P" else hopper[ch] - sim.hopper[ch]
        assert abs(got - grams) <= max(0.05 * grams, 0.05 if ch[0] == "P" else 2.0), (ch, grams, got)
