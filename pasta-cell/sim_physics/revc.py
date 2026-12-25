"""Rev C numbers the tests need.

The first block is what the coordinator gave or what config/machine.yaml says; the second block is MY ASSUMPTION until somebody measures it.
"""
from __future__ import annotations
import yaml
from geom import machine, RECIPES

M = machine()
BATH = dict(temp_c=float(M["bath"]["set_c"]), litres=8.0, heater_w=3000.0, places=len(M["bath"]["places"]), refill_g=float(M["bath"]["refill_ml_per_basket"]))
BASKET = dict(steel_kg=0.26, hole_mm=5.0, open_share=0.20, side_mm=60.0)
START_C = (3.0, 5.0)

ASSUMED = dict(
    thermostat_low_k=3.0,        # the bought cooker lets the water drop by up to this much before it heats again
    strokes=dict(mm=30.0, s=4.0),        # one up-and-down move of the basket in the water, if the loader does it
    drain_s=float(M["bath"]["drain"]["hold_s"]) + 3.0,       # lift, hold, two small shakes
    carry_s=9.0,                 # bath to drum
    water_carried_g=(15.0, 40.0),
)


def recipes():
    return yaml.safe_load(open(RECIPES))
