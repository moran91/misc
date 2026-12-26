"""Dosing, cups, lids, bath and forecasts, on the simulated machine but without whole dishes."""

import random

import pytest

from pasta_cell.errors import CommandError
from pasta_cell.sim.emulators import NAMES
from pasta_cell.sim.operator import Person
from pasta_cell.sim.rig import Rig


@pytest.fixture
def rig():
    with Rig(seed=5) as r:
        r.person = Person(r, random.Random(5))
        r.fill_everything()
        r.machine.content.set_clean()
        assert r.run(1500, lambda: r.machine.mode == "ready")
        for slot in r.machine.inventory.slots:                             # whether a lid stood open at first depends on the seed
            r.world.put_cup(slot, r.make_cup(r.machine.inventory.slot(slot)["type"]))
            r.machine.inventory.load(slot, r.machine.inventory.slot(slot)["type"])
        yield r


def test_doses_are_inside_their_tolerance_even_with_a_worn_pump(rig):
    """The pump delivers a quarter less than machine.yaml says. The scale notices, and the machine learns it."""
    p = rig.world.pumps["tomato"]
    p.g_per_rev = 0.75 * p.nominal
    rig.press("order", dish="tomato")
    assert rig.run(400, lambda: rig.machine.jug.state == "full")
    recipe, pumps = rig.cfg.recipes["dishes"]["tomato"]["jug_g"], rig.cfg.machine["pumps"]
    aim = rig.machine.line.next.r["jug"]["aimed_g"] if rig.machine.line.next else rig.machine.line.dish.r["jug"]["aimed_g"]
    for k, g in rig.world.jug.pumped.items():
        assert abs(g - aim[k]) <= pumps[k]["tol_g"] + 0.7, k
        assert recipe[k] <= aim[k] <= 1.2 * recipe[k]                        # more, because some of it stays in the jug
    learned = rig.machine.jug.pumps["tomato"].g_per_rev
    assert abs(learned - p.g_per_rev) < 0.34 * (p.nominal - p.g_per_rev)     # one dish removes two thirds of the error


def test_film_in_the_jug_is_followed(rig):
    j = rig.machine.jug
    j.fresh_one()
    rig.machine.store.put("jug_film:thick", None)                            # nothing learned yet
    j._put(clean_g=280.0, tare=280.0, s="full", **{"in": {"tomato": 190.0, "cream": 10.0}})
    j.emptied(True, 40.0)                                                    # 40 g of tomato sauce stay in the jug
    assert j.d["film"] == {"tomato": 38.0, "cream": 2.0}
    want = {"tomato": 190.0, "cream": 10.0}
    assert j.aim("tomato", want) == pytest.approx(190.0)                     # the same again: as much stays as was in before
    cream = {"cream": 230.0, "spice": 14.0}
    assert j.foreign(want) == 0.0 and j.foreign(cream) == 38.0
    assert j.aim("cream", cream) > 230.0                                     # cream stays behind as well, but little


def test_the_clean_jug_is_not_blamed_for_the_zero_of_its_scale(rig):
    """Found by the fault matrix: the first jug was weighed before the zero of its scale was known. Eight grams of sauce that did not
    exist were then taken off the cream of every following dish."""
    m, w = rig.machine, rig.world
    w.jug_zero += 8.0
    rig.press("order", dish="gnocchi_rose")
    assert rig.run(900, lambda: m.jug.state == "clean" and m.jug.d.get("film") and not m.jug.held)
    assert m.jug.clean_g == pytest.approx(w.jug.tare, abs=1.0)
    assert sum(m.jug.d["film"].values()) == pytest.approx(w.jug.food.mass, abs=3.0)


def test_wash_water_warms_the_wall_in_the_heat_model(rig):
    """Found by the fault matrix: after a restart the model believed in a cold drum, and a good food thermometer was called broken."""
    m, w = rig.machine, rig.world
    m.cooking.model.wall = 25.0
    m.wash.last = {"cycles": 2, "water_l": 1.4}
    m.cooking.after_wash()
    assert 38.0 < m.cooking.model.wall < 50.0 < w.truth.water_temp          # less than it really gets: the model must not promise too much
    m.cooking.model.wall = 95.0
    m.cooking.after_wash()
    assert m.cooking.model.wall < 85.0


