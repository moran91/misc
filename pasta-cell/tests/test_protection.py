"""What stands between a person and the moving, hot machine: the window flap, the permits, the locks of the doors, moving by hand."""

import random

import pytest

from pasta_cell import config
from pasta_cell.errors import CommandError
from pasta_cell.sim.operator import Person
from pasta_cell.sim.rig import Rig


def ready(seed=5, person=True, **kw):
    r = Rig(seed=seed, **kw)
    r.person = Person(r, random.Random(seed)) if person else None
    r.fill_everything()
    r.machine.content.set_clean()
    if not person:
        r.run(8)
        r.press("start")
    assert r.run(1500, lambda: r.machine.mode == "ready")
    return r


@pytest.fixture
def rig():
    with ready() as r:
        yield r


@pytest.fixture
def alone():
    """Nobody is there: the test itself is the person."""
    with ready(person=False) as r:
        yield r


def notes(rig) -> set:
    return {n["code"] for n in rig.machine.snapshot()["notes"]}


def pour_one(rig, dish="rose"):
    rig.press("order", dish=dish)
    assert rig.run(1500, lambda: rig.machine.window_state != "none")


# --- window flap ------------------------------------------------------------------------------------------


def test_the_window_opens_for_a_good_bowl_only_while_nothing_moves(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    while m.window_state != "ready" or not w.out["ready_light"]:
        assert w.bolt or not (w.wheel.busy or w.trough_v)
        assert not w.out["ready_light"]
        alone.run(0.1)
        assert w.t < 1500
    assert not w.bolt and w.open_flap()
    alone.run(1.0)
    assert not w.out["ready_light"]                                    # somebody is at it: nothing is certain any more
    assert w.take_bowl().food.mass > 300
    assert w.put_bowl(alone.make_bowl())
    alone.run(1.0)
    w.close_flap()
    assert alone.run(40, lambda: m.window_state == "none" and not m.wheel.doubt)
    alone.run(1.0)
    assert w.bolt and alone.monitor.found == []
    assert alone.run(200, lambda: m.orders.get(1)["s"] == "served")


def test_a_bad_bowl_stays_locked_in_until_somebody_promises_to_throw_it_away(alone):
    w, m = alone.world, alone.machine
    with pytest.raises(CommandError):
        alone.press("throw_away")                                      # there is no such bowl
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: m.line.dish is not None and m.line.dish.stage == "SERVE")
    w.fault.update(sticky_drum=120.0, sticky_share=0.0)                # 120 g will be missing in the bowl
    assert alone.run(300, lambda: m.window_state == "do_not_serve" or m.mode == "stopped")
    if m.mode == "stopped":                                            # food sticks in the drum: a person empties it
        w.fault.clear()
        w.empty_drum_by_hand()
        alone.press("start")
        assert alone.run(200, lambda: m.window_state == "do_not_serve" and m.mode == "ready")
    for _ in range(100):
        alone.run(0.5)
        assert w.bolt and not w.open_flap() and not w.out["ready_light"]
    alone.press("throw_away")
    assert alone.run(20, lambda: not w.bolt)
    assert not w.out["ready_light"] and alone.monitor.found == []


def test_an_open_window_makes_the_machine_wait_and_ask(alone):
    w, m = alone.world, alone.machine
    for d in ("rose", "tomato"):
        alone.press("order", dish=d)
    assert alone.run(1500, lambda: m.window_state == "ready" and not w.bolt)
    w.open_flap()
    w.take_bowl()
    w.put_bowl(alone.make_bowl())
    alone.run(16)
    assert "WINDOW_OPEN" in notes(alone)
    alone.run(900)
    assert m.mode == "ready" and "WINDOW_OPEN" in notes(alone)         # it waits, it does not stop, and it does not begin
    assert m.line.dish is None and m.content.state == "clean"          # to cook what it could not pour
    w.close_flap()
    alone.run(3)
    assert "WINDOW_OPEN" not in notes(alone)
    assert alone.run(900, lambda: m.window_state == "ready") and alone.monitor.found == []


def test_the_window_stays_locked_in_a_power_cut(alone):
    pour_one(alone)
    assert alone.run(30, lambda: not alone.world.bolt)
    alone.power_cut()
    alone.clock.sleep(5)
    assert alone.world.bolt and not alone.world.open_flap()
    alone.power_back()
    alone.boot() if alone.machine is None else None
    alone.run(10)
    alone.press("start")
    assert alone.run(300, lambda: alone.machine.window_state != "none") and alone.monitor.found == []


# --- heat ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("welded", [False, True])
def test_a_drum_that_stands_still_loses_its_heat(alone, welded):
    w = alone.world
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: w.heat_w > 1500 and alone.machine.line.dish.stage == "COOK")
    alone.run(5)
    w.fault["drum_dead"] = True
    if welded:
        w.welded.add("heat")                                           # only the heat permit can help now
    t = w.t
    assert alone.run(10, lambda: w.heat_w == 0.0)
    assert w.t - t < 3.0
    assert alone.run(5, lambda: alone.machine.mode == "stopped") and not w.out["permit_heat"]
    assert alone.monitor.found == []


