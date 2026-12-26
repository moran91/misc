"""Changes that came out of the second danger check: the stop in two steps, the locks of the doors, the door in front of the
pumps, the sauce hoses, the overflow of the bath, heat only at a safe angle."""

import pytest

from pasta_cell import config
from pasta_cell.errors import CommandError
from test_protection import alone, notes, ready, rig                    # noqa: F401

FULL_X = 400.0


def moving_fast(r):
    r.press("order", dish="rose")
    assert r.run(300, lambda: abs(r.world.x.speed) > FULL_X)


def until_unlocked(r, limit=20.0):
    """Pulls at the door all the time. Returns the seconds until it opened."""
    t = r.world.t
    while not r.world.open_door():
        r.run(0.05)
        assert r.world.t - t < limit
    return r.world.t - t


# --- stop and doors -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["red button", "Stop on the screen"])
def test_the_drives_brake_before_their_supply_is_cut(alone, how):
    w = alone.world
    moving_fast(alone)
    t = w.t
    if how == "red button":
        w.estop = True
    else:
        alone.press("stop_now")
    while w.drives_move:
        assert w.k48                                                   # nothing else could brake X and Y
        alone.run(0.02)
        assert w.t - t < 0.6
    assert alone.run(1.0, lambda: not w.k48)
    assert until_unlocked(alone) < 4.0
    assert w.t - t > 2.0 and alone.monitor.found == [] and not alone.machine.store["no_brake"]


def test_a_pump_that_does_not_answer_keeps_the_doors_locked_longer(alone):
    """The loader stands still already, but nobody knows about the pump. It coasts after its supply has gone."""
    w = alone.world
    w.fault["door_timer"] = True
    alone.press("order", dish="rose")
    assert alone.run(300, lambda: w.drives["cream"].v > 0.5 and not w.x.speed)
    alone.press("stop_now")
    until_unlocked(alone)
    assert not w.drives_move and w.t - w.dead48_t >= 2.0 and alone.monitor.found == []


def test_a_drive_that_does_not_brake_keeps_the_doors_locked_longer(alone):
    """Even without the timer in the hardware: the program knows that this drive has not reported standstill."""
    w = alone.world
    w.fault["door_timer"] = True
    moving_fast(alone)
    w.x.faults.add("no_brake")
    alone.press("stop_now")
    alone.run(1.0)
    assert w.drives_move == ["x"]
    until_unlocked(alone)
    assert not w.drives_move and w.t - w.dead48_t >= 2.0 and alone.monitor.found == []
    w.close_door()
    alone.run(4)
    alone.press("start")
    alone.run(2)
    assert alone.machine.alarm.code == "DRIVE_NO_BRAKE" and alone.machine.alarm.info["name"] == alone.machine.loader.x.label


def test_before_loading_the_loader_leaves_the_place_where_people_reach_in(alone):
    w, m = alone.world, alone.machine
    alone.press("load", side="right")
    assert alone.run(200, lambda: m.mode == "loading")
    until_unlocked(alone)
    assert w.tcp[0] < 464 and w.lid["right"] > 0.9 and w.lid["left"] < 0.1
    w.close_door()
    alone.run(4)
    alone.press("load_done")
    assert alone.run(300, lambda: m.mode == "ready")
    alone.press("load", side="left")
    assert alone.run(200, lambda: m.mode == "loading")
    until_unlocked(alone)
    assert 464 < w.tcp[0] < 805 and w.lid["left"] > 0.9
    assert alone.monitor.found == []


# --- the door in front of the pumps ---------------------------------------------------------------------------


def dosing(r, liquid="tomato", grams=60):
    w = r.world
    assert r.run(400, lambda: w.jug is not None and getattr(w.jug, "pumped", {}).get(liquid, 0) > grams and w.pumps[liquid].motor.move)


def test_the_pump_door_stops_only_the_pumps_and_the_dose_is_finished_afterwards(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="tomato")
    dosing(alone)
    w.pump_door_open = True
    alone.run(0.3)
    assert not w.pumps["tomato"].motor.move and w.k48
    alone.run(25)
    assert m.mode == "ready" and "PUMP_DOOR" in notes(alone) and m.alarm is None
    w.pump_door_open = False
    assert alone.run(900, lambda: m.window_state == "ready")           # the monitor has compared the bowl with the recipe
    assert alone.monitor.found == [] and "PUMP_DOOR" not in notes(alone)


def test_refilled_with_an_open_door_starts_no_pump(alone):
    w, m = alone.world, alone.machine
    w.pumps["cream"].tank = 25.0
    alone.press("order", dish="rose")
    assert alone.run(600, lambda: notes(alone) & {"SAUCE_BLOCKED", "SAUCE_LOW"} and not w.pumps["cream"].motor.move)
    w.pump_door_open = True
    alone.run(3)
    w.refill("cream")
    alone.press("refilled", liquid="cream")
    where = [p.motor.pos for p in w.pumps.values()]
    alone.run(30)
    assert [p.motor.pos for p in w.pumps.values()] == where and m.mode == "ready"
    w.pump_door_open = False
    assert alone.run(1500, lambda: m.window_state == "ready")
    assert alone.monitor.found == []


def test_a_pump_door_that_stays_open_costs_the_dish_but_not_the_machine(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="tomato")
    dosing(alone)
    w.pump_door_open = True
    assert alone.run(1500, lambda: m.line.next is None and m.line.dish is None)
    assert m.mode == "ready" and alone.monitor.found == []


# --- hoses ----------------------------------------------------------------------------------------------------