def test_a_repaired_scale_gets_a_new_zero(rig):
    """Found by the fault matrix: after work on the loader scale its zero was far from the old one, and the machine could never start again."""
    m, w = rig.machine, rig.world
    with pytest.raises(CommandError):
        rig.press("scales_zero")                                             # not while it works
    rig.press("stop_now")
    w.wrist_zero += 700.0
    w.rack["J"] = None
    rig.run(5)
    rig.press("start")
    assert rig.run(200, lambda: m.mode == "stopped" and m.alarm is not None) and m.alarm.code in ("UNKNOWN_CUP", "WRIST_ZERO")
    rig.run(3)
    rig.press("scales_zero")
    assert m.store["wrist_zero"] == pytest.approx(w.wrist_zero, abs=2.0) and m.jug.state == "unknown"
    rig.press("start")
    assert rig.run(300, lambda: m.mode == "ready")


def test_another_jug_or_another_scale_is_noticed(rig):
    m = rig.machine
    m.jug._put(film={"cream": 6.0}, clean_g=m.jug.reading - 30.0)
    rig.press("order", dish="cream_mushroom")
    assert rig.run(60, lambda: m.jug.state == "dirty") and m.orders.get(1)["s"] == "waiting"


def test_a_cream_dish_after_a_tomato_dish_needs_a_clean_jug(rig):
    m = rig.machine
    m.jug._put(film={"tomato": 38.0, "cream": 2.0}, clean_g=m.jug.reading - 40.0)
    rig.press("order", dish="cream_mushroom")
    assert rig.run(60, lambda: m.jug.state == "dirty")
    assert m.line.next is None and m.orders.get(1)["s"] == "waiting"
    assert rig.run(5, lambda: any(n["code"] == "JUG_CHANGE" for n in m.snapshot()["notes"]))
    assert rig.run(900, lambda: m.orders.get(1)["s"] == "making")            # the person has brought one


def test_an_open_lid_ends_the_life_of_a_cup(rig):
    """Rule 8 in seconds: 250 for filled pasta in cold air, 520 for penne."""
    inv = rig.machine.inventory
    slot = next(n for n in inv.slots if inv.slot(n).get("type") == "gnocchi")
    half = inv.places[slot].lid
    assert inv.open_s_left(slot) == pytest.approx(250.0, abs=1.0) and slot in inv.cups("gnocchi")
    rig.lids_were_open(250 - 30)
    assert inv.usable(slot) and not inv.usable(slot, openings=1)             # once more, and not once later
    rig.lids_were_open(20)
    assert not inv.usable(slot)
    assert rig.run(20, lambda: inv.slot(slot)["s"] == "blocked") and inv.slot(slot)["why"] == "LID_TOO_OFTEN"
    others = [n for n in inv.slots if inv.places[n].lid == half and inv.slot(n).get("type") in ("penne", "penne_mush")]
    assert others and all(inv.slot(n)["s"] == "ok" for n in others)          # penne may stand under it for longer


def test_an_old_cup_lasts_for_fewer_seconds(rig):
    inv = rig.machine.inventory
    assert inv.open_limit("fin_standard", 0, 0.5) == 140 and inv.open_limit("fin_standard", 100 * 60, 0.5) == 115
    assert inv.open_limit("fin_standard", 1e6, 0.5) == 92 and inv.open_limit("fin_standard", 85 * 60, 1.5) == 0
    assert inv.open_limit("pan_ragu", 120 * 60, 0.5) == pytest.approx(148.0)


def test_in_air_above_two_degrees_every_cup_is_over_after_a_quarter_of_an_hour(rig):
    inv = rig.machine.inventory
    assert inv.open_limit("penne", 14 * 60, 2.4) == 300 and inv.open_limit("penne", 16 * 60, 2.4) == 0 and inv.open_limit("penne", 16 * 60, 1.8) == 300
    rig.world.fault["counter_warm"] = rig.world.air = 3.0
    rig.age_cups(12 * 60)
    assert all(inv.slot(n)["s"] == "ok" for n in inv.slots)
    assert rig.run(300, lambda: all(inv.slot(n)["s"] == "blocked" for n in inv.slots))


