"""Rev C, question 6 (and the short jug check of question 4): four pumps low in the cabinet, 1.1 m of thick-walled hose, dosing by weight into the jug.

    python3 rc_pumps.py           writes results/rc_pumps.json
"""
from __future__ import annotations
import json, os
import numpy as np
import f_pumps as f
from geom import HERE, machine
import revc

P, J = machine()["pumps"], machine()["jug"]
WALL = "stiff tube, 2.4 mm wall or more"
f.PLACES["rev C"] = (0.40, 0.20, 1.10)                      # suction hose, lift from the lowest level in the container to the pump, hose to the nozzle
RISE = 0.60                                                  # pump to nozzle, m
LIQ = {"cream": "cream", "tomato": "tomato", "spice": "spice_thinned_1_to_1", "brine": "brine"}
IDS = {"cream": (6.4, 7.9, 9.5), "tomato": (9.5, 12.7), "spice": (4.8, 6.4, 7.9, 9.5), "brine": (3.2, 4.8)}
CHOICE = {"cream": 7.9, "tomato": 12.7, "spice": 7.9, "brine": 3.2}
DRIP = {"cream": 0.10, "tomato": 1.0, "spice": 0.6, "brine": 0.05}      # g that may still fall after the stop at 7.9 mm (12.7 for tomato); guess: one drop / a short thread


def tube(liq, d, g_s, n=3000, seed=0):
    r = np.random.default_rng(seed)
    p = f.LIQ[LIQ[liq]]
    K, nn, pf = np.exp(r.uniform(np.log(p["K"][0]), np.log(p["K"][1]), n)), r.uniform(*p["n"], n), r.uniform(*f.WALLS[WALL], n)
    LS, H, LD = f.PLACES["rev C"]
    D, Q0 = d / 1000, g_s / p["rho"] / 1000
    fl, ps = np.array([f.real_flow(Q0, a, b, p["rho"], D, c, LS, H) for a, b, c in zip(K, nn, pf)]).T
    pd = f.dp(K, nn, D, fl, LD) + p["rho"] * f.G * RISE
    return fl * p["rho"] * 1000, ps / 1000, pd / 1000, D


def dose(liq, target, fast, slow, below, n=20000, seed=1):
    """by weight: fast, then slow for the last `below` grams, stop when the scale shows the target.  0.2 g steps, 0.15 s reaction (0.10-0.25),
    noise 0.15 g.  What is still falling needs no correction: the push of the falling stream on the scale is as big as its missing weight."""
    r = np.random.default_rng(seed)
    react = r.uniform(0.10, 0.25, n)
    sl = slow * r.uniform(0.85, 1.05, n)
    fa = np.minimum(fast, r.choice(tube(liq, CHOICE[liq], fast)[0], n))
    over_fast = np.maximum(fa * (react + 0.1) - below, 0)
    err = sl * react - np.median(sl) * 0.175 + r.uniform(0, 0.2, n) - 0.1 + r.normal(0, 0.15, n) + r.uniform(0, DRIP[liq], n) - DRIP[liq] / 2 + over_fast
    first = np.maximum(target - below, 0)
    t = first / fa + np.minimum(below, target) / sl + 0.3
    return err, t


def jug_left(liq, g_total, hold, n=20000, seed=3):
    """g left in the jug: drains as a film, a yield stress keeps the rest.  Cold sauce, wetted 0.018-0.035 m2, tipped 145 deg"""
    r = np.random.default_rng(seed)
    lu = lambda a, b: np.exp(r.uniform(np.log(a), np.log(b), n))
    mu, ty = (lu(0.02, 0.25), np.zeros(n)) if liq == "cream" else (lu(0.8, 4.0), r.uniform(4, 15, n))
    sl = np.sin(np.radians(55))
    h = np.maximum((2 / 3) * np.sqrt(mu * 0.12 / (1030 * 9.81 * sl * hold)), ty / (1030 * 9.81 * sl))
    area = 0.0125 + (g_total / 1000 / 1030 / 0.0125) * 0.47 * 0.6 + 0.010 + r.uniform(-.002, .004, n)
    return np.minimum(h * area * 1.03e6, g_total)


