"""Break it on purpose. The rule: never crash, never serve bad food, always tell staff what to do."""
import random

import pytest
from helpers import Cook, build, run


def feed(ctl, n=6, keys=("alfredo", "tomato", "bolognese")):
    for i in range(n):
        ctl.place(keys[i % len(keys)])


def all_ready(ctl):
    return lambda: all(o.state == "ready" for o in ctl.orders)


def good(sim):
    for _, _, f in sim.served:
        assert not f.short and not f.double
        assert f.peak_c >= 75 and f.temp >= 75 and f.scorch < 1 and 0.9 <= f.doneness <= 1.25


def test_jammed_topping_is_handed_to_a_person_and_the_dish_still_goes_out():
    _, sim, ctl = build(("A",))
    sim.bridged["S2"] = 99
    ctl.place("tomato")
    assert run(sim, ctl, 600, until=lambda: sim.served)
    assert ctl.orders[0].by_hand == ["20 g mozzarella"] and "S2" in ctl.alerts
    sim.bridged["S2"] = 0
    ctl.refilled("S2")
    ctl.place("tomato")
    assert run(sim, ctl, 600, until=lambda: len(sim.served) == 2)
    assert ctl.orders[1].by_hand == [] and "S2" not in ctl.alerts and sim.violations == []


def test_a_light_jam_clears_itself():
    _, sim, ctl = build(("A",))
    sim.bridged["S2"] = 2
    ctl.place("tomato")
    assert run(sim, ctl, 600, until=lambda: sim.served)
    assert ctl.orders[0].by_hand == [] and sim.served[0][2].parts["mozzarella"] > 18


def test_portion_that_does_not_drop():
    _, sim, ctl = build(("A",))
    sim.lanes["A"].cells[1] = None               # the machine believes ravioli is in here
    ctl.place("ravioli_rosa")
    assert run(sim, ctl, 600, until=lambda: sim.served)
    assert sim.served[0][2].pasta == "ravioli" and sim.violations == []


@pytest.mark.parametrize("axis", ["basket", "tilt", "drawer", "carousel"])
def test_a_stuck_motor_stops_one_lane_and_the_other_finishes_the_work(axis):
    _, sim, ctl = build()
    feed(ctl)
    run(sim, ctl, 100)
    getattr(sim.lanes["A"], axis).stalled = True
    cook = Cook(sim, ctl)                        # someone still refills pasta when asked
    assert run(sim, ctl, 3000, until=all_ready(ctl), every=cook, dt=0.1), (ctl.alerts, ctl.log[-5:])
    assert ctl.lanes["A"].fault and not ctl.lanes["B"].fault
    assert sim.violations == []
    good(sim)
    getattr(sim.lanes["A"], axis).stalled = False
    sim.staff_clean("A")
    ctl.reset_lane("A")
    feed(ctl, 4)
    assert run(sim, ctl, 1500, until=all_ready(ctl), every=cook, dt=0.1)
    assert not ctl.lanes["A"].fault and sim.violations == []


def test_stuck_shuttle_then_repaired():
    _, sim, ctl = build()
    feed(ctl)
    run(sim, ctl, 100)
    sim.shuttle.stalled = True
    run(sim, ctl, 200)
    assert "shuttle" in ctl.alerts
    sim.shuttle.stalled = False
    ctl.reset_shuttle()
    for n in ("A", "B"):
        sim.staff_clean(n)
        ctl.reset_lane(n)
    assert run(sim, ctl, 2500, until=all_ready(ctl), every=Cook(sim, ctl), dt=0.1)
    assert sim.violations == []
    good(sim)


