"""The check of the two infrared sensors every morning, the overheat test of the electrician, and the loader that drives aside
before a message sends anybody into the machine."""

import re

import pytest
import yaml

from pasta_cell import config
from pasta_cell.errors import CommandError, Refused, StopFault
from pasta_cell.sim import monitor
from pasta_cell.sim.rig import Rig
from pasta_cell.sim.world import World
from test_protection import alone, ready, rig                          # noqa: F401


def new_day(r):
    r.machine.store.update({"lens_t": r.machine.clock.wall() - 86400.0, "lens_air_t": None})


def asked(r, code, limit=600):
    assert r.run(limit, lambda: r.machine.question and r.machine.question["code"] == code), (r.machine.mode, r.machine.alarm)


def air_button(r, seconds=5.0):
    r.world.air_button = True
    r.run(seconds)
    r.world.air_button = False
    r.run(4)
    if r.machine.question and r.machine.question["code"] == "LENS_RESET":
        r.world.reset_relay()
        r.run(1)


def until_it_boils(r):
    new_day(r)
    r.press("order", dish="rose")
    asked(r, "LENS_AIR")
    air_button(r)
    asked(r, "LENS_CHECK")


# --- lens check ---------------------------------------------------------------------------------------------


def test_no_dish_starts_before_the_check_of_the_day(alone):
    w, m = alone.world, alone.machine
    until_it_boils(alone)
    assert w.drum.water > 150 and w.drum.food.temp > 97 and w.drum.angle > 25
    assert 93 <= round(w.pot_display) <= 104 and 93 <= m.cooking.temperature <= 104
    assert m.line.dish is None and m.line.next is None and not m.lens.passed
    hot = []
    alone.after_scan.append(lambda r: hot.append(w.drum.wall))
    alone.press("answer", choice="yes")
    assert alone.run(120, lambda: m.lens.passed) and m.content.state == "clean" and w.drum.water < 20
    assert alone.run(60, lambda: m.line.next is not None) and alone.monitor.found == []


@pytest.mark.parametrize("glass", [0.92, 0.88, 0.7, 0.5, 0.0])
def test_a_lens_that_passes_still_cuts_early_enough(glass):
    """What the check is for. Calculated with the lens of the simulation: every lens that shows 93 C in boiling water lets the
    relay trip below 260 C. The old check (warm rinse of 57 C, 10 C tolerance) also passed a lens with half its glass."""
    shown = World._through(100.0, glass)
    trips = next((t for t in range(200, 500) if World._through(t, glass) > 230), 999)
    assert (shown >= 93) == (glass > 0.9)
    assert shown < 93 or trips <= 250
    if glass == 0.5:
        assert abs(World._through(57.0, glass) - 57.0) > 10 or trips > 340


def test_a_blind_limit_relay_stops_the_day(alone):
    w, m = alone.world, alone.machine
    w.pot_glass = 0.5
    until_it_boils(alone)
    assert w.pot_display < 75
    alone.press("answer", choice="no")
    alone.run(1)
    assert w.heat_w == 0
    assert alone.run(20, lambda: m.mode == "stopped") and m.alarm.code == "LENS_DOUBT" and not m.lens.passed
    alone.run(4)
    assert w.open_door() and alone.monitor.found == []                 # and for wiping the lens the loader has gone aside


def test_nobody_answers_and_the_heat_goes_off(alone):
    w, m = alone.world, alone.machine
    until_it_boils(alone)
    t = w.t
    assert alone.run(200, lambda: m.mode == "stopped")
    assert w.t - t < 100 and m.alarm.code == "LENS_LATE" and w.drum.water > 150 and alone.monitor.found == []


@pytest.mark.parametrize("fault,code", [({"heater": "dead"}, "LENS_NO_BOIL"), ({"heater": "weak", "heater_share": 0.35}, "LENS_NO_BOIL LENS_IR"),
                                        ({"ir_glass": 0.1}, "LENS_NO_BOIL"), ({"ir_glass": 0.6}, "LENS_IR")])