def jug_stream(n=4000, seed=5):
    """where the stream leaves the rear rim of the jug and how far inside the drum mouth it passes, for the tilt speeds asked for"""
    from geom import Drum, tip
    d = Drum()
    r = np.random.default_rng(seed)
    m, a = d.mouth(60), d.axis(60)
    out = {}
    for w in (20, 40, 60, 120):
        marg, spd, reach = [], [], []
        for _ in range(n):
            g_ = r.uniform(80, 340)
            fill = g_ / 1030 / 1000 / 0.0125                 # depth, m
            # a flat jug 0.152 long and 0.10 deep starts to run over the rim when the level reaches it
            t0 = np.degrees(np.arctan2(0.100 - fill, 0.076)) if fill > 0.05 else np.degrees(np.arctan2(0.100, 2 * g_ / 1030e3 / 0.084 / 0.100))
            span = max(105 - t0, 15)
            for u in (0.15, 0.5, 0.85):
                th = t0 + u * span
                lip = np.array([0.250, 1.520]) + r.normal(0, .004, 2) + tip((0.076, -0.035), th)
                q = g_ / 1030e3 / (span / w)
                h = (q / 0.084 / np.sqrt(9.81)) ** (2 / 3)
                v = np.sqrt(9.81 * h) + 0.4 * np.radians(w) * 0.10
                dirn = np.array([np.cos(np.radians(min(th, 90))), -np.sin(np.radians(min(th, 90)))])
                p, vel = lip.copy(), v * dirn
                for _k in range(400):                       # fall until the wall or the end of the drum
                    p = p + vel * 0.002
                    vel = vel + np.array([0, -9.81]) * 0.002
                    s, rr = d.local(np.array([[0.0, *p]]), 60)
                    if s[0] < d.length and _k and "in" not in locals().get("flag", ""):
                        marg.append(d.r - rr[0]); flag = "in"
                    if s[0] < 0 or (s[0] < d.length and rr[0] > d.r):
                        break
                flag = ""
                spd.append(np.linalg.norm(vel)); reach.append(s[0])
        out[f"{w} deg/s"] = dict(inside_the_mouth_by_mm_1_50=[round(1000 * float(np.percentile(marg, q))) for q in (1, 50)], hits_wall_at_mm_from_closed_end_5_95=[round(1000 * float(np.percentile(reach, q))) for q in (5, 95)],
                                 speed_there_m_s_50_99=[round(float(np.percentile(spd, q)), 1) for q in (50, 99)])
    return out


if __name__ == "__main__":
    q = lambda a, p: [round(float(v), 2) for v in np.percentile(a, p)]
    res = dict(layout="suction 0.4 m with 0.2 m lift, 1.1 m hose to the nozzle 0.6 m higher, tube wall 2.4 mm or more")
    t = res["tubes"] = {}
    for liq, ids in IDS.items():
        gs = P[liq]["g_per_rev"] * P[liq]["rpm"] / 60
        for d in ids:
            fl, ps, pd, D = tube(liq, d, gs)
            rpm = gs / f.LIQ[LIQ[liq]]["rho"] * 1000 / f.ML_REV[d] * 60
            t[f"{liq}, {d} mm, {gs:.1f} g/s wanted"] = dict(pump_rpm=round(rpm), flow_g_s_5_50=q(fl, (5, 50)), starved_share=round(float((fl < 0.9 * gs).mean()), 3), suction_kpa_95=q(ps, (95,))[0], pressure_kpa_95=q(pd, (95,))[0],
                                                             hose_holds_g=round((0.4 + 1.1) * np.pi * D * D / 4 * f.LIQ[LIQ[liq]]["rho"] * 1000))
            print(f"{liq:7s} {d:5} mm {t[f'{liq}, {d} mm, {gs:.1f} g/s wanted']}")
    below_new = {"cream": 10, "tomato": 10, "spice": 3, "brine": 2}
    e = res["dose_error_g_95_and_99_percent"] = {}
    y = revc.recipes()["dishes"]
    for liq in P:
        fast, slow = P[liq]["g_per_rev"] * P[liq]["rpm"] / 60, P[liq]["g_per_rev"] * P[liq]["slow_rpm"] / 60
        for nm, b in (("last 15 g slow", 15), (f"last {below_new[liq]} g slow", below_new[liq])):
            er, _ = dose(liq, 100, fast, slow, b)
            e[f"{liq}, {nm}"] = dict(error=q(np.abs(er), (95, 99)), tolerance=P[liq]["tol_g"], outside_tolerance=round(float((np.abs(er) > P[liq]["tol_g"]).mean()), 4))
        print(liq, {k: v for k, v in e.items() if k.startswith(liq)})
    dd = res["dosing_time_s_50_95"] = {}
    for k, d in y.items():
        row = {}
        for nm, bel in (("last 15 g slow for all", dict.fromkeys(P, 15)), ("slow part per liquid 10/10/3/2 g", below_new)):
            tot = sum(dose(l, g_, P[l]["g_per_rev"] * P[l]["rpm"] / 60, P[l]["g_per_rev"] * P[l]["slow_rpm"] / 60, bel[l])[1] + J["settle_s"] for l, g_ in d["jug_g"].items())
            row[nm] = [round(float(np.percentile(tot, p))) for p in (50, 95)]
        dd[k] = row
        print(k, row)
    jl = res["left_in_jug_g_5_50_95"] = {}
    for liq in ("cream", "tomato"):
        for g_ in (80, 200, 340):
            for hold in (3, 8):
                jl[f"{liq} {g_} g, {hold} s tipped"] = [round(float(v)) for v in np.percentile(jug_left(liq, g_, hold), (5, 50, 95))]
    print("left in jug", jl)
    res["jug_stream"] = jug_stream(600)
    print("stream", json.dumps(res["jug_stream"]))
    json.dump(res, open(os.path.join(HERE, "results", "rc_pumps.json"), "w"), indent=1)