def test_no_sauce_stays_in_the_warm_part_of_the_hoses(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    assert alone.run(600, lambda: m.jug.state == "full")
    for p in w.pumps.values():
        assert p.tube.in_front(p.warm) < 0.1 * p.warm, p.name
    want = m.cfg.recipes["dishes"]["rose"]["jug_g"]
    for k in want:                                                      # a little more tomato than in the recipe: it stays in the jug
        assert w.jug.pumped[k] == pytest.approx(m.jug.aim(k, want), abs=m.cfg.machine["pumps"][k]["tol_g"] + 0.7)
    assert alone.monitor.found == []


def test_after_a_stop_the_hoses_are_emptied_first_and_old_sauce_is_not_used(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="tomato")
    dosing(alone)
    w.estop = True
    alone.run(23 * 60)
    w.estop = False
    alone.run(4)
    alone.press("start")
    assert alone.run(400, lambda: "LINES_DUE" in notes(alone))
    assert alone.run(600, lambda: m.line.dish is None and m.line.next is None)
    assert m.jug.state == "dirty" and alone.monitor.found == []           # its sauce went away through the drum


def test_the_hoses_have_to_be_rinsed_in_time(rig):                      # noqa: F811
    w, m = rig.world, rig.machine
    rig.person.clean_lines = lambda: iter([1.0])                       # nobody has time
    rig.press("order", dish="rose")
    assert rig.run(900, lambda: m.orders.get(1)["s"] == "served" and m.line.dish is None)
    used = 215 * 60
    m.store.put("lines", {**m.store["lines"], "t": m.store["lines"]["t"] - used})
    for p in w.pumps.values():
        p.used_t = p.used_t and p.used_t - used
    rig.run(5)
    assert "LINES_SOON" in notes(rig)
    rig.run(26 * 60)
    assert "LINES_DUE" in notes(rig)
    with pytest.raises(CommandError):
        rig.press("order", dish="rose")
    del rig.person.clean_lines                                         # now somebody does what the screen says
    assert rig.run(1500, lambda: m.jug.lines_left_min == 240 and m.mode == "ready" and m.jug.usable)
    assert all(p.used_t is None for p in w.pumps.values())
    rig.press("order", dish="rose")
    assert rig.run(1500, lambda: m.orders.get(2)["s"] == "served")
    assert rig.monitor.found == []


def test_a_rinse_that_was_not_finished_does_not_count(alone):
    m = alone.machine
    alone.press("clean")
    assert alone.run(60, lambda: m.mode == "cleaning")
    alone.press("panel", action="clean_lines")
    assert alone.run(200, lambda: m.question and m.question["code"] == "LINES_WATER")
    for p in alone.world.pumps.values():
        p.source = "water"
    alone.press("answer", choice="done")
    alone.run(12)
    alone.world.estop = True
    alone.run(5)
    assert m.jug.lines_due


# --- bath, heat, sensors ---------------------------------------------------------------------------------------


def test_a_bath_that_cannot_run_over_gets_no_more_water_and_no_more_baskets(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    assert alone.run(300, lambda: w.rack["B1"] is not None or w.rack["B2"] is not None)
    w.fault["overflow_blocked"] = True
    w.bath_kg = 12.6
    alone.run(3)
    alone.press("order", dish="rose")
    assert "BATH_HIGH" in notes(alone)
    assert alone.run(900, lambda: m.window_state == "ready")            # the dish on its way is finished
    alone.run(120)
    assert w.rack["B1"] is None and w.rack["B2"] is None and w.flood == 0
    assert m.mode == "ready" and alone.monitor.found == []


def test_no_heat_below_25_degrees(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: w.heat_w > 0)
    alone.run(5)
    w.drum.angle = 23.0
    assert alone.run(4.0, lambda: w.heat_w == 0)
    alone.run(10)
    assert w.heat_w == 0 or w.drum.angle > 25
    assert "4" not in alone.monitor.broken_rules()


def test_the_angle_limit_cannot_be_configured_away():
    for part in ({"safety": {"heat_min_deg": 15}}, {"drum": {"cook_deg": 25}}):
        with pytest.raises(config.ConfigError, match="heat_min_deg"):
            config.load(overrides={"machine": part})


def test_no_heat_without_the_air_for_the_lenses(alone):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    assert alone.run(900, lambda: w.heat_w > 0)
    w.fault["lens_air"] = True
    alone.run(1)
    assert w.heat_w == 0 and m.mode == "stopped" and m.alarm.code == "THERMOSTAT"
    alone.run(5)
    with pytest.raises(CommandError, match="air pump"):
        alone.press("start")
    assert alone.monitor.found == []


def test_a_small_push_without_any_weight_does_not_mean_an_empty_hose(alone, monkeypatch):
    """A hose pump delivers in strokes, one per roller. Found by the fault matrix: after half a turn without weight, half a gram
    before the end, the pump went on as if it had to fill an empty hose, and the dish was lost with 4.2 g instead of 3 g."""
    jug, p, got, asked = alone.machine.jug, alone.machine.jug.pumps["brine"], [0.0], []
    p._hose(0.0)
    jug.d.update(tare=0.0, pending=None)

    async def weigh(*a, **k):
        return got[0]

    async def turn(revs, rpm, look=None):
        asked.append(revs)
        got[0] += (2.5, 0.0, 0.0)[len(asked) - 1] if len(asked) < 3 else revs * p.g_per_rev
        return revs

    async def nothing():
        pass
    monkeypatch.setattr(jug, "weigh", weigh)
    monkeypatch.setattr(p, "turn", turn)
    monkeypatch.setattr(p, "check_memory", nothing)
    steps = jug._one("brine", 3.0)
    with pytest.raises(StopIteration):
        for _ in range(50):
            steps.send(None)
    assert max(asked[1:]) < 1.0 and abs(got[0] - 3.0) < p.cfg["tol_g"]
