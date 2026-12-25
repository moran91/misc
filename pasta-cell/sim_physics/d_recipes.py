"""Test D, part 2: demo recipes as they are, then the search for a recipe whose coldest core reaches 75 C in 99 % of the
random kitchens, then the check with fresh random kitchens, then the side cases.

    python3 d_recipes.py          (about 10 min on 4 cores)

Power is the setting on the cooker; 78-88 % of it is assumed to end up in the drum wall (3500 W -> 2.9 kW, 5000 W -> 4.2 kW).
"""
from __future__ import annotations
import json, os, sys, time
import numpy as np
import d_heat as h
from geom import HERE

D = h.dishes()
POW = {"high": 3500.0, "medium": 2300.0, "low": 1200.0}
RPM = lambda d: 8.0 if d["cook"].get("gentle") else 18.0


def baseline(n=2000):
    out = {}
    for k, d in D.items():
        c = d["cook"]
        o, _, _ = h.run(d, h.control(POW[c["power"]], c["target_c"], c["hold_s"], mix=d["mix"]), n=n, rpm=RPM(d))
        out[k] = h.short(o)
        print(f"  {k:16s}", json.dumps(out[k]), flush=True)
    return out


def needed_hold(d, P1, Tset, Phold, n=1200, seed=11, q=99.0, wall=1e3, **kw):
    """hold time after which 99 % of the coldest cores have passed 75 C"""
    ctl = h.control(P1, Tset, 1200.0, Phold=Phold, wall=wall, mix=0.0)
    S = h.draw(d, n, seed, rpm=kw.pop("rpm", RPM(d)), **kw)
    O, _ = h.simulate(S, ctl, 1000.0, 0.05, False)
    o = {k: O[:, i] for i, k in enumerate(h.OUT_NAMES)}
    need = np.where(o["t_core75"] > 0, o["t_core75"] - o["t_target"], 1e4)
    need = np.where(o["t_target"] > 0, np.maximum(need, 0), 1e4)
    return float(np.percentile(need, q)), float(np.median(o["t_target"]))


def search(d, P1=3500.0, wall=1e3, **kw):
    rows = []
    for Tset in (85.0, 88.0, 91.0, 94.0):
        for Phold in (900.0, 1500.0):
            hold, t1 = needed_hold(d, P1, Tset, Phold, wall=wall, **kw)
            rows.append(dict(target_c=Tset, hold_w=Phold, hold_s=round(hold / 5 + 0.5) * 5, t_target=round(t1), total=round(t1 + hold)))
    return rows


def verify(d, P1, r, n=4000, seed=77, wall=1e3, **kw):
    ctl = h.control(P1, r["target_c"], r["hold_s"], Phold=r["hold_w"], wall=wall, mix=15.0)
    o, _, _ = h.run(d, ctl, n=n, seed=seed, rpm=kw.pop("rpm", RPM(d)), **kw)
    return h.short(o)


def time_to_safe(d, P1=3500.0, Tset=90.0, Phold=1500.0, wall=1e3, n=1200, seed=11, thick=1.0, bias=0.0, **kw):
    """heat on until the coldest core has 75 C, [50, 90, 99 %] of the random kitchens; plus wall temperature and scorch index at that moment"""
    S = h.draw(d, n, seed, rpm=kw.pop("rpm", RPM(d)), **kw)
    S[:, 12] *= thick
    S[:, 27] += bias
    O, _ = h.simulate(S, h.control(P1, Tset, 2000.0, Phold=Phold, wall=wall, mix=0.0), 1000.0, 0.05, False)
    t = np.where(O[:, 4] > 0, O[:, 4], 1000.0)
    p = lambda v, q: round(float(np.percentile(v, q)))
    return dict(seconds=[p(t, 50), p(t, 90), p(t, 99)], reach_target_s=p(O[:, 0], 50))