@pytest.mark.parametrize("seed", range(12))
def test_emergency_stop_at_any_moment(seed):
    _, sim, ctl = build(seed=seed)
    feed(ctl, 8, ("alfredo", "ravioli_rosa", "mac_cheese", "gnocchi_alfredo"))
    run(sim, ctl, random.Random(seed).uniform(5, 600))
    sim.safety_ok = False
    before = (sim.shuttle.pos, *(a.pos for ln in sim.lanes.values() for a in (ln.basket, ln.tilt, ln.drawer)))
    run(sim, ctl, 30)
    after = (sim.shuttle.pos, *(a.pos for ln in sim.lanes.values() for a in (ln.basket, ln.tilt, ln.drawer)))
    assert max(abs(a - b) for a, b in zip(before, after)) < 30      # nothing kept moving
    assert all(ln.power == 0 for ln in sim.lanes.values())
    sim.safety_ok = True
    run(sim, ctl, 5)
    assert all(ln.fault for ln in ctl.lanes.values())                # does not restart by itself
    for n in ("A", "B"):
        sim.staff_clean(n)
        ctl.reset_lane(n)
    cook = Cook(sim, ctl)
    assert run(sim, ctl, 4000, until=all_ready(ctl), every=cook, dt=0.1), (ctl.alerts, ctl.log[-6:])
    assert sim.violations == []
    good(sim)


def test_no_bowl_then_bowl():
    _, sim, ctl = build(("A",))
    sim.lanes["A"].bowl = None
    ctl.place("tomato")
    run(sim, ctl, 300)
    assert "A.bowl" in ctl.alerts and sim.violations == []
    from morano.sim import Food
    sim.lanes["A"].bowl = Food()
    assert run(sim, ctl, 100, until=lambda: sim.served)
    good(sim)


def test_a_dish_that_waited_too_long_is_thrown_away_and_cooked_again():
    from morano.sim import Food
    _, sim, ctl = build(("A",))
    sim.lanes["A"].bowl = None
    ctl.place("tomato")
    run(sim, ctl, 500)
    assert not sim.served and not ctl.lanes["A"].fault and "A.bowl" in ctl.alerts
    sim.lanes["A"].bowl = Food()
    assert run(sim, ctl, 60, until=lambda: "A.waste" in ctl.alerts)
    assert ctl.orders[0].state != "ready"
    assert run(sim, ctl, 900, until=lambda: ctl.orders[0].state == "ready")
    assert [fit for _, fit in ctl.poured["A"]] == [False, True]
    assert "A.waste" not in ctl.alerts and sim.violations == []


def test_slow_waiters_do_not_stop_the_lane():
    from helpers import service
    _, sim, ctl = service(hours=1.5, per_hour=10, lanes=("A",), seed=5, staff_delay=150.0)
    assert all(o.state == "ready" for o in ctl.orders) and not ctl.lanes["A"].fault and sim.violations == []


def test_soft_pasta_is_never_handed_over_without_a_warning():
    cfg, sim, ctl = build(("A",))
    ctl.m["cook"]["finish_s"] = 200                 # cheese step dragging on: the pasta sits in hot sauce
    ctl.place("tomato")
    assert run(sim, ctl, 1200, until=lambda: ctl.orders[0].state == "ready")
    assert ctl.orders[0].warn and any("TASTE IT" in x for _, x in ctl.log)


def test_warm_fridge_stops_orders_only_after_the_limit():
    _, sim, ctl = build(("A",))
    sim.fridge_c = 9
    run(sim, ctl, 600, dt=0.1)
    ctl.place("tomato")
    run(sim, ctl, 400, dt=0.1)
    with pytest.raises(ValueError):
        ctl.place("tomato")
    sim.fridge_c = 3
    run(sim, ctl, 5)
    ctl.place("tomato")


def test_dead_heater_never_serves_cold_food():
    _, sim, ctl = build(("A",))
    real = sim.lanes["A"].step
    def cold(dt):
        sim.lanes["A"].power = 0
        real(dt)
    sim.lanes["A"].step = cold
    ctl.place("bolognese")
    run(sim, ctl, 700)
    assert not sim.served and ctl.lanes["A"].fault


def test_food_thermometer_stuck_hot_never_serves_cold_food():
    _, sim, ctl = build(("A",))
    sim.frozen["A.drum.food_c"] = 85.0
    ctl.place("bolognese")
    run(sim, ctl, 700)
    good(sim)
    assert ctl.lanes["A"].fault


def test_wall_thermometer_stuck_cold_never_overheats_the_drum():
    _, sim, ctl = build(("A",))
    sim.frozen["A.drum.wall_c"] = 30.0
    ctl.place("alfredo")
    hottest = [0]
    run(sim, ctl, 700, every=lambda: hottest.__setitem__(0, max(hottest[0], sim.lanes["A"].wall_c)))
    good(sim)
    assert sim.violations == [] and hottest[0] < 200


