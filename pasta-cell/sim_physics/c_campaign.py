"""Random-trial campaigns for test C.  Every stage adds its table to results/c_pour.json.

    python3 c_campaign.py             all stages
    python3 c_campaign.py design      only this one
"""
from __future__ import annotations
import json, os, sys, time
import numpy as np
import c_pour as c
from geom import HERE, Funnel
from dataclasses import asdict

OUT = os.path.join(HERE, "results", "c_pour.json")


def shape(y=0.245, y_front=0.135, y_rear=0.355, front=0.985, rear=None, out=0.855, d=0.150, lx=0.300):
    return dict(y=y, front=round(y - y_front, 4), back=round(y_rear - y, 4), top_z=front, rear_top_z=rear, out_z=out, out_d=d, lx=lx)


SPEC = shape()
SHIFT = shape(y=0.165, y_front=0.055, y_rear=0.275)                                   # spec funnel, just 80 mm further to the front
NEW = shape(y=0.165, y_front=0.030, y_rear=0.330, front=0.985, rear=0.890)            # longer, low at the back so the swinging drum clears it
NEW_LOW = shape(y=0.165, y_front=0.030, y_rear=0.330, front=0.985, rear=0.890, out=0.795)       # and deck 60 mm lower
DROP = 0.060


def save(stage, table, note):
    d = json.load(open(OUT)) if os.path.exists(OUT) else {}
    d[stage] = dict(note=note, cases=table)
    json.dump(d, open(OUT, "w"), indent=1)


def gap(F, dy=0.0):
    f = Funnel(**F)
    g, b = c.funnel_clearance(f, dy=dy)
    return dict(gap_mm=float(g), at_drum_deg=float(b))


def stage_spec(n=12):
    s, _ = c.campaign({l: dict(load=l, _funnel=SPEC) for l in ("d_penne", "d_ravioli", "d_gnocchi", "d_dry", "d_big")}, n)
    save("spec", s, "funnel and bowl as in the spec: outlet Y245, inlet Y135-355, top Z985")


def stage_design(n=16):
    t = {}
    for nm, F, kw in (("spec funnel", SPEC, {}), ("spec funnel 80 mm further to the front", SHIFT, {}), ("long low funnel at Y165", NEW, {}),
                      ("long low funnel at Y165, deck 60 mm lower", NEW_LOW, dict(deck_drop=DROP))):
        s, _ = c.campaign({nm: dict(load="d_penne", _funnel=F, **kw)}, n)
        s[nm]["clearance_to_swinging_drum"] = gap(F)
        print("     clearance", s[nm]["clearance_to_swinging_drum"], flush=True)
        t.update(s)
        save("design", t, "which funnel catches the food")


BASE = dict(_funnel=NEW_LOW, deck_drop=DROP, sleeve=0.160, rpm_after=12.0, hold=4.0)
FINAL = dict(BASE)
DISHES = ("d_penne", "d_ravioli", "d_gnocchi", "d_dry", "d_big")
FAST = dict(condim=3)               # no spinning friction in the contacts: twice as fast; used for sweeps, never for the final check


def stage_sleeve(n=16):
    s, _ = c.campaign({"new funnel, deck 60 mm lower, no sleeve": dict(load="d_penne", **dict(BASE, sleeve=0.0)),
                       "new funnel, deck 60 mm lower, sleeve 160 mm": dict(load="d_penne", **BASE),
                       "new funnel, spec deck height, sleeve 160 mm": dict(load="d_penne", **dict(BASE, _funnel=NEW, deck_drop=0.0)),
                       "spec funnel 80 mm to the front, sleeve 160 mm": dict(load="d_penne", **dict(BASE, _funnel=SHIFT, deck_drop=0.0))}, n)
    save("sleeve", s, "short tube on the trough slide that closes the gap between funnel and bowl; drum turns at 12 rpm for 4 s after tipping")


def stage_stuck(n=10):
    """1 pour in 12 kept 300 g in the drum: what gets it out?  Drum wall stickier than in most random draws"""
    t = {}
    for a, todo in ((0.020, (2, 3, 4, 0, 1)), (0.030, (3, 4))):
        v = (("-45 deg, 12 rpm for 4 s", {}), ("-60 deg, 12 rpm for 4 s", dict(pour_deg=-60)), ("-45 deg, 20 rpm for 8 s", dict(rpm_after=20.0, hold=8.0)),
             ("-60 deg, 20 rpm for 8 s", dict(pour_deg=-60, rpm_after=20.0, hold=8.0)), ("-75 deg, 20 rpm for 8 s", dict(pour_deg=-75, rpm_after=20.0, hold=8.0)))
        s, _ = c.campaign({f"wall holds {a*1000:.0f} mN per point, {v[i][0]}": dict(load="d_penne", a_drum=a, **{**BASE, **FAST, **v[i][1]}) for i in todo}, n)
        t.update(s)
        save("stuck", t, "pasta that sticks to the drum wall (a penne weighs 37 mN and touches with 2 points; random draws use 2-30 mN)")


def stage_final(n=30):
    """new random draws that were not used for any decision"""
    s, _ = c.campaign({l: dict(load=l, **FINAL) for l in DISHES}, n, first=1000)
    save("final", s, f"proposed funnel, sleeve, deck and pour sequence {({k: v for k, v in FINAL.items() if k != '_funnel'})}; fresh random draws")


def stage_long(n=6):
    s, _ = c.campaign({"d_long": dict(load="d_long", **FINAL)}, n)
    save("long_pasta", s, "24 jointed strands of 24 cm + 130 sauce balls")


def stage_error(n=12):
    cs = {"no extra error": dict(load="d_penne", **FINAL, **FAST)}
    for v in (-25, 25):
        cs[f"drum lip {v:+d} mm in depth"] = dict(load="d_penne", _add_dy=v / 1000, **FINAL, **FAST)
    cs["drum lip 25 mm sideways"] = dict(load="d_penne", _add_dx=0.025, **FINAL, **FAST)
    for v in (-12, 12):
        cs[f"bowl {v:+d} mm in depth"] = dict(load="d_penne", bowl_dy=v / 1000, **FINAL, **FAST)
    s, _ = c.campaign(cs, n)
    save("error", s, "one systematic error on top of the random ones (depth + = to the back)")


def stage_sweep(n=12):
    cs = {}
    for d in (0.110, 0.130):
        cs[f"outlet {d*1000:.0f} mm"] = dict(load="d_penne", **dict(FINAL, _funnel=dict(NEW_LOW, out_d=d), sleeve=d + 0.010), **FAST)
    cs["pour angle -30 deg"] = dict(load="d_penne", **{**FINAL, **FAST, "pour_deg": -30})
    cs["pour angle -45 deg"] = dict(load="d_penne", **{**FINAL, **FAST, "pour_deg": -45})
    cs["drum turns 12 rpm from the start"] = dict(load="d_penne", rpm=12.0, **FINAL, **FAST)
    cs["tilts at 30 deg/s"] = dict(load="d_penne", tilt_dps=30.0, **FINAL, **FAST)
    s, _ = c.campaign(cs, n)
    save("sweep", s, "final design, one change at a time")


STAGES = dict(spec=stage_spec, design=stage_design, sleeve=stage_sleeve, stuck=stage_stuck, error=stage_error, sweep=stage_sweep, final=stage_final, long=stage_long)
if __name__ == "__main__":
    for s in sys.argv[1:] or list(STAGES):
        t = time.time()
        print(f"--- {s}", flush=True)
        STAGES[s]()
        print(f"--- {s} done in {time.time()-t:.0f} s", flush=True)
