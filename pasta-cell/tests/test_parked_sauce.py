"""The sauce of the next dish is weighed while its cups are still missing, and waits in the jug through the loading."""

import random

import pytest

from pasta_cell.sim.operator import Person
from pasta_cell.sim.rig import Rig


@pytest.fixture
def rig():
    """The counter holds only the cups for one cream dish."""
    with Rig(seed=5) as r:
        r.person = Person(r, random.Random(5))
        cups = {}
        for t in ("penne_mush", "fin_truffle"):
            cups[next(s for s, x in r.default_cups().items() if x == t)] = t
        r.fill_everything(cups)
        r.machine.content.set_clean()
        assert r.run(1500, lambda: r.machine.mode == "ready")
        for slot, t in cups.items():
            r.world.put_cup(slot, r.make_cup(t))
            r.machine.inventory.load(slot, t)
        yield r


def notes(rig) -> set:
    return {n["code"] for n in rig.machine.snapshot()["notes"]}


def order(rig, *dishes) -> list[int]:
    return [int(rig.press("order", dish=d)) for d in dishes]


def waits(rig) -> bool:
    d = rig.machine.line.next
    return d is not None and d.parked and rig.machine.jug.state == "full"


def state(rig, id_) -> str:
    return rig.machine.orders.get(id_)["s"]


def results(rig) -> list:
    """What the record says about every dish: None = served, otherwise why not."""
    assert rig.run(300, lambda: rig.machine.line.dish is None)               # it is written when the drum is empty again
    return [r.get("why") for r in rig.machine.records.read_all() if "event" not in r]


def test_the_sauce_is_weighed_before_the_cups_are_there_and_no_pasta_goes_into_the_bath(rig):
    m, w = rig.machine, rig.world
    baskets = []
    rig.after_scan.append(lambda r: baskets.append(w.rack["B1"] is not None or w.rack["B2"] is not None) if waits(rig) and m.line.dish is None else None)
    a, b = order(rig, "cream_mushroom", "tomato")
    assert rig.run(900, lambda: waits(rig))
    assert m.line.dish is not None and state(rig, a) == "making"             # the first dish is still in the drum
    assert "LOAD_NOW" in notes(rig)
    assert rig.run(900, lambda: m.mode == "loading") and state(rig, a) in ("ready", "served")
    assert m.snapshot()["jug"]["kept_for"] == b and w.jug.food.mass > 250
    assert rig.run(1500, lambda: state(rig, b) == "served")
    assert not any(baskets) and rig.monitor.found == []
    assert results(rig) == [None, None]


@pytest.mark.parametrize("grams", [6.0, -9.0])
def test_a_jug_that_was_touched_while_cups_were_loaded_is_not_used(rig, grams):
    from pasta_cell.sim.parts import Stuff
    m, w = rig.machine, rig.world
    _, b = order(rig, "cream_mushroom", "tomato")
    assert rig.run(1500, lambda: m.mode == "loading" and w.door_open)
    old = w.jug
    if grams > 0:
        old.food.add(Stuff({"parmesan": grams}, 8.0))
    else:
        old.food.take(-grams / old.food.mass)
    old.hand_g = abs(grams)
    assert rig.run(200, lambda: "JUG_TOUCHED" in notes(rig))
    assert state(rig, b) == "waiting" and m.orders.get(b)["tries"] == 0
    assert rig.run(1500, lambda: state(rig, b) == "served")
    assert w.jug is not old and rig.monitor.found == []


def test_the_monitor_would_notice_a_touched_jug_and_old_sauce(rig):
    order(rig, "cream_mushroom")
    rig.run(1500, lambda: rig.machine.window_state == "ready")
    bowl = rig.world.window_bowl
    assert rig.monitor.against(bowl, "cream_mushroom") == []
    bowl.batch.hand_g, bowl.batch.sauce_s = 6.0, 1801.0
    assert len(rig.monitor.against(bowl, "cream_mushroom")) == 2