def test_dead_topping_scale_does_not_bury_the_dish_in_cheese():
    _, sim, ctl = build(("A",))
    sim.frozen["cup.mass_g"] = 0.0
    ctl.place("tomato")
    run(sim, ctl, 500)
    for _, _, f in sim.served:
        assert f.parts.get("mozzarella", 0) < 30
    assert "shuttle" in ctl.alerts


def test_sauce_tank_runs_dry_although_the_count_says_it_is_full():
    _, sim, ctl = build(("A",))
    sim.tank["P1"] = 120.0
    ctl.place("alfredo")
    run(sim, ctl, 170)
    assert "P1" in ctl.alerts
    sim.tank["P1"] = 8000.0
    ctl.refilled("P1")
    assert run(sim, ctl, 400, until=lambda: sim.served)
    assert sim.served[0][2].parts["cream"] == pytest.approx(300, abs=20)
    good(sim)


def test_boiler_low_on_water():
    _, sim, ctl = build(("A",))
    sim.lanes["A"].level_ok = False
    run(sim, ctl, 5)
    assert "A.boiler" in ctl.alerts


@pytest.mark.parametrize("seed", range(8))
def test_power_up_with_every_motor_somewhere_unknown(seed):
    """Switched on after a power cut: arms, drawers and shuttle stand anywhere and do not know where."""
    _, sim, ctl = build()
    rng = random.Random(seed)
    sim.shuttle.pos = sim.shuttle.target = rng.uniform(-390, 390)
    for ln in sim.lanes.values():
        ln.basket.pos = ln.basket.target = rng.uniform(0, 170)
        ln.tilt.pos = ln.tilt.target = 80.0
        ln.drawer.pos = ln.drawer.target = rng.uniform(0, 400)
        ln.carousel.pos = ln.carousel.target = rng.uniform(0, 12)
    sim.safety_ok = False
    run(sim, ctl, 1)
    sim.safety_ok = True
    run(sim, ctl, 1)
    for n in ctl.lanes:
        ctl.reset_lane(n)
    feed(ctl, 4)
    assert run(sim, ctl, 1500, until=all_ready(ctl), every=Cook(sim, ctl), dt=0.1), ctl.alerts
    assert sim.violations == []
    good(sim)


def test_emergency_stop_does_not_restart_a_broken_shuttle():
    _, sim, ctl = build()
    feed(ctl)
    run(sim, ctl, 100)
    sim.shuttle.stalled = True
    run(sim, ctl, 200)
    sim.safety_ok = False
    run(sim, ctl, 5)
    sim.safety_ok, sim.shuttle.stalled = True, False
    run(sim, ctl, 30)
    assert "shuttle" in ctl.alerts and not sim.shuttle.homed       # it waits for a person
    ctl.reset_shuttle()
    run(sim, ctl, 30)
    assert sim.shuttle.homed


def test_dirty_portion_sensor_stops_the_lane_instead_of_piling_up_pasta():
    _, sim, ctl = build(("A",))
    sim.frozen["A.portion.seen"] = 0
    ctl.place("tomato")
    run(sim, ctl, 200)
    assert "light sensor" in ctl.lanes["A"].fault and not sim.served


def test_lid_opened_while_the_wheel_turns():
    _, sim, ctl = build(("A",))
    ctl.place("gnocchi_rosa")
    assert run(sim, ctl, 60, until=lambda: sim.lanes["A"].carousel.pos > 0.3)
    sim.lanes["A"].lid_closed = False
    run(sim, ctl, 20)
    sim.lanes["A"].lid_closed = True
    assert run(sim, ctl, 900, until=lambda: sim.served)
    assert sim.served[0][2].pasta == "gnocchi" and sim.violations == [] and not ctl.lanes["A"].fault


def test_reset_during_an_emergency_stop_is_refused():
    _, sim, ctl = build()
    run(sim, ctl, 20)
    sim.safety_ok = False
    run(sim, ctl, 2)
    with pytest.raises(ValueError):
        ctl.reset_lane("A")
    sim.safety_ok = True                         # released, but the controller has not seen it yet
    with pytest.raises(ValueError):
        ctl.reset_lane("A")