def sides():
    out = {}
    cm, rv = D["cream_mushroom"], D["ravioli_cream"]
    safe = dict(cream_mushroom=dict(target_c=88.0, hold_w=1500.0, hold_s=210), ravioli_cream=dict(target_c=90.0, hold_w=1500.0, hold_s=560))
    print("time until the coldest core has 75 C, [50, 90, 99 %] of random kitchens")
    cases = {}
    for k in D:
        cases[f"{k}, 3500 W"] = (D[k], {})
    cases |= {"cream_mushroom, 5000 W": (cm, dict(P1=5000.0)), "cream_mushroom, 2300 W": (cm, dict(P1=2300.0)),
              "cream_mushroom, 400 g": (cm, dict(scale=400 / 615)), "cream_mushroom, 800 g": (cm, dict(scale=800 / 615)),
              "cream_mushroom, frozen pasta (-5 C)": (cm, dict(start=(-5.0, -5.0), frozen=True)), "ravioli_cream, frozen (-5 C)": (rv, dict(start=(-5.0, -5.0), frozen=True)),
              "cream_mushroom, 8 rpm": (cm, dict(rpm=8.0)), "cream_mushroom, 25 rpm": (cm, dict(rpm=25.0)), "ravioli_cream, 18 rpm": (rv, dict(rpm=18.0))}
    for b in (20.0, 35.0, 45.0):
        cases[f"cream_mushroom, drum at {b:.0f} deg"] = (cm, dict(beta=b))
    for f, mm in ((0.83, 10), (0.67, 8), (0.5, 6)):
        cases[f"ravioli only {mm} mm thick"] = (rv, dict(thick=f))
    for f, mm in ((0.8, 15), (0.63, 12)):
        cases[f"gnocchi only {mm} mm thick"] = (D["gnocchi_rose"], dict(thick=f))
    for k, (d, kw) in cases.items():
        out[k] = time_to_safe(d, **kw)
        print(f"  {k:40s} {out[k]}", flush=True)
    print("does a wall limit protect the cream?  (safe recipe, cream_mushroom)")
    out["wall_limit"] = {}
    for P1 in (3500.0, 5000.0):
        for lim in (120.0, 130.0, 140.0, 160.0, 190.0):
            v = verify(cm, P1, safe["cream_mushroom"], n=1500, wall=lim)
            out["wall_limit"][f"{P1:.0f} W, limit {lim:.0f} C"] = v
            print(f"  {P1:.0f} W, limit {lim:.0f} C: wall max {v['wall_max_c']}, scorch index {v['scorch_index']}, total {v['time_total_s']}, safe {v['core75_share']}", flush=True)
    print("infrared sensor reads too high (steam, splashed lens, sees the hot wall): share of safe dishes with the safe recipe")
    out["sensor_error"] = {}
    for k in ("cream_mushroom", "ravioli_cream"):
        for b in (-5.0, 5.0, 10.0):
            S = h.draw(D[k], 1500, 5, rpm=RPM(D[k]))
            S[:, 27] += b
            r = safe[k]
            O, _ = h.simulate(S, h.control(3500.0, r["target_c"], r["hold_s"], Phold=r["hold_w"]), 1000.0, 0.05, False)
            out["sensor_error"][f"{k}, reads {b:+.0f} C"] = round(float((O[:, 3] >= 75).mean()), 3)
    print("  ", out["sensor_error"])
    return out


if __name__ == "__main__":
    t0 = time.time()
    f = os.path.join(HERE, "results", "d_recipes.json")
    if "sides" in sys.argv:
        res = json.load(open(f))
        res["sides"] = sides()
        json.dump(res, open(f, "w"), indent=1)
        sys.exit()
    res = dict(note="time_total = heat on to end of the final mix; scorch_index 1 = as bad as 60 s at 140 C wall temperature (my assumption)")
    print("demo recipes as they are")
    res["demo_recipes"] = baseline()
    res["search"], res["safe_recipes"] = {}, {}
    print("search for safe recipes at 3500 W")
    for k, d in D.items():
        rows = search(d)
        res["search"][k] = rows
        ok = [r for r in rows if r["hold_s"] < 900]
        best = min(ok, key=lambda r: r["total"] + (0 if r["target_c"] <= 91 else 15))       # prefer staying below the boil unless it saves time
        v = verify(d, 3500.0, best)
        res["safe_recipes"][k] = dict(power_w=3500, **best, check=v)
        print(f"  {k:16s} {best}\n        check with new random cases: {json.dumps(v)}   [{time.time()-t0:.0f} s]", flush=True)
    json.dump(res, open(f, "w"), indent=1)
    res["sides"] = sides()
    json.dump(res, open(f, "w"), indent=1)