def test_heating_for_the_check_has_a_limit(alone, fault, code):
    w, m = alone.world, alone.machine
    new_day(alone)
    alone.press("order", dish="rose")
    asked(alone, "LENS_AIR")
    air_button(alone)
    assert alone.run(200, lambda: m.content.state == "water")          # after the warm rinse, which would notice some of it, too
    w.fault.update(fault)
    seconds = [0.0]
    alone.after_scan.append(lambda r: seconds.__setitem__(0, seconds[0] + 0.1 * bool(w.out["heat"])))
    assert alone.run(400, lambda: m.mode == "stopped")
    assert m.alarm.code in code.split() and seconds[0] <= 175 and w.drum.wall < 195
    assert alone.monitor.found == []


def test_the_machine_looks_itself_whether_the_air_button_works(alone):
    w, m = alone.world, alone.machine
    new_day(alone)
    alone.press("order", dish="rose")
    asked(alone, "LENS_AIR")
    w.fault["air_switch"] = True
    air_button(alone)
    assert m.question["code"] == "LENS_AIR"                            # nothing has happened, whatever anybody says
    alone.press("answer", choice="no")
    alone.run(1)
    assert m.mode == "stopped" and m.alarm.code == "LENS_AIR_FAILED" and not m.lens.passed


def test_a_module_that_does_not_answer_is_not_a_pressed_button(alone):
    m = alone.machine
    new_day(alone)
    alone.press("order", dish="rose")
    asked(alone, "LENS_AIR")
    alone.slaves["process"][21].dead = True
    alone.run(1.2)
    alone.slaves["process"][21].dead = False
    alone.run(3)
    assert m.store["lens_air_t"] is None


@pytest.mark.parametrize("latches", [True, False])
def test_the_reset_is_asked_for_only_when_it_is_needed(alone, latches):
    w, m = alone.world, alone.machine
    w.air_latches = latches
    new_day(alone)
    alone.press("order", dish="rose")
    asked(alone, "LENS_AIR")
    w.air_button = True
    alone.run(5)
    assert m.mode != "stopped"
    w.air_button = False
    seen = alone.run(12, lambda: m.question and m.question["code"] == "LENS_RESET")
    assert seen == latches
    w.reset_relay()
    assert alone.run(10, lambda: m.store["lens_air_t"] is not None)
    assert alone.monitor.found == []


def test_a_day_begins_at_four_in_the_morning(alone):
    m, lens = alone.machine, alone.machine.lens
    eight = m.clock.wall_start
    at = lambda h: eight + (h - 8) * 3600.0                            # noqa: E731

    def passed(done, now):
        m.store.put("lens_t", at(done))
        m.clock.wall = lambda: at(now)
        return lens.passed
    assert passed(6, 23) and passed(6, 27.9) and not passed(6, 28.1) and not passed(27.9, 28.1)
    assert not passed(9, 8)                                            # the clock was wrong


@pytest.mark.parametrize("part", [{"water_g": 100}, {"low_c": 60}, {"high_c": 120}, {"time_max_s": 600}, {"answer_max_s": 600}])
def test_the_check_cannot_be_configured_away(part):
    with pytest.raises(config.ConfigError, match="lens_check"):
        config.load(overrides={"control": {"lens_check": part}})


# --- overheat test ------------------------------------------------------------------------------------------


def start_test(r, answers=("yes", "yes")):
    r.world.electrician_here = True
    r.press("pause", on=True)
    r.press("overheat")
    for code, a in zip(("OVERHEAT_EMPTY", "OVERHEAT_PEOPLE"), answers):
        asked(r, code, 60)
        r.press("answer", choice=a)
        r.run(0.3)


