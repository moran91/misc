"""Rev C, question 3: funnel shape and pour programme.  Same model as c_pour.py; every stage adds its table to results/rc_pour.json.

    python3 rc_pour.py landing        where the food falls when nothing is under the drum, for several drum speeds
    python3 rc_pour.py base design final ...
"""
from __future__ import annotations
import json, os, sys, time
import numpy as np
import c_pour as c
from c_campaign import FAST
from geom import HERE, Funnel

OUT = os.path.join(HERE, "results", "rc_pour.json")
PCT = (0.2, 5, 50, 95, 99.8)
DISHES = ("d_penne", "d_ravioli", "d_gnocchi", "d_dry", "d_big")


def shape(y=0.245, y_front=0.060, y_rear=0.345, front=0.985, rear=0.890, out=0.855, d=0.140, square=True, lx=0.300):
    return dict(y=y, front=round(y - y_front, 4), back=round(y_rear - y, 4), top_z=front, rear_top_z=rear, out_z=out, out_d=d, lx=lx, square=square)


SPEC = shape()                       # rev C spec: inlet X +-150, Y 60..345, Z 985 in front and 890 at the back, outlet 140 x 140 at Y 245, Z 855


def save(stage, table, note):
    d = json.load(open(OUT)) if os.path.exists(OUT) else {}
    d[stage] = dict(note=note, cases=table)
    json.dump(d, open(OUT, "w"), indent=1)


def _land(a):
    tag, over = a
    try:
        r = c.landing(over)
        return tag, r["R"], r["masses"]
    except Exception as e:
        print("   landing run failed:", repr(e), flush=True)
        return tag, None, None


def stage_landing(n=8):
    from multiprocessing import Pool
    cases = {}
    for rpm in (0, 8, 18):
        for i in range(n):
            p = c.sample(200 + i)
            for k in ("dx", "dy", "bowl_dx", "bowl_dy"):
                p[k] = 0.0
            p.update(load=("d_penne", "d_ravioli", "d_gnocchi", "d_penne")[i % 4], rpm=float(rpm) * (1 if i % 8 < 4 else -1), hold=3.0, **FAST)
            cases.setdefault(f"drum turns at {rpm} rpm", []).append(p)
    jobs = [(k, p) for k, v in cases.items() for p in v]
    got = {k: [] for k in cases}
    t = {}
    with Pool(4) as pool:
        for tag, R, m in pool.imap_unordered(_land, jobs, chunksize=1):
            got[tag].append((R, m))
            if len(got[tag]) == n:
                ok = [(R, m) for R, m in got[tag] if R is not None]
                R = np.concatenate([R for R, _ in ok])
                w = np.concatenate([m for _, m in ok])
                row = {}
                for k, z in enumerate(c.PLANES):
                    g = ~np.isnan(R[:, k, 0])
                    def pc(v, ww):
                        o = np.argsort(v)
                        q = np.cumsum(ww[o]) / ww.sum() * 100
                        return [round(float(np.interp(p, q, v[o])) * 1000) for p in PCT]
                    row[f"Z{z*1000:.0f}"] = dict(Y_mm=pc(R[g, k, 1], w[g]), X_abs_mm=pc(np.abs(R[g, k, 0]), w[g]), fell_through_share=round(float(w[g].sum() / w.sum()), 3))
                row["drum_angle_when_food_leaves"] = [round(float(np.nanpercentile(R[:, 1, 2], p))) for p in PCT]
                t[tag] = row
                print(tag, json.dumps(row), flush=True)
                save("landing", t, f"mass percentiles {PCT} of all pieces and sauce balls, {n} pours each (penne, ravioli, gnocchi), nothing under the drum")


STOP_THEN_TURN = dict(rpm=0.0, rpm_after=20.0, hold=8.0)               # drum stands still while it tips, then turns
KEEP_TURNING = dict(rpm=18.0, rpm_after=18.0, hold=8.0)
ROUND = shape(d=0.150, square=False)


def stage_base(n=16):
    """the rev C spec as it is written, and one change at a time"""
    t = {}
    for nm, F, kw in (("spec funnel, drum keeps turning at 18 rpm while it tips", SPEC, KEEP_TURNING),
                      ("spec funnel, drum stands still while it tips, then 20 rpm for 8 s", SPEC, STOP_THEN_TURN),
                      ("spec funnel, still, then 20 rpm, curved plate behind the bowl (half tube 160 mm on the trough slide)", SPEC, dict(STOP_THEN_TURN, sleeve=0.160, sleeve_part="rear", sleeve_gap=0.008)),
                      ("round outlet 150 mm, still, then 20 rpm, full tube 160 mm on the trough slide", ROUND, dict(STOP_THEN_TURN, sleeve=0.160, sleeve_gap=0.008))):
        s, _ = c.campaign({nm: dict(load="d_penne", _funnel=F, **kw, **FAST)}, n)
        t.update(s)
        save("base", t, f"rev C funnel: inlet X +-150, Y 60..345, Z 985 in front, 890 at the back, outlet at Y 245 Z 855; bowl rim Z 750; {n} random pours of penne each")


STAGES = dict(landing=stage_landing, base=stage_base)
if __name__ == "__main__":
    for s in sys.argv[1:] or list(STAGES):
        t0 = time.time()
        print(f"--- {s}", flush=True)
        STAGES[s]()
        print(f"--- {s} done in {time.time()-t0:.0f} s", flush=True)
