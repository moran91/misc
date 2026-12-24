"""Whole evenings with random orders, jams and people who react slowly."""
from multiprocessing import Pool

import pytest
from helpers import service
from report import grade


def evening(job):
    return grade(*service(**job))


def check(g, wait_p90):
    assert g["ready"] == g["orders"]
    assert g["crashes_spills"] == {} and g["lane_faults"] == []
    assert g["overcooked"] == g["undercooked"] == g["scorched"] == 0
    assert g["peak_min_c"] >= 80 and g["temp_min_c"] >= 75
    assert g["wait_p90_min"] < wait_p90


def test_two_lanes_at_25_orders_an_hour():
    with Pool(4) as pool:
        for g in pool.map(evening, [dict(per_hour=25, seed=s) for s in range(101, 109)]):
            check(g, 15)


def test_one_lane_at_11_orders_an_hour():
    with Pool(4) as pool:
        for g in pool.map(evening, [dict(per_hour=11, lanes=("A",), seed=s) for s in range(201, 209)]):
            check(g, 20)


def test_bad_nights_with_random_faults_on_top_of_each_other():
    from chaos import night
    with Pool(4) as pool:
        for r in pool.map(night, range(500, 512)):
            assert r["ready"] == r["orders"] and r["bad"] == [], r
            assert all("two portions" in v for _, v in r["violations"]), r["violations"]