def test_the_overheat_test_ends_with_the_cut(alone):
    w, m = alone.world, alone.machine
    start_test(alone)
    assert m.mode == "overheat"
    with pytest.raises(CommandError, match="overheating protection"):
        alone.press("order", dish="rose")
    low = []
    alone.after_scan.append(lambda r: low.append(w.drum.angle) if w.heat_w else None)
    assert alone.run(300, lambda: m.mode == "stopped")
    assert m.alarm.code == "OVERHEAT_PASSED" and w.heat_w == 0 and 225 < w.drum.wall < 250 and 24.8 < min(low) and max(low) < 28.5
    r = [x for x in m.records.read_all() if x.get("event") == "overheat test"]
    assert len(r) == 1 and r[0]["passed"] and 60 < r[0]["cut_s"] < 240 and r[0]["current_s"] <= 2
    # The drum is hot: no door, no other work, and first the relay needs its reset.
    alone.run(10)
    assert not w.open_door()
    with pytest.raises(CommandError, match="reset"):
        alone.press("start")
    alone.run(60)
    w.reset_relay()
    alone.run(1)
    alone.press("start")
    assert alone.run(200, lambda: "cools down" in m.doing)
    while m.store["hot"]:
        assert not w.out["door_unlock"] and w.heat_w == 0 and w.drum.water < 1 and not w.wheel.busy
        alone.run(5)
        assert w.t < 6000
    assert w.drum.wall < 66                                            # 60 C on the food thermometer; bare steel looks colder
    assert alone.run(400, lambda: m.mode == "ready") and w.drum.rinses >= 2
    assert alone.monitor.found == []


def test_the_overheat_test_is_not_reachable_during_normal_work(alone):
    m, w = alone.machine, alone.world

    def refused(why):
        with pytest.raises(CommandError, match=why):
            alone.press("overheat")
    refused("No new dishes")
    alone.press("pause", on=True)
    alone.press("order", dish="rose")
    refused("orders")
    alone.press("cancel", order=1)
    m.till_seen()
    refused("till")
    alone.run(61)
    w.pump_door_open = True
    alone.run(1)
    refused("closed")
    w.pump_door_open = False
    alone.run(1)
    m.content.set_dirty()
    refused("in progress")
    m.content.set_clean()
    alone.press("stop_now")
    alone.run(1)
    refused("ready")
    assert not m.overheat.active


@pytest.mark.parametrize("answers", [("no",), ("yes", "no"), ("yes", None)])
def test_without_two_confirmations_nothing_gets_hot(alone, answers):
    w, m = alone.world, alone.machine
    if answers[-1]:
        start_test(alone, answers)
    else:
        start_test(alone, answers[:1])
        asked(alone, "OVERHEAT_PEOPLE", 10)                            # and then nobody answers
    hot = []
    alone.after_scan.append(lambda r: hot.append(w.heat_w))
    assert alone.run(200, lambda: m.mode == "ready")
    alone.run(5)
    assert not any(hot) and not m.store["locked"] and alone.monitor.found == []


def test_the_hard_limit_of_the_overheat_test(alone):
    w, m = alone.world, alone.machine
    w.fault.update(heater="weak", heater_share=0.45)
    start_test(alone)
    seconds = [0.0]
    alone.after_scan.append(lambda r: seconds.__setitem__(0, seconds[0] + 0.1 * bool(w.heat_w)))
    assert alone.run(400, lambda: m.mode == "stopped")
    assert m.alarm.code == "OVERHEAT_FAILED" and 230 < seconds[0] <= 241 and w.heat_w == 0
    assert m.snapshot()["alarm"]["locked"]
    with pytest.raises(CommandError, match="repaired"):
        alone.press("start")
    assert alone.monitor.found == []