def test_a_lane_whose_program_died_says_so():
    _, sim, ctl = build(("A",))
    run(sim, ctl, 20)
    ctl.tasks = {k: t for k, t in ctl.tasks.items() if not k.startswith("A.")}
    run(sim, ctl, 3)
    assert "program" in ctl.lanes["A"].fault


def test_both_thermometers_stuck_never_overheats_the_drum():
    _, sim, ctl = build(("A",))
    ctl.place("alfredo")
    assert run(sim, ctl, 400, until=lambda: ctl.orders[0].state == "sauce")
    run(sim, ctl, 5)
    for tag in ("A.drum.wall_c", "A.drum.food_c"):
        sim.frozen[tag] = sim.get(tag)
    run(sim, ctl, 60)
    assert "thermometer is stuck" in ctl.lanes["A"].fault and sim.violations == []


@pytest.mark.parametrize("sensor", ["bowl.present", "bowl.empty"])
def test_one_dirty_bowl_sensor_never_makes_a_spill(sensor):
    _, sim, ctl = build(("A",))
    sim.frozen[f"A.{sensor}"] = True
    feed(ctl, 3)
    ln = sim.lanes["A"]
    assert run(sim, ctl, 600, until=lambda: ctl.lanes["A"].drum_busy and ln.drawer.pos == ln.drawer.target == 0)
    ln.bowl = None                               # and someone takes the bowl while the drawer is out
    sim.staff_bring_bowl = False
    run(sim, ctl, 1500, dt=0.1)
    assert sim.violations == []


def test_a_slow_basket_stops_the_lane_because_pasta_fell_beside_the_drum():
    _, sim, ctl = build(("A",))
    real = sim.set
    sim.set = lambda tag, v: real(tag, 40 if tag == "A.basket.speed" else v)
    ctl.place("tomato")
    run(sim, ctl, 500)
    assert "too slowly" in ctl.lanes["A"].fault and not sim.served


def test_big_toppings_come_in_two_cups_and_nothing_heaps_over_the_rim():
    _, sim, ctl = build(("A",))
    trips = []
    real = sim.set
    sim.set = lambda tag, v: (trips.append(sum(sim.cup.values())) if tag == "cup.open" and v and sim.cup else None, real(tag, v))
    o = ctl.place("mac_cheese", extras=("chestnuts", "extra_mozzarella"))
    assert run(sim, ctl, 900, until=lambda: sim.served) and sim.violations == []
    assert len(trips) == 3 and abs(o.dosed["cheddar"] - 180) < 6
    good(sim)


# -- found by the safety review of 24 Dec 2026 --------------------------------------------------------

def test_the_boiler_keeps_itself_full_all_evening():
    from helpers import service
    lowest = [9e9]
    def tweak(sim, ctl):
        real = sim.lanes["A"].step
        sim.lanes["A"].step = lambda dt: (real(dt), lowest.__setitem__(0, min(lowest[0], sim.lanes["A"].water_g)))
    _, sim, ctl = service(hours=3, per_hour=14, lanes=("A",), seed=7, tweak=tweak)
    assert lowest[0] > 6300 and sim.violations == [] and all(o.state == "ready" for o in ctl.orders)


def test_a_dry_tap_switches_the_boiler_off_before_it_runs_dry():
    _, sim, ctl = build(("A",))
    ln = sim.lanes["A"]
    real = sim.set
    sim.set = lambda tag, v: None if tag == "A.boiler.fill" else real(tag, v)      # no water comes
    run(sim, ctl, 5400, dt=0.1)
    assert "A.fill" in ctl.alerts and "A.boiler" in ctl.alerts and ln.boil_set == 0 and ln.water_g > 4000
    ctl.place("tomato")
    run(sim, ctl, 60)
    assert ctl.orders[0].state == "queued"                    # no pasta into a boiler that is low
    sim.set = real
    ctl.boiler_checked("A")
    assert run(sim, ctl, 900, until=lambda: sim.served) and sim.violations == []


def test_a_float_that_sticks_low_cannot_flood_the_boiler():
    _, sim, ctl = build(("A",))
    sim.frozen["A.boiler.full"] = False
    run(sim, ctl, 3600, dt=0.1)
    assert "A.fill" in ctl.alerts and sim.lanes["A"].water_g < 8200 and sim.violations == []


