"""Paths, timing and planning: pure functions, many random cases."""

import random

import pytest

from pasta_cell import config
from pasta_cell.planner import STILL_MM, Geometry, plan
from pasta_cell.schedule import best_start, dip_window


@pytest.fixture(scope="module")
def g():
    return Geometry.from_config(config.load())


def walk(here, steps):
    x, y, z = here
    for s in steps:
        x0, y0, z0 = x, y, z
        if s[0] == "z":
            z = s[1]
        else:
            x, y = s[1:]
        yield (x0, y0, z0), (x, y, z)


def test_random_paths_keep_the_rules(g):
    r = random.Random(7)
    places = list(g.places.values())
    for _ in range(3000):
        a, b = r.choice(places), r.choice(places)
        start = (a.x, a.y, r.choice((a.free_z, g.travel_z, g.hover_z)))
        goal = (b.x, b.y, max(b.free_z, b.pick_z)) if r.random() < 0.7 else (g.pour_x, g.pour_y, g.pour_z)
        lids_open = r.random() < 0.5
        steps = plan(g, start, goal, low=lambda x0, x1: lids_open)
        end = start
        for p, q in walk(start, steps):
            end = q
            sideways = abs(p[0] - q[0]) + abs(p[1] - q[1])
            if sideways > STILL_MM:
                assert q[2] >= g.hover_z - 0.1                                      # rule 5
                if not lids_open or max(p[0], q[0]) > g.rack_x_max:
                    assert q[2] >= g.travel_z - 0.1
                if max(p[0], q[0]) > g.zone_x + 1:                                    # cook head: only straight in and out
                    assert abs(p[1] - q[1]) < 0.6 and g.zone_y[0] <= q[1] <= g.zone_y[1]
        assert end == pytest.approx(goal, abs=0.6)


def test_wet_baskets_never_pass_over_the_jug(g):
    r = random.Random(8)
    ends = [(p.x, p.y, g.travel_z) for p in g.places.values() if p.area in ("bath", "used")] \
        + [(g.pour_x, g.pour_y, g.pour_z), (g.gate_x, g.pour_y, g.travel_z), (100.0, 140.0, g.travel_z)]
    for _ in range(2000):
        a, b = r.choice(ends), r.choice(ends)
        end = a
        for p, q in walk(a, plan(g, a, b, wet=True)):
            end = q
            for i in range(41):                                                   # rule 5, second half
                x, y = (p[j] + (q[j] - p[j]) * i / 40 for j in (0, 1))
                if 1055.5 < x < 1284.5:
                    assert abs(y - 440) < 1, (a, b)
            if abs(p[1] - q[1]) > 1 and max(p[0], q[0]) > 1285:
                assert 1300 <= p[0] <= 1400 and 1300 <= q[0] <= 1400
            if abs(p[0] - q[0]) + abs(p[1] - q[1]) > STILL_MM:
                assert q[2] >= g.travel_z - 0.1
        assert end == pytest.approx(b, abs=0.6)


def test_every_place_of_the_machine_is_reachable(g):
    m = config.load().machine
    for p in g.places.values():
        for axis, v in (("x", p.x), ("y", p.y), ("z", p.pick_z)):
            lo = m["axes"][axis].get("world_offset", 0) + m["axes"][axis]["min"]
            hi = m["axes"][axis].get("world_offset", 0) + m["axes"][axis]["max"]
            assert lo <= v <= hi, (p.name, axis)


def test_trip_fits_between_other_work():
    assert best_start(0, 0, 50, 10, []) == 50
    assert best_start(0, 0, 50, 10, [(45, 70)]) == 35                    # rather earlier
    assert best_start(0, 40, 50, 10, [(45, 70)]) == 70                   # earlier is not allowed: afterwards
    assert best_start(60, 0, 50, 10, []) == 60                           # already late: at once


def test_dip_ends_when_the_sauce_is_hot():
    earliest, due = dip_window(need=300, way=20, trip=25, dip_s=90, dip_max_s=180, spare=5, reserve=40)
    assert due == 300 - 20 - 90 - 5 - 25 and earliest < due
    assert (300 - 20) - (earliest + 25) <= 180                           # even the earliest start keeps the maximum
