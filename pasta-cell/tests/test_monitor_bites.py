"""Deliberate bugs in the control software. The independent monitor has to notice every one of them.

If one of these tests fails, the monitor has become blind and a clean result of the other tests means nothing."""

import copy
import random

import pytest

from pasta_cell.bath import Bath
from pasta_cell.dosing import Jug, Pump
from pasta_cell.errors import StopFault
from pasta_cell.flap import Flap
from pasta_cell.guard import Guard
from pasta_cell.inventory import Inventory
from pasta_cell.lids import Lids
from pasta_cell.line import Line
from pasta_cell.loader import Loader
from pasta_cell import loader as loader_module
from pasta_cell.machine import Machine
from pasta_cell.overheat import OverheatTest
from pasta_cell.power import Power
from pasta_cell.sim import monitor
from pasta_cell.drum import RelayCookHead
from pasta_cell.sim.operator import Person
from pasta_cell.sim.rig import Rig
from pasta_cell.trough import Trough
from pasta_cell.wash import Wash


async def nothing(self, *a, **k):
    return None


def no_check(self, *a, **k):
    return None


def trough_is_not_checked(mp, rig):
    real = Trough.move

    async def move(self, place):
        if place != "wash":
            await real(self, place)
    mp.setattr(Trough, "move", move)
    for f in ("water", "drum_tilt", "drum_tilting", "_outlet"):
        mp.setattr(Guard, f, no_check)


def basket_comes_too_early(mp, rig):
    rig.monitor.recipes = copy.deepcopy(rig.cfg.recipes)     # the monitor keeps the true recipe
    for load in rig.cfg.recipes["loads"].values():
        if "dip_s" in load:
            load["dip_s"], load["strokes"] = 15, 0
    mp.setattr(monitor.Monitor, "strokes", staticmethod(lambda load: 0))                       # only the time in the water is meant here


def window_is_unlocked_during_a_move(mp, rig):
    """The hardware takes the power away at once; the order alone is the mistake."""
    mp.setattr(Flap, "_may_unlock", lambda self, now: self.m.wheel.busy or self.m.trough.moving)


def bad_bowls_are_let_out(mp, rig):
    real = Flap._may_unlock

    def may_unlock(self, now):
        p = self.m.wheel.pocket(self.m.wheel.shown) if self.m.wheel.shown is not None else {}
        return real(self, now) or p.get("s") == "waste" and self.m.wheel_lock.free()
    mp.setattr(Flap, "_may_unlock", may_unlock)
    mp.setattr(Person, "visit_window", lambda self, put: iter([5.0]))
    rig.world.fault.update(sticky_drum=120.0, sticky_share=0.0)


def moving_by_hand_at_full_speed(mp, rig):
    rig.press("manual")
    assert rig.run(60, lambda: rig.machine.mode == "manual")
    for a in rig.machine.loader.axes:
        a.cap = 1.0
    rig.press("panel", action="jog", axis="x", by=50)
    assert rig.run(20, lambda: not rig.machine.panel.busy and not rig.machine.panel.job)


def doors_are_unlocked_together_with_the_stop(mp, rig):
    """The hardware timer still holds the lock; the order alone is the mistake."""
    mp.setattr(Power, "at_rest", True)

    def stop_while_it_moves(*_):
        if abs(rig.world.x.speed) > 300 and rig.machine.mode == "ready":
            rig.press("stop_now")
    rig.after_scan.append(stop_while_it_moves)


def loader_parks_where_people_reach_in(mp, rig):
    async def park(self, loading=None):
        await self.go(1098, 440, self.geo.travel_z)
    mp.setattr(Loader, "park", park)
    rig.press("load")


def sauce_stays_in_the_warm_hose(mp, rig):
    mp.setattr(Pump, "draw_back", nothing)


def hoses_are_never_rinsed(mp, rig):
    mp.setattr(Jug, "lines_left_min", 240)
    for p in rig.world.pumps.values():
        p.used_t = rig.world.t - 256 * 60


def heat_at_a_low_angle(mp, rig):
    d = rig.machine.drum
    d.cook = 20.0
    mp.setattr(RelayCookHead, "too_low", False)


def drum_is_not_washed(mp, rig):
    async def run(self, *a, **k):
        self.m.content.set_clean()
    mp.setattr(Wash, "run", run)


def old_cups_are_used(mp, rig):
    rig.age_cups(181 * 60)
    mp.setattr(Inventory, "usable", lambda self, slot, spare=0, openings=0, careful=False, loading_s=0.0: self.slot(slot)["s"] == "ok")
    mp.setattr(Inventory, "check", no_check)


def lids_are_not_waited_for(mp, rig):
    mp.setattr(Lids, "opened", nothing)
    mp.setattr(Guard, "_lid_open", no_check)


def old_jug_is_used(mp, rig):
    rig.age_jug(121 * 60)
    mp.setattr(Jug, "trouble", no_check)


def drum_is_not_turned_to_load(mp, rig):
    real = RelayCookHead.tilt_to

    async def tilt_to(self, deg, *a, **k):
        if deg != self.load:
            await real(self, deg, *a, **k)
    mp.setattr(RelayCookHead, "tilt_to", tilt_to)
    for f in ("loader_xy", "loader_z", "cup_tilt", "drum_tilting"):
        mp.setattr(Guard, f, no_check)


def wet_baskets_take_the_short_way(mp, rig):
    real = loader_module.plan
    mp.setattr(loader_module, "plan", lambda g, here, there, low, wet: real(g, here, there, low, False))
    mp.setattr(Guard, "_wet_way", no_check)