def test_cups_that_do_not_come_cost_the_sauce_once_and_never_the_queue(rig):
    m = rig.machine
    rig.person.cups = False                                                  # nobody loads
    a, b = order(rig, "cream_mushroom", "tomato")
    assert rig.run(2400, lambda: m.orders.get(b).get("late"))
    assert state(rig, a) == "served" and state(rig, b) == "waiting"
    assert results(rig) == [None, "CUPS_LATE"]
    order(rig, "cream_mushroom")
    rig.run(1500, lambda: m.line.next is not None or m.line.dish is not None)
    assert m.line.next is None and m.line.dish is None and m.jug.state in ("clean", "dirty")       # no second sauce without cups
    rig.person.cups = True
    assert rig.run(3000, lambda: state(rig, b) == "served") and rig.monitor.found == []


def test_an_order_whose_sauce_waits_can_be_cancelled(rig):
    m = rig.machine
    rig.person.cups = False
    a, b = order(rig, "cream_mushroom", "tomato")
    assert rig.run(900, lambda: waits(rig))
    assert next(o for o in m.snapshot()["orders"] if o["id"] == b)["can_cancel"]
    rig.press("cancel", order=b)
    assert rig.run(900, lambda: m.line.dish is None and m.line.next is None and m.content.state == "clean" and state(rig, a) == "served")
    assert state(rig, b) == "cancelled" and rig.monitor.found == []
    assert results(rig) == [None, "CANCELLED"]


def test_cleaning_does_not_wait_for_cups(rig):
    m = rig.machine
    rig.person.cups = False
    order(rig, "cream_mushroom", "tomato")
    assert rig.run(900, lambda: waits(rig))
    rig.press("clean")
    assert rig.run(900, lambda: m.mode == "cleaning")
    assert m.line.next is None and rig.world.jug.food.mass < 60 and rig.monitor.found == []


def test_a_loading_taken_back_at_the_last_moment_leaves_the_machine_working(rig):
    m = rig.machine
    over = type(m.line).over.fget
    rig.press("load")
    for _ in range(40):
        if over(m.line):
            break
        rig.scan()
    rig.press("load_cancel")
    rig.run(3)
    assert m.mode in ("ready", "loading")
    a, = order(rig, "cream_mushroom")
    assert rig.run(1500, lambda: state(rig, a) == "served")


def test_pressing_load_again_while_the_loader_drives_aside_is_not_a_second_loading(rig):
    m = rig.machine
    rig.person.cups = False
    rig.press("load", side="right")
    assert rig.run(20, lambda: m.opening)
    rig.press("load", side="left")
    assert rig.run(60, lambda: m.mode == "loading")
    assert m.loading_side == "right" and m.lids.is_open("right") and m.lids.is_closed("left") and m.want is None and not m.opening


def test_one_order_may_go_ahead_but_not_a_second_one(rig):
    m, inv = rig.machine, rig.machine.inventory
    rig.person.cups = False
    free = [n for n in inv.slots if inv.slot(n)["s"] != "ok"]
    for t in ("penne_mush", "penne_mush", "fin_truffle", "fin_truffle"):     # now for three of the cream dishes
        n = next(x for x in free if inv.fits(x, t))
        free.remove(n)
        rig.world.put_cup(n, rig.make_cup(t))
        inv.load(n, t)
    a, b, c, d = order(rig, "cream_mushroom", "tomato", "cream_mushroom", "cream_mushroom")
    assert rig.run(1500, lambda: state(rig, c) == "making")                  # b lets c go first
    assert state(rig, b) == "waiting" and m.orders.get(b)["passed"] == 1
    assert rig.run(1500, lambda: state(rig, b) == "making")                  # but not d
    assert state(rig, d) == "waiting" and waits(rig) or m.line.next.parked