def test_the_average_of_the_air_counts_and_not_a_moment(rig):
    m, inv = rig.machine, rig.machine.inventory
    slot = next(n for n in inv.slots if inv.slot(n).get("type") == "gnocchi")
    rig.run(300)
    rig.world.air = 1.8                                                      # after a loading; it gets cold again within minutes
    rig.run(600)
    assert inv.mean_air(slot) < 0.9
    rig.world.fault["counter_warm"] = rig.world.air = 1.6
    assert rig.run(1500, lambda: inv.mean_air(slot) > 0.9)
    assert inv.open_limit("gnocchi", inv.age(slot), inv.mean_air(slot)) < 217
    assert rig.run(3600, lambda: any(n["code"] == "AIR_WARM" for n in m.snapshot()["notes"]))
    assert rig.world._mean_air(rig.world.rack[slot]) == pytest.approx(inv.mean_air(slot), abs=0.12)


def test_a_counter_that_breaks_down_ends_the_cups_within_minutes_and_asks_for_no_new_ones(rig):
    m, inv, w = rig.machine, rig.machine.inventory, rig.world
    rig.person.cups = False
    rig.press("pause", on=True)
    rig.run(120)
    w.fault["counter_warm"] = w.air = 14.0
    assert rig.run(420, lambda: all(inv.slot(n)["s"] == "blocked" for n in inv.slots))
    assert max(w.rack[n].layers[2] for n in inv.slots) < 5.0                 # in time: none of them was too warm in the middle yet
    rig.press("order", dish="rose")
    assert inv.missing("rose") and inv.requests() == [] and inv.proposals() == []
    rig.run(10)
    assert "AIR_HOT" in {n["code"] for n in m.snapshot()["notes"]}
    with pytest.raises(CommandError):
        inv.load("A-K1", "penne")
    # All cups are over already for another reason. The screen must say all the same that the counter is too warm, else nobody repairs it.
    assert rig.run(1800, lambda: "TOO_WARM" in {n["code"] for n in m.snapshot()["notes"]})
    w.fault.pop("counter_warm")
    assert rig.run(3600, lambda: not inv.no_new_cups)
    assert rig.run(30, lambda: inv.requests() != [] and not {"AIR_HOT", "TOO_WARM"} & {n["code"] for n in m.snapshot()["notes"]})


def test_unknown_air_counts_as_warm(rig):
    inv = rig.machine.inventory
    slot = inv.slots[0]
    assert not inv.slot(slot).get("air_warm")
    inv.recent_air, inv.air_t = [], rig.clock.wall() - 200.0
    rig.machine.store.put("air_t", rig.clock.wall() - 200.0)
    assert rig.run(10, lambda: inv.slot(slot).get("air_warm"))
    assert inv.mean_air(slot) is None and inv.open_limit("gnocchi", 0, None) == 216


def test_the_cup_that_runs_out_first_is_used_and_shown_early(rig):
    m, inv, wall = rig.machine, rig.machine.inventory, rig.clock.wall
    a, b = [n for n in inv.slots if inv.slot(n).get("type") == "fin_standard"][:2]
    inv.set_slot(b, "ok", lid_s=inv.slot(b)["lid_s"] - 50)                   # its lid may be open for a shorter time than all the others
    assert inv.cups("fin_standard")[0] == b
    inv.set_slot(a, "ok", t=wall() - 165 * 60)                               # 15 minutes left
    assert inv.life(a) < inv.life(b)
    rig.run(10)
    note = next(n for n in m.snapshot()["notes"] if n["code"] == "CUPS_SOON")
    assert a in note["text"] and b not in note["text"]


def test_a_plan_counts_the_openings_before_a_cup_is_fetched(rig):
    """Pasta, extras (out and back) and cheese under the same lid are four openings."""
    inv = rig.machine.inventory
    slots, missing = inv.plan("ragu")
    assert not missing and set(slots) == {"basket", "extras", "finish"}
    half = {n: p.lid for n, p in inv.places.items()}
    rig.lids_were_open(60)                                                   # 80 s left for cheese: not for a fourth opening
    slots, missing = inv.plan("ragu")
    assert missing or len({half[s] for s in slots.values()}) == 2
    rig.lids_were_open(70)                                                   # 10 s left: too late even for the next opening
    assert inv.plan("ragu")[1] == [rig.cfg.recipes["dishes"]["ragu"]["finish"]]