def test_the_drawer_waits_for_the_green_button():
    _, sim, ctl = build(("A",))
    ln, real = sim.lanes["A"], sim.get
    sim.get = lambda tag: 0 if tag == "A.bowl.presses" else real(tag)              # nobody presses
    moved = [0]
    ctl.place("tomato")
    run(sim, ctl, 340, every=lambda: moved.__setitem__(0, max(moved[0], ln.drawer.pos)))
    assert moved[0] == 0 and "green button" in ctl.alerts["A.bowl"] and not sim.served
    sim.get = real
    assert run(sim, ctl, 60, until=lambda: ln.drawer.pos > 390)


def test_the_drawer_lets_go_of_a_hand():
    _, sim, ctl = build(("A",))
    ln = sim.lanes["A"]
    ctl.place("tomato")
    assert run(sim, ctl, 600, until=lambda: ln.drawer.pos > 100)
    ln.drawer.stalled, t = True, sim.t
    assert run(sim, ctl, 10, until=lambda: ln.drawer.target < ln.drawer.pos)       # opens again
    assert sim.t - t < 4
    run(sim, ctl, 10)
    assert "drawer" in ctl.lanes["A"].fault and ln.drawer.target == ln.drawer.pos  # and stops pushing
    assert not sim.served and sim.violations == []


def test_the_drawer_stands_still_while_the_wheel_lid_is_open():
    _, sim, ctl = build(("A",))
    ln = sim.lanes["A"]
    ctl.place("tomato")
    assert run(sim, ctl, 600, until=lambda: ln.drawer.pos > 100)
    ln.lid_closed = False
    run(sim, ctl, 0.2)
    here = ln.drawer.pos
    run(sim, ctl, 30)
    assert ln.drawer.pos == here and not sim.served
    ln.lid_closed = True
    assert run(sim, ctl, 100, until=lambda: sim.served) and sim.violations == []


@pytest.mark.parametrize("seed", range(4))
def test_a_refill_break_throws_no_food_away(seed):
    _, sim, ctl = build(seed=seed)
    feed(ctl, 8)
    cook = Cook(sim, ctl)
    run(sim, ctl, random.Random(seed).uniform(20, 400), every=cook)
    ctl.plan_break()
    assert run(sim, ctl, 900, until=lambda: "refill" in ctl.alerts, every=lambda: None)
    sim.refill_door = True
    run(sim, ctl, 60)
    sim.refill_door = False
    run(sim, ctl, 20)
    assert "start" in ctl.alerts and not sim.shuttle.homed and not sim.lanes["A"].basket.homed    # nothing moves by itself
    ctl.start(filled=True)
    assert run(sim, ctl, 2500, until=all_ready(ctl), every=cook, dt=0.1)
    assert not any(o.note for o in ctl.orders) and sim.violations == [] and "start" not in ctl.alerts
    good(sim)


def test_after_switching_on_nothing_moves_until_someone_has_looked_inside():
    _, sim, ctl = build()
    ctl.stop_all(know_food=False)
    sim.lanes["A"].basket.pos = sim.lanes["A"].basket.target = 20.0
    run(sim, ctl, 60)
    assert sim.lanes["A"].basket.pos == 20.0 and "food inside" in ctl.lanes["A"].fault
    ctl.start()                                               # not enough for a lane that may hold food
    run(sim, ctl, 5)
    assert sim.lanes["A"].basket.pos == 20.0


def test_low_toppings_ask_for_a_refill_break():
    _, sim, ctl = build(("A",))
    ctl.stock["S3"] = 100.0
    run(sim, ctl, 3)
    assert "mushrooms" in ctl.alerts["toppings"]
    ctl.plan_break()
    run(sim, ctl, 3)
    assert "toppings" not in ctl.alerts and "refill" in ctl.alerts
    ctl.place("tomato")
    run(sim, ctl, 30)
    assert ctl.orders[0].state == "queued"
    ctl.start(filled=True)
    assert run(sim, ctl, 600, until=lambda: sim.served) and "toppings" not in ctl.alerts
