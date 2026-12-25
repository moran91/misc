"""Sweeps for test B (tumbling).  Every stage adds its table to results/b_tumble.json.

    python3 b_campaign.py             all stages
    python3 b_campaign.py angle       only this one
"""
from __future__ import annotations
import json, os, sys, time
import b_tumble as b
from geom import HERE

OUT = os.path.join(HERE, "results", "b_tumble.json")


def save(stage, table, note):
    d = json.load(open(OUT)) if os.path.exists(OUT) else {}
    d[stage] = dict(note=note, cases=table)
    json.dump(d, open(OUT, "w"), indent=1)


def go(stage, cases, n, note):
    raw = b.campaign(cases, n)
    t = {k: b.summarise(r) for k, r in raw.items()}
    for k, r in t.items():                          # turns of the drum until both mixing scores reach 90 %
        a, c = r["t90_front_back_s"], r["t90_top_bottom_s"]
        r["turns_to_90"] = None if a is None or c is None else round(max(a, c) * cases[k]["rpm"] / 60, 1)
    save(stage, t, note)


def stage_speed(n=4):
    cs = {f"penne 580 g, {r} rpm": dict(load="d_penne", rpm=float(r)) for r in (5, 8, 12, 18, 25, 30)}
    cs |= {f"ravioli 477 g, {r} rpm": dict(load="d_ravioli", rpm=float(r)) for r in (5, 8, 12, 18)}
    go("speed", cs, n, "drum at 25 deg, 3 blades of 25 mm")


def stage_angle(n=4):
    cs = {f"penne 580 g, 18 rpm, {a} deg": dict(load="d_penne", rpm=18.0, deg=float(a)) for a in (20, 35, 45)}
    cs |= {f"ravioli 477 g, 8 rpm, {a} deg": dict(load="d_ravioli", rpm=8.0, deg=float(a)) for a in (20, 35, 45)}
    go("angle", cs, n, "3 blades; 25 deg is in the speed table")


def stage_ribs(n=4):
    cs = {"penne 580 g, 18 rpm, 25 deg, no blades": dict(load="d_penne", rpm=18.0, ribs=0), "penne 580 g, 18 rpm, 45 deg, no blades": dict(load="d_penne", rpm=18.0, deg=45.0, ribs=0),
          "ravioli 477 g, 8 rpm, 25 deg, no blades": dict(load="d_ravioli", rpm=8.0, ribs=0)}
    go("blades", cs, n, "smooth drum")


def stage_spill(n=6):
    cs = {f"753 g, 30 rpm, {a} deg": dict(load="d_big", rpm=30.0, deg=float(a), turns=4.0) for a in (15, 20, 25)}
    go("spill", cs, n, "biggest dish at top speed")


STAGES = dict(speed=stage_speed, angle=stage_angle, blades=stage_ribs, spill=stage_spill)
if __name__ == "__main__":
    for s in sys.argv[1:] or list(STAGES):
        t = time.time()
        print(f"--- {s}", flush=True)
        STAGES[s]()
        print(f"--- {s} done in {time.time()-t:.0f} s", flush=True)