def test_the_seconds_of_open_lids_are_counted_like_they_are(rig):
    rig.press("order", dish="tomato")
    before = dict(rig.world.lid_opens)
    rig.run(700, lambda: rig.machine.orders.get(1)["s"] in ("served", "failed"))
    for h in ("left", "right"):
        assert rig.world.lid_opens[h] >= before[h] and -0.3 < rig.machine.lids.open_total(h) - rig.world.lid_s[h] < 3.0
    assert sum(rig.world.lid_opens.values()) > 2


def test_used_baskets_are_counted_and_stop_new_dishes(rig):
    m, u = rig.machine, rig.machine.used
    assert u.z == 1015 and u.room()
    m.store.put("used", {**u.with_one_more(False)})
    assert u.n == 1 and u.z == 1035
    m.store.put("used", {**u.with_one_more(True)})                            # thrown away with its pasta
    assert u.n == 2 and u.steps == 1 + rig.cfg.machine["used_baskets"]["full_counts"]
    rig.after_scan.clear()                                                    # nobody helps
    m.store.put("used", {"n": 8, "steps": 8})
    rig.press("order", dish="rose")
    rig.run(30)
    assert m.orders.get(1)["s"] == "waiting" and any(n["code"] == "USED_BASKETS_FULL" for n in m.snapshot()["notes"])
    rig.press("stop_now")
    rig.press("baskets_out")
    assert u.n == 0 and u.z == 1015


def test_swimming_pasta_is_not_ready_before_it_was_lifted(rig):
    b, clock = rig.machine.bath, rig.clock
    slot = next(n for n in rig.machine.inventory.slots if rig.machine.inventory.slot(n).get("type") == "ravioli_mush")
    b.put("B1", dish=1, slot=slot, type="ravioli_mush", net_g=210.0, gross_g=470.0)
    rig.machine.store.put("bath:B1", {**b.basket("B1"), "hot_s": 352.0, "t_in": clock.wall() - 352.0, "lift_t": clock.wall() - 352.0})
    assert b.lifts_missing("B1") == 3 and b.ready_in("B1") > 60.0
    for i in range(3):
        b.lifted("B1")
    assert b.lifts_missing("B1") == 0 and b.ready_in("B1") == 0.0
    assert b.lifts_needed("penne") == 1


def test_the_last_cheese_cup_is_gone_when_the_jug_is_already_in_the_tool(rig):
    """Found by a long run: the dish was given up at the last moment, and the machine wanted to lift the jug a second time."""
    m, inv = rig.machine, rig.machine.inventory
    for d in ("rose", "gnocchi_rose"):
        rig.press("order", dish=d)
    assert rig.run(2500, lambda: m.line.dish and m.line.dish.n == 1 and (m.store["held"] or {}).get("part") == "jug"
                   and m.store["held"].get("dish") == 2 and m.store["held"]["phase"] == "lifted")
    for n in inv.slots:
        if inv.kind_of(n) == "small" and inv.slot(n)["s"] == "ok":
            inv.set_slot(n, "blocked", why="CUP_TOO_OLD")
    assert rig.run(900, lambda: any(r.get("n") == 2 and r.get("result") for r in m.records.read_all()))
    assert next(r["why"] for r in m.records.read_all() if r.get("n") == 2 and r.get("result")) == "NO_FINISH"
    assert not rig.person.alarms[1:] and rig.monitor.found == []


def test_a_few_lost_answers_of_the_food_thermometer_cost_no_dish(rig):
    m = rig.machine
    rig.press("order", dish="gnocchi_rose")
    assert rig.run(900, lambda: m.line.dish and m.line.dish.stage == "COOK" and (m.cooking.temperature or 0) > 30)
    bus, addr = NAMES["food_ir"]
    slave = rig.slaves[bus][addr]
    for _ in range(8):
        slave.dead = True
        rig.run(m.lost_s - 0.4)                                              # a silent device is asked every 0.3 s only, so 0.9 s may count as 1.2 s
        slave.dead = False
        rig.run(10.0)
    assert not rig.person.alarms[1:]
    assert rig.run(900, lambda: m.orders.get(1)["s"] in ("ready", "served", "failed")) and m.orders.get(1)["s"] != "failed"