def test_a_welded_heat_relay_is_cut_by_the_heat_permit(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: w.heat_w > 1500)
    w.welded.add("heat")
    off = [None]                                                           # since when the relay has been told to be off; short pauses are normal

    def look(_):
        off[0] = None if w.out["heat"] else off[0] or w.t
    alone.after_scan.append(look)
    assert alone.run(400, lambda: w.heat_w == 0.0)
    assert off[0] is not None and w.t - off[0] < m.cfg.control["cook_head"]["heater_off_s"] + 1.0
    assert not w.out["permit_heat"] and alone.run(2, lambda: m.alarm and m.alarm.code == "HEATER_STUCK")


def test_the_end_of_the_program_opens_both_permits(alone):
    w = alone.world
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: w.heat_w > 1500)
    assert w.out["permit_heat"] and w.out["permit_motion"]
    alone.machine.shut_down()
    alone.clock.sleep(0.2)
    assert not w.out["permit_heat"] and not w.out["permit_motion"] and w.heat_w == 0.0


def test_a_killed_program_loses_both_permits(alone):
    w = alone.world
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: w.heat_w > 1500)
    alone.kill()
    alone.clock.sleep(2.5)
    assert w.heat_w == 0.0 and not w.k48 and not w.k24


@pytest.mark.parametrize("part, name", [("relays", "heat_permit"), ("relays", "motion_permit"), ("relays", "flap_unlock"),
                                        ("inputs", "flap_locked"), ("inputs", "flap_closed"), ("inputs", "thermostat_ok")])
def test_no_start_without_the_protection(part, name):
    with pytest.raises(config.ConfigError, match=name):
        config.load(overrides={"control": {part: {name: None}}})


def test_moving_by_hand_has_a_speed_limit():
    with pytest.raises(config.ConfigError, match="speed_share"):
        config.load(overrides={"control": {"manual": {"speed_share": 0.3}}})


# --- pumps --------------------------------------------------------------------------------------------------


def test_the_pumps_lose_their_supply_with_an_open_door_and_get_their_settings_again(alone):
    w, m = alone.world, alone.machine
    p = w.pumps["tomato"].motor
    assert p.motor_power
    w.open_door(force=True)
    alone.run(1.0)
    assert not p.motor_power and m.mode == "stopped"
    w.close_door()
    alone.run(4)
    alone.press("start")
    assert alone.run(300, lambda: m.mode == "ready")
    drive = m.jug.pumps["tomato"].drive
    assert drive.read("pulses_per_rev") == drive.ppr


def test_a_dose_that_was_cut_short_is_weighed_again(alone):
    """Emergency stop in the middle of a dose: nobody knows how much has run, so the jug decides."""
    w, m = alone.world, alone.machine
    alone.press("order", dish="tomato")
    assert alone.run(300, lambda: w.jug is not None and getattr(w.jug, "pumped", {}).get("tomato", 0) > 60 and w.pumps["tomato"].motor.move)
    w.estop = True
    alone.run(5)
    w.estop = False
    alone.run(4)
    alone.press("start")
    assert alone.run(900, lambda: m.window_state == "ready")           # and the monitor has compared the bowl with the recipe
    assert alone.monitor.found == []


# --- moving by hand -----------------------------------------------------------------------------------------


@pytest.fixture
def by_hand(alone):
    alone.press("manual")
    assert alone.run(60, lambda: alone.machine.mode == "manual")
    return alone


def act(rig, action, **args):
    rig.press("panel", action=action, **args)
    top = 0.0
    for _ in range(600):
        rig.run(0.05)
        top = max(top, abs(rig.world.x.speed))
        if rig.machine.mode != "manual" or not rig.machine.panel.busy and not rig.machine.panel.job:
            break
    return top


def test_moving_by_hand_is_slow(by_hand):
    x = by_hand.world.tcp[0]
    top = act(by_hand, "jog", axis="x", by=50)
    assert by_hand.world.tcp[0] == pytest.approx(x + 50, abs=1.0)
    assert 30 < top <= 0.1 * by_hand.cfg.machine["axes"]["x"]["v"] + 1
    by_hand.press("panel", action="done")
    assert by_hand.run(120, lambda: by_hand.machine.mode == "ready")
    assert by_hand.machine.loader.x.cap == 1.0 and by_hand.machine.wheel.cap == 1.0


def test_by_hand_only_with_closed_doors_and_window(by_hand):
    w, m = by_hand.world, by_hand.machine
    assert not w.open_door()                                           # locked
    w.open_flap(force=True)
    by_hand.run(1)
    with pytest.raises(CommandError):
        by_hand.press("panel", action="jog", axis="x", by=20)
    w.close_flap()
    by_hand.run(3)
    act(by_hand, "jog", axis="x", by=20)
    w.open_door(force=True)
    by_hand.run(1)
    assert not w.k48 and m.mode == "stopped" and m.alarm.code == "DOOR_OPEN"
