"""Random-trial campaigns for test A.  Every stage adds its table to results/a_tip.json.

    python3 a_campaign.py              all stages (about 1.5 h on 4 cores)
    python3 a_campaign.py sticky clump only these

Same random draws (friction, stickiness, position errors, filling) for every case of a stage, so differences come from the change.
"""
from __future__ import annotations
import json, os, sys, time
import numpy as np
import a_tip as a
from geom import HERE

OUT = os.path.join(HERE, "results", "a_tip.json")
FOODS = ("penne", "penne_tomato", "ravioli", "gnocchi", "ragu", "big")
KNOCK = dict(knock=120.0, knocks=3, shakes=0)
VIB = dict(vib_g=5.0, vib_hz=50.0, vib_t=1.5, shakes=0, dt=0.001)


def save(stage, table, note):
    d = json.load(open(OUT)) if os.path.exists(OUT) else {}
    d[stage] = dict(note=note, cases=table)
    json.dump(d, open(OUT, "w"), indent=1)


def stage_revA(n=40):
    s, _ = a.campaign({f: dict(rev="A", load=f) for f in ("penne", "ravioli", "gnocchi", "ragu")}, n)
    save("revA", s, "old design: cup tips to the front at Y90 Z1400 over the lip of the drum at +45")


def stage_normal(n=60):
    s, _ = a.campaign({f: dict(load=f) for f in FOODS}, n)
    save("revB_normal", s, "spec rev B, pasta rinsed or lightly oiled (stick force 1-30 mN per touching point)")


def stage_sticky(n=60):
    s, _ = a.campaign({f: dict(load=f) for f in FOODS}, n, "sticky")
    save("revB_sticky", s, "spec rev B, pasta neither rinsed nor oiled (30-150 mN per touching point)")


def stage_cheese(n=24):
    c = {"spec (3 shakes of 12 deg)": {}, "3 knocks": KNOCK, "vibration 5 g at 50 Hz, 1.5 s": VIB, "vibration 10 g at 100 Hz, 1.5 s": dict(VIB, vib_g=10.0, vib_hz=100.0)}
    t = {}
    for st in ("normal", "sticky"):
        s, _ = a.campaign({f"cheese30, {k} [{st}]": dict(load="cheese30", cup="finish", **v) for k, v in c.items()}, n, st)
        t.update(s)
        save("cheese", t, "30 g grated cheese in the finish cup; stick force scaled with piece size (normal 0.5-13 mN, sticky 13-68 mN per touching point)")


def stage_clump(n=12):
    """the whole portion set into 1 or 3 lumps, glued to the pan"""
    t = {}
    for load, lumps in (("penne", 1), ("penne", 3), ("ravioli", 1)):
        c = {}
        for pull in (3.0, 6.0, 12.0, 25.0):
            for nm, fix in (("spec shakes", {}), ("3 knocks", KNOCK), ("vibration 5 g", VIB)):
                c[f"{load}, {lumps} lump(s), glued with {pull:.0f} N, {nm}"] = dict(load=load, clump=lumps, clump_frac=0.85, clump_pull=pull, **fix)
        s, _ = a.campaign(c, n)
        t.update(s)
        save("clump", t, "lumps glued to the pan wall with the given total pull-off force; the portion weighs 2-3 N; the glue is brittle: after 1 mm of movement only the normal stickiness is left")


def stage_remedy(n=24):
    """sticky pasta: which remedy helps?"""
    c = {"spec (145 deg, 3 shakes of 12 deg)": {}, "tilt 160": dict(tilt=160), "8 shakes": dict(shakes=8),
         "3 knocks at 60 deg/s": dict(knock=60.0, knocks=3, shakes=0), "3 knocks at 120 deg/s": KNOCK, "tilt 160 + 3 knocks": dict(KNOCK, tilt=160),
         "vibration 5 g, 1.5 s": VIB}
    t = {}
    for load in ("penne_tomato", "ravioli"):
        s, _ = a.campaign({f"{load}: {k}": dict(load=load, **v) for k, v in c.items()}, n, "sticky")
        t.update(s)
        save("remedy", t, "sticky pasta, one change at a time")


def stage_speed(n=16):
    c = {f"tilt speed {v} deg/s": dict(load="penne_tomato", vt=v) for v in (45, 80, 120, 180, 240)}
    c |= {f"tilt angle {v} deg": dict(load="penne_tomato", tilt=v) for v in (115, 125, 135, 155, 165)}
    s, _ = a.campaign(c, n)
    save("speed_angle", s, "normal pasta")


def stage_position(n=12):
    c = {}
    for v in (-40, -30, -20, 20, 30, 40):
        c[f"Y {v:+d} mm"] = dict(load="penne_tomato", dy=v / 1000)
    for v in (15, 30, 45):
        c[f"X {v:+d} mm"] = dict(load="penne_tomato", dx=v / 1000)
    for v in (-30, 30, 60):
        c[f"Z {v:+d} mm"] = dict(load="penne_tomato", dz=v / 1000)
    for v in (45, 50, 55, 65, 70, 75):
        c[f"drum at {v} deg"] = dict(load="penne_tomato", load_deg=v)
    s, _ = a.campaign(c, n)
    save("position", s, "fixed error in one direction, normal pasta with tomatoes; the other directions keep their random +-10 mm")


def stage_threshold(n=20):
    """how sticky may the pasta be?  same stick force for pasta on pasta and pasta on pan"""
    c = {}
    for load in ("penne_tomato", "ravioli"):
        for mn in (5, 15, 25, 40, 60, 100):
            c[f"{load}, {mn} mN per touching point"] = dict(load=load, a_ff=mn / 1000, a_cup=mn / 1000)
    s, _ = a.campaign(c, n)
    save("threshold", s, "a penne (37 mN, 2 points) hangs under a flat steel plate from 18 mN per point on, a ravioli (164 mN, 4 points) from about 41 mN")


def stage_long(n=8):
    s, _ = a.campaign({"long pasta, two nests [normal]": dict(load="long")}, n)
    t, _ = a.campaign({"long pasta, two nests [sticky]": dict(load="long")}, n, "sticky")
    save("long_pasta", {**s, **t}, "24 jointed strands of 24 cm (each stands for about 5 fettuccine), 280 g")


def stage_final(n=40):
    """new random draws, never used for a decision, with the proposed nozzle positions"""
    s, _ = a.campaign({f: dict(load=f, posts="proposed") for f in FOODS}, n, first=1000)
    save("final", s, "spec rev B tip position, proposed nozzle positions, oiled or rinsed pasta, fresh random draws")


STAGES = dict(revA=stage_revA, normal=stage_normal, sticky=stage_sticky, cheese=stage_cheese, clump=stage_clump, remedy=stage_remedy, speed=stage_speed, position=stage_position, threshold=stage_threshold, long=stage_long, final=stage_final)

if __name__ == "__main__":
    for s in sys.argv[1:] or list(STAGES):
        t = time.time()
        print(f"--- {s}", flush=True)
        STAGES[s]()
        print(f"--- {s} done in {time.time()-t:.0f} s", flush=True)