@pytest.mark.parametrize("how", ["red button", "program dies"])
def test_a_test_that_was_broken_off_has_not_been_passed(alone, how):
    w = alone.world
    start_test(alone)
    assert alone.run(60, lambda: w.heat_w > 0)
    alone.run(30)
    if how == "red button":
        w.estop = True
        alone.run(1)
        w.estop = False
    else:
        alone.crash(5)
        alone.run(8)
    alone.run(4)
    m = alone.machine
    assert w.heat_w == 0 and m.mode == "stopped" and m.snapshot()["alarm"]["locked"] and m.store["hot"]
    alone.press("repaired")
    alone.run(1)
    alone.press("start")
    assert alone.run(300, lambda: "cools down" in m.doing) and alone.monitor.found == []


def test_an_empty_drum_is_never_heated_otherwise(alone):
    m = alone.machine
    with pytest.raises(Refused, match="no food"):
        m.guard.heat()
    m.overheat.active = True                                           # a mistake in the program: still only in its own mode
    with pytest.raises(Refused):
        m.guard.heat()


# --- the loader drives aside ----------------------------------------------------------------------------------


def over_the_bath(r, low=False):
    """The loader is busy in the wet bay."""
    w = r.world
    r.press("order", dish="rose")
    assert r.run(400, lambda: w.tcp[0] > 960 and (w.tcp[2] < 1200) == low and r.machine.loader.known)


@pytest.mark.parametrize("low", [False, True])
def test_the_loader_drives_aside_before_people_are_sent_in(alone, low):
    w, m = alone.world, alone.machine
    over_the_bath(alone, low)
    m._trouble(StopFault("BASKET_LOST", place="B1"))
    assert not m.doors and w.out["door_unlock"] is False
    assert alone.run(40, lambda: m.mode == "stopped")
    assert m.alarm.code == "BASKET_LOST" and m.loader.aside and m.snapshot()["alarm"]["arm"] is None
    assert w.tcp[0] < 464 and w.tcp[2] > 1560
    assert alone.run(5, w.open_door)
    alone.run(3)
    assert alone.monitor.found == []


def test_if_it_cannot_the_doors_stay_locked_until_the_technician_unlocks_them(alone):
    w, m = alone.world, alone.machine
    over_the_bath(alone)
    w.x.blocked = w.x.obstacle = True
    m._trouble(StopFault("BASKET_LOST", place="B1"))
    assert alone.run(40, lambda: m.mode == "stopped")
    alone.run(20)
    a = m.snapshot()["alarm"]
    assert m.alarm.code == "BASKET_LOST" and a["arm"] == "locked" and not w.open_door()
    assert a["do"][0] == "Do not reach under the arm. It weighs about 10 kg and only one brake holds it. Call the technician."
    with pytest.raises(CommandError, match="Press Start first"):
        alone.press("load")
    alone.press("start")                                               # trying again does not unlock anything either
    alone.run(1)
    assert alone.run(120, lambda: m.mode == "stopped")
    alone.run(5)
    assert m.alarm.code in ("AXIS_BLOCKED", "HOMING_FAILED") and not w.open_door()
    w.technician_here = True
    alone.press("unlock_arm")
    alone.run(0.5)
    assert w.open_door()
    w.x.blocked = w.x.obstacle = False
    alone.run(2)
    w.close_door()
    alone.run(4)
    alone.press("start")
    assert alone.run(400, lambda: m.mode == "ready") and not m.store["arm"]
    assert alone.monitor.found == []


@pytest.mark.parametrize("below", ["seat", "lifted"])
def test_it_leaves_the_place_below_the_nozzles_by_the_known_way(alone, below):
    w, m = alone.world, alone.machine
    alone.press("order", dish="rose")
    assert alone.run(600, lambda: (m.store["held"] or {}).get("below") == below)
    m._trouble(StopFault("JUG_NOT_CAUGHT"))
    assert alone.run(60, lambda: m.mode == "stopped")
    assert m.loader.aside and m.alarm.code == "JUG_NOT_CAUGHT"
    alone.run(4)
    alone.press("start")
    assert alone.run(600, lambda: m.mode == "ready" and w.tool_cup is None)
    assert alone.monitor.found == []