def test_cup_ages(rig):
    inv, wall = rig.machine.inventory, rig.clock.wall
    slot = inv.slots[0]
    limit = rig.cfg.machine["rack"]["max_age_min"] * 60
    assert inv.usable(slot)
    inv.set_slot(slot, "ok", t=wall() - limit + 60, until=wall() + 60)
    assert not inv.usable(slot, 90) and inv.usable(slot, 30)
    half = inv.places[inv.slots[1]].lid
    inv.stood_open(half, wall())
    left = [inv.left(n) for n in inv.slots if inv.places[n].lid == half and inv.slot(n)["s"] == "ok"]
    assert max(left) <= rig.cfg.machine["rack"]["max_age_open_min"] * 60 + 1


def test_a_cup_on_its_way_is_not_planned_again(rig):
    """Found by a long run: the basket of a lost dish was still in the bath and was planned for the next dish."""
    inv = rig.machine.inventory
    slot = inv.cups("gnocchi")[0]
    rig.machine.bath.put("B1", dish=1, slot=slot, type="gnocchi", net_g=220.0, gross_g=480.0)
    assert slot not in inv.cups("gnocchi") and inv.slot(slot)["s"] == "empty"    # and it never comes back there


def test_loading_is_checked(rig):
    m = rig.machine
    with pytest.raises(CommandError):
        rig.press("set_slot", slot=m.inventory.slots[0], type=None)          # not while the machine is running
    rig.press("stop_now")
    with pytest.raises(CommandError, match="Press Start first"):
        rig.press("load")                                                    # the loader hangs somewhere above the machine
    assert rig.run(600, lambda: m.mode == "ready")
    rig.press("load")
    assert rig.run(60, lambda: m.mode == "loading")
    small = next(n for n in m.inventory.slots if m.inventory.kind_of(n) == "small")
    with pytest.raises(CommandError):
        rig.press("set_slot", slot=small, type="penne")
    rig.press("set_slot", slot=small, type="fin_standard")
    with pytest.raises(CommandError):
        rig.press("set_slot", slot="Z-9", type="penne")


def test_an_order_without_cups_asks_for_exactly_these_cups(rig):
    rig.after_scan.clear()                                                   # nobody helps
    inv = rig.machine.inventory
    for n in inv.slots:
        rig.world.rack[n] = None
        inv.set_slot(n, "empty")
    rig.press("order", dish="gnocchi_rose")
    rig.run(20)
    s = rig.machine.snapshot()
    d = rig.cfg.recipes["dishes"]["gnocchi_rose"]
    assert sorted(r["type"] for r in s["requests"]) == sorted(d[p] for p in ("basket", "extras", "finish") if d.get(p))
    assert all(inv.fits(r["slot"], r["type"]) for r in s["requests"])
    assert rig.machine.orders.get(1)["s"] == "waiting" and rig.machine.mode == "ready"


def test_cold_bath_makes_dishes_wait(rig):
    rig.after_scan.clear()                                                   # nobody helps
    rig.world.bath_c = 60.0
    rig.press("order", dish="tomato")
    rig.run(60)
    assert all(c is None for c in (rig.world.rack["B1"], rig.world.rack["B2"]))
    assert any(n["code"].startswith("BATH") for n in rig.machine.snapshot()["notes"])
    assert rig.machine.mode == "ready" and rig.monitor.found == []


def test_manual_mode_only_when_idle(rig):
    rig.press("order", dish="rose")
    rig.run(30)
    with pytest.raises(CommandError):
        rig.press("manual")


def test_a_stop_for_another_reason_does_not_blame_the_place_of_a_cup(rig):
    """Found by the fault matrix: a lid that did not close stopped the machine twice while a cup was put back, and then its place counted as occupied."""
    m, w = rig.machine, rig.world
    rig.press("order", dish="rose")
    for _ in range(3):
        assert rig.run(900, lambda: (m.store["held"] or {}).get("down") and w.tcp[2] < 1500)
        rig.press("stop_now")
        rig.run(5)
        assert m.store["held"]["tries"] == 0
        rig.press("start")
        rig.run(2)
    assert rig.run(900, lambda: m.mode == "ready") and not m.alarm
    assert {code for _, code in rig.person.alarms[1:]} == {"STOPPED_BY_PERSON"} and rig.monitor.found == []