def test_an_order_that_fits_the_used_jug_may_go_ahead_once():
    """Tomato sauce was in the jug: the cream dish needs a clean one, the tomato dish behind it does not."""
    with Rig(seed=6) as rig:
        m = rig.machine
        rig.person = Person(rig, random.Random(6))
        rig.fill_everything()
        m.content.set_clean()
        assert rig.run(1500, lambda: m.mode == "ready")
        a, b, c, d = order(rig, "tomato", "cream_mushroom", "tomato", "tomato")
        begun = []
        rig.after_scan.append(lambda r: begun.extend(i for i in (a, b, c, d) if i not in begun and state(r, i) == "making"))
        assert rig.run(4000, lambda: len(begun) == 4)
        assert begun == [a, c, b, d] and m.orders.get(b)["passed"] == 1 and rig.monitor.found == []


def test_a_full_jug_does_not_wait_for_the_drum_for_ever(rig):
    """Nobody takes the bowl out of the window, so the next dish cannot begin. Its sauce is thrown away after 25 minutes."""
    m, inv = rig.machine, rig.machine.inventory
    for t in ("penne_mush", "fin_truffle"):
        n = next(x for x in inv.slots if inv.slot(x)["s"] != "ok" and inv.fits(x, t))
        rig.world.put_cup(n, rig.make_cup(t))
        inv.load(n, t)
    order(rig, "cream_mushroom", "cream_mushroom")
    assert rig.run(1500, lambda: m.line.dish is not None and m.line.next is not None)
    rig.person.away_until = rig.world.t + 2600
    assert rig.run(2500, lambda: m.line.next is not None and m.line.next.fault is not None)
    assert m.line.next.fault.code == "SAUCE_STOOD"
    assert rig.run(2500, lambda: state(rig, 2) == "served") and rig.monitor.found == []


def test_only_cups_that_will_be_used_in_time_are_asked_for(rig):
    m, inv = rig.machine, rig.machine.inventory
    rig.person.cups = False
    rig.press("pause", on=True)
    ids = order(rig, "tomato", "rose", "gnocchi_rose")
    for mean in (0.4, 1.5):
        inv.air_mean = mean
        wish = inv.requests()
        assert sorted(r["type"] for r in wish if r["order"] == ids[0]) == sorted(["penne", "tomatoes", "fin_standard"])      # the next one gets everything
        assert {r["order"] for r in wish} == {ids[0]}                        # five openings later the cheese of the others would be over
        assert len({r["slot"] for r in wish}) == len(wish) and all(inv.fits(r["slot"], r["type"]) for r in wish)
        assert {inv.places[r["slot"]].lid for r in wish} == {inv.side_to_load()}
        assert {inv.loads[r["type"]]["cold_class"] for r in inv.proposals()} <= {"pasta"}
        inv.counter["fill_chance"] = 0                                       # whoever wants a full counter can have it
        rest = {r["slot"] for r in inv.proposals()}
        inv.counter["fill_chance"] = 0.8
        assert not rest & {r["slot"] for r in wish}
        assert all(inv.slot(n)["s"] == "ok" or n in rest or n in {r["slot"] for r in wish} for n in inv.slots)


def test_the_half_is_opened_where_the_fewest_full_cups_are_lost(rig):
    """Cups without much time left stand under one lid: people load under the other one."""
    m, inv = rig.machine, rig.machine.inventory
    rig.person.cups = False
    rig.press("pause", on=True)
    order(rig, "tomato")
    for half in m.lids.halves:
        for n in inv.slots:
            if inv.fits(n, "fin_extra"):
                inv.set_slot(n, "empty")
        here = [n for n in inv.slots if inv.places[n].lid == half and inv.fits(n, "fin_extra")][:2]
        for n in here:
            inv.load(n, "fin_extra")
            inv.set_slot(n, "ok", lid_s=inv.slot(n)["lid_s"] - 100)          # 40 s left, a loading takes 45 s
        assert inv.side_to_load() != half
        assert not {r["slot"] for r in inv.requests()} & set(here)