def test_a_red_button_while_it_drives_aside_stops_it(alone):
    w, m = alone.world, alone.machine
    over_the_bath(alone)
    m._trouble(StopFault("BASKET_LOST", place="B1"))
    assert alone.run(10, lambda: abs(w.x.speed) > 200)
    w.estop = True
    alone.run(1.2)
    assert m.mode == "stopped" and m.alarm.code == "EMERGENCY_STOP" and not w.drives_move
    assert m.snapshot()["alarm"]["arm"] == "above" and "under the arm" in m.snapshot()["alarm"]["do"][0]
    assert alone.monitor.found == []


def test_a_question_that_needs_a_look_inside_waits_for_the_technician_if_the_arm_is_in_the_way(alone):
    """After a power cut the drives do not know where they are, and rule 9 forbids moving before the answer is known."""
    w = alone.world
    over_the_bath(alone)
    alone.machine.store.put("stations", None)
    alone.power_cut(torn=False)
    alone.run(5)
    alone.power_back()
    alone.run(3)
    m = alone.machine
    x = w.tcp[0]
    alone.press("start")
    asked(alone, "STATIONS_UNKNOWN", 10)
    alone.run(5)
    assert m.snapshot()["question"]["arm"] == "locked" and not w.open_door() and w.tcp[0] == x
    w.technician_here = True
    alone.press("unlock_arm")
    alone.run(0.5)
    assert w.open_door() and alone.monitor.found == []


# --- the texts --------------------------------------------------------------------------------------------------

# Messages with words that sound like it, but nobody has to reach in.
OUTSIDE = {"BATH_COLD", "BATH_HIGH", "BATH_NO_WATER", "BATH_SENSOR", "CHAIN_OPEN", "DOOR_OPEN", "LINES_WATER", "LINES_BACK", "TOO_WARM", "WATER_RUNS",
           "WHEEL_BLOCKED", "WHEEL_HOME", "FLAP_NOT_LOCKED", "ANGLE_UNKNOWN", "POWER_UP", "RESTARTED", "OVERHEAT_EMPTY", "TAKE_BOWL", "DO_NOT_SERVE",
           "HEATER_DEAD", "HEATER_WEAK", "TILT_BLIND", "COLD_UNKNOWN", "CLOCK_WRONG", "THERMOSTAT", "ANGLE_SLIPPED"}


def texts():
    return yaml.safe_load(open(config.DEFAULT_DIR / "messages.yaml", encoding="utf-8"))


def test_every_message_that_sends_people_in_is_marked():
    m = texts()
    marked = {k for k, v in m.items() if v.get("inside")}
    assert marked == monitor.SENT_INSIDE
    sounds = re.compile(r"open the (loading|wet) door|take (it|them|the \w+|everything|the whole stack) out|wipe|look whether something|spoon|knob|by hand", re.I)
    for k, v in m.items():
        if v.get("level", "stop") in ("stop", "question") and k not in marked | OUTSIDE:
            assert not sounds.search(" ".join(v.get("do") or [])), k


def test_nobody_of_the_staff_opens_the_control_cabinet():
    for k, v in texts().items():
        if v.get("locked"):                                            # these are for the technician
            continue
        for line in [v["title"], v.get("text") or ""] + (v.get("do") or []):
            if "cabinet" in line:
                assert "outside the" in line or "Do not open" in line or "Switch" in line, (k, line)


def test_only_the_page_can_ask_for_these_functions(alone):
    from pasta_cell import web
    assert {"overheat", "unlock_arm"} <= web.COMMANDS
    with pytest.raises(CommandError, match="not held shut"):
        alone.press("unlock_arm")


def test_a_new_rig_has_done_its_morning_check():
    with Rig(seed=1) as r:
        r.fill_everything()
        assert r.machine.lens.passed