def lid_openings_are_ignored(mp, rig):
    rig.lids_were_open(700)
    mp.setattr(Inventory, "open_s_left", lambda self, slot, careful=False: 500.0)


def warm_air_is_ignored(mp, rig):
    rig.person.cups = False                                  # nobody brings new cups before the bug can show
    rig.world.fault["counter_warm"] = rig.world.air = 1.7
    rig.age_cups(60 * 60)
    rig.lids_were_open(60)                                   # in cold air cheese may stay for 133 s after an hour, in warm air for 54 s
    mp.setattr(Inventory, "mean_air", lambda self, slot: 0.5)


def air_above_two_degrees_is_ignored(mp, rig):
    rig.person.cups = False
    rig.world.fault["counter_warm"] = rig.world.air = 2.8
    rig.age_cups(20 * 60)
    mp.setattr(rig.machine.inventory, "hot_max_s", 1e9)
    mp.setattr(rig.machine.inventory, "hot_max_cs", 1e9)


def baskets_are_not_moved_in_the_bath(mp, rig):
    mp.setattr(Line, "_time_to_swim", no_check)
    mp.setattr(Bath, "lifts_needed", lambda self, type_: 0)


def the_lid_is_not_closed_at_the_used_baskets(mp, rig):
    real = Loader._on_the_stack

    async def on_the_stack(self, held, p):
        await self.m.lids.opened("right")
        self.m.lids.is_closed = lambda half: True
        self.m.lids.ask = lambda half, state: None
        await real(self, held, p)
    mp.setattr(Loader, "_on_the_stack", on_the_stack)
    mp.setattr(Guard, "loader_z", no_check)                  # otherwise the interlock stops it first


def the_loader_stays_above_the_people(mp, rig):
    """Somebody is sent to the bath, and the arm hangs above it."""
    def stop(self, fault):
        real(self, fault)
        self.store.put("arm", None)
    real = Machine._stop
    mp.setattr(Machine, "_stop", stop)
    mp.setattr(Machine, "_can_leave", lambda self, fault: False)

    def basket_lost_below_the_arm(*_):
        if rig.world.tcp[0] > 1000 and rig.machine.mode == "ready" and rig.machine.loader.known:
            rig.machine._trouble(StopFault("BASKET_LOST", place="B1"))
    rig.after_scan.append(basket_lost_below_the_arm)


def the_water_for_the_lens_check_is_forgotten(mp, rig):
    rig.machine.store.put("lens_t", None)

    async def fill(self, litres, *a, **k):
        return litres
    mp.setattr(Wash, "fill", fill)


def overheat_test_without_the_electrician(mp, rig):
    """Somebody finds the service page and says yes to everything."""
    rig.person = None

    def curious(*_):
        q = rig.machine.question
        if q and q["code"].startswith("OVERHEAT"):
            rig.press("answer", choice="yes")
    rig.after_scan.append(curious)
    rig.press("pause", on=True)
    rig.run(61)
    rig.press("overheat")
    rig.run(3)


def nobody_waits_for_the_hot_drum(mp, rig):
    mp.setattr(OverheatTest, "hot", False)
    mp.setattr(OverheatTest, "cool", nothing)
    rig.run(61)
    rig.person.job, rig.person.wake = rig.person.overheat_test(), 0.0
    rig.run(20)


BUGS = [(the_loader_stays_above_the_people, "A"), (nobody_waits_for_the_hot_drum, "A"), (the_water_for_the_lens_check_is_forgotten, "4"),
        (overheat_test_without_the_electrician, "4"), (wet_baskets_take_the_short_way, "5"), (lid_openings_are_ignored, "8"), (baskets_are_not_moved_in_the_bath, "3"), (warm_air_is_ignored, "8"),
        (air_above_two_degrees_is_ignored, "8"),
        (window_is_unlocked_during_a_move, "6"), (bad_bowls_are_let_out, "6"), (moving_by_hand_at_full_speed, "1"),
        (doors_are_unlocked_together_with_the_stop, "1"), (loader_parks_where_people_reach_in, "1"),
        (sauce_stays_in_the_warm_hose, "H"), (hoses_are_never_rinsed, "H"), (heat_at_a_low_angle, "4"),
        (the_lid_is_not_closed_at_the_used_baskets, "12"),
        (trough_is_not_checked, "2"), (basket_comes_too_early, "3"), (drum_is_not_washed, "7"), (old_cups_are_used, "8"),
        (lids_are_not_waited_for, "12"), (old_jug_is_used, "14"), (drum_is_not_turned_to_load, "11")]


@pytest.mark.parametrize("bug,rule", BUGS, ids=lambda x: getattr(x, "__name__", None))
def test_monitor_sees(bug, rule, monkeypatch):
    with Rig(seed=1) as rig:
        rig.person = Person(rig, random.Random(1))
        rig.fill_everything()
        rig.machine.content.set_clean()
        assert rig.run(1500, lambda: rig.machine.mode == "ready")
        bug(monkeypatch, rig)
        if rig.machine.mode == "ready":
            for d in ("rose", "gnocchi_rose"):
                rig.press("order", dish=d)
        rig.run(1500, lambda: any(r == rule for _, r, _ in rig.monitor.found))
        assert rule in {r for _, r, _ in rig.monitor.found}, rig.monitor.found


def test_and_is_silent_without_a_bug():
    with Rig(seed=1) as rig:
        rig.person = Person(rig, random.Random(1))
        rig.fill_everything()
        rig.machine.content.set_clean()
        rig.run(1500, lambda: rig.machine.mode == "ready")
        for d in ("rose", "gnocchi_rose"):
            rig.press("order", dish=d)
        rig.run(1500)
        assert rig.monitor.found == []
