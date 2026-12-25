"""Rev C, questions 2 and 4: the drum heats only sauce and extras; then hot pasta and cold cheese go in.

    python3 rc_drum.py            writes results/rc_drum.json

One temperature each for the wall, the sauce and the pasta, a real temperature profile (8 shells) in the extras.  2000 random kitchens per case.
Same ranges for wall, heat transfer, losses, vapour and sensor as in d_heat.py.  Power is the electric power of the cooker; 78-88 % of it reaches the wall.
"""
from __future__ import annotations
import json, os
import numpy as np
from d_heat import wetted, R, L, LV
from geom import HERE
import revc

RHO, CP = 1050.0, 3500.0
DT = 0.05


def dishes():
    y = revc.recipes()
    out = {}
    for k, d in y["dishes"].items():
        j = d["jug_g"]
        ex = y["loads"][d["extras"]]["contents_g"] if "extras" in d else {}
        pasta = y["loads"][d["basket"]]["contents_g"]
        cream = j.get("cream", 0) >= 100
        out[k] = dict(sauce=sum(j.values()), extras=sum(ex.values()), ragu="meat_sauce" in ex, pasta=sum(pasta.values()), cheese=y["loads"][d["finish"]]["net_g"],
                      thick=1.0 if cream else 0.5 if "meat_sauce" in ex else 0.75, cs=3300.0 if cream else 3700.0, cook=d["cook"], kind=d["basket"].split("_")[0])
    return out


def run(dish, power, sauce_c=90.0, hold=5.0, n=2000, seed=0, lump_mm=8.0, wall0=(45, 65), sauce0=(5, 10), p_mix=0.0, cheese_after=28.0, mix=35.0, pasta_c=(83, 89), tmax=600.0, rpm=18.0, no_pasta=False):
    r = np.random.default_rng(seed)
    U = lambda a, b: r.uniform(a, b, n)
    LU = lambda a, b: np.exp(r.uniform(np.log(a), np.log(b), n))
    # half of the meat sauce is liquid that mixes in, the other half stays in lumps
    loose = 0.45 * dish["extras"] if dish["ragu"] else 0.0
    me = (dish["extras"] - loose) / 1000
    ms0 = (dish["sauce"] + loose) / 1000
    vol = ms0 + me
    a_side, a_end, _ = wetted(vol, 25.0)
    Aside = a_side * U(1.0, 1.6)
    period = 60 / rpm
    tc = Aside / a_side * 0.17 / (2 * np.pi * R / period)
    Kw = U(0.25, 0.65) * 2 * np.sqrt(0.50 * 1040 * 3600 / (np.pi * tc)) * dish["thick"] ** 0.5
    Ac = Aside + a_end * U(0.2, 0.6)
    Cw, eff, Ul, gm = U(1800, 4200), U(0.78, 0.88), U(1.5, 5.0), LU(2e-4, 8e-4)
    eir, fw, lag = r.normal(0, 1.5, n), U(0, 0.10), 1.5
    Tw, Ts, ms = U(*wall0), U(*sauce0), np.full(n, ms0)
    Tw0, Ts0 = Tw.copy(), Ts.copy()
    # extras: ball with 8 shells; the coldest one is up to 25 % bigger and has worse contact
    hs, cs = LU(150, 700), dish["cs"]
    x = np.linspace(0, 1, 9)
    v = np.diff(x ** 3) / 3
    ke = U(0.42, 0.56)
    def ball(rad, h):
        T = np.repeat(Te0[:, None], 8, 1)
        return dict(T=T, r=rad, h=h)
    Te0 = U(3, 5)
    avg, cold = ball(np.full(n, lump_mm / 2000), hs), ball(lump_mm / 2000 * U(1.0, 1.25), hs * U(0.35, 0.8))
    def step(b, Tf):
        T, dx = b["T"], b["r"] / 8
        f = np.empty((n, 9))
        f[:, 0] = 0
        f[:, 1:8] = ke[:, None] * (T[:, 1:] - T[:, :-1]) / dx[:, None] * x[1:8] ** 2
        q = (Tf - T[:, 7]) / (1 / b["h"] + 0.5 * dx / ke)
        f[:, 8] = q
        T += DT * (f[:, 1:] - f[:, :-1]) / (RHO * CP * v[None] * b["r"][:, None])
        return q                                            # W per m2 of surface
    Ae = 3 * me / RHO / avg["r"] if me else np.zeros(n)
    Tir, state, t90, t75, tin = Ts.copy(), np.zeros(n, int), np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    wmax, lost, over92 = Tw.copy(), np.zeros(n), np.zeros(n)
    mp, Tp, hp = dish["pasta"] / 1000, U(*pasta_c), 1 / (1 / hs + 0.0025 / 0.45)
    Ap = mp / 1080 / 0.0025 * 0.6
    mw = U(*revc.ASSUMED["water_carried_g"]) / 1000
    done, cheesed = np.zeros(n, bool), np.zeros(n, bool)
    TR = np.full((n, 101), np.nan)
    TX = np.full((n, 101), np.nan)
    ladle = U(1.5, 4.0)
    Ein, Eout = np.zeros(n), np.zeros(n)
    core_end = np.full(n, np.nan)
    for i in range(int(tmax / DT)):
        t = i * DT
        Tmix_ir = np.where(state == 2, 0.5 * Ts + 0.5 * Tp, Ts)
        Tir += ((1 - fw) * Tmix_ir + fw * np.minimum(Tw, 140) + eir - Tir) * DT / lag
        go = (state == 0) & (Tir >= sauce_c)
        t90[go], state[go] = t, 1
        P = np.where(state == 0, power, np.where(state == 1, power * np.clip((sauce_c + 1.5 - Tir) / 3, 0, 1), p_mix))
        if not no_pasta:
            add = (state == 1) & (t - t90 >= hold)
            state[add], tin[add] = 2, t
            ms_new = ms + mw
            Ts = np.where(add, (ms * cs * Ts + mw * 4190 * 80) / (ms * cs + mw * 4190), Ts)
            ms = np.where(add, ms_new, ms)
        P = np.where(done, 0, P)
        Qwf = Kw * Ac * (Tw - Ts)
        rv = np.where(Ts < 60, 0.0173 * np.exp(0.0545 * (Ts - 20)), 0.1302 * np.exp(0.0386 * (Ts - 60)))
        pv = gm * np.maximum(0, rv - 0.012)
        qe = step(avg, Ts) * Ae if me else 0.0
        if me:
            step(cold, Ts)
            c = cold["T"].min(1)
            hit = np.isnan(t75) & (c >= 75)
            t75[hit] = t
        qp = np.where(state == 2, hp * Ap * (Ts - Tp), 0.0)
        ch = (state == 2) & ~cheesed & (t - tin >= cheese_after)
        if ch.any():
            mc = dish["cheese"] / 1000                      # 5 C, 2.9 kJ/kgK, fat melts: 20 kJ/kg
            Ts = np.where(ch, (ms * cs * Ts + mc * 2900 * 5 - mc * 20e3) / (ms * cs + mc * 2900), Ts)
            ms = np.where(ch, ms + mc, ms)
            cheesed |= ch
        Tw = Tw + DT * (P * eff - Qwf - Ul * (Tw - 25)) / Cw
        Tn = Ts + DT * (Qwf - pv * LV - qe - qp) / (ms * cs)
        boil = np.maximum(Tn - 100.3, 0) * ms * cs / LV
        Ts = np.minimum(Tn, 100.3)
        ms = np.maximum(ms - pv * DT - boil, 0.03)
        lost += pv * DT + boil
        Ein += P * eff * DT
        Eout += Ul * (Tw - 25) * DT + (pv * DT + boil) * (LV + cs * Ts)
        Tp = Tp + DT * qp / (mp * 3450)
        wmax = np.maximum(wmax, Tw)
        k = np.where(state == 2, ((t - tin) / 1.0).round().clip(0, 100), -1).astype(int)
        g = (state == 2) & (k >= 0)
        w1, w2 = ms * cs, mp * 3450
        TR[g, k[g]] = ((w1 * Ts + w2 * Tp) / (w1 + w2))[g]
        TX[g, k[g]] = Tir[g]
        fin = (state == 2) & (t - tin >= cheese_after + mix) & ~done
        if fin.any() and me:
            core_end[fin] = cold["T"].min(1)[fin]
        done |= fin
        if done.all() and np.nanmin(t - tin) >= 100 or (no_pasta and not np.isnan(t90).any() and (not me or not np.isnan(t75).any())):
            break
    gap = (Ein - Eout - Cw * (Tw - Tw0) - ms * cs * Ts + ms0 * cs * Ts0) / Ein if no_pasta and not me else np.full(n, np.nan)
    return dict(energy_gap=gap, t90=t90, t75=t75, wmax=wmax, lost=lost * 1000, mix=TR, ir=TX, end=int(cheese_after + mix), ladle=ladle, core_end=core_end, sauce=Ts)


pc = lambda a, q=(5, 50, 95): [round(float(v), 1) for v in np.nanpercentile(a, q)]

if __name__ == "__main__":
    D = dishes()
    res = dict(case="drum just washed (45-65 C), sauce 5-10 C, extras 3-5 C in 8 mm pieces, then pasta at 83-89 C with 15-40 g of water, cheese 28 s later at 5 C, 35 s mixing after that; [5 %, median, 95 %] of 2000 random kitchens")
    h = res["heating"] = {}
    for k, d in D.items():
        for p in (3500, 2900, 2300):
            o = run(d, p, no_pasta=True, hold=1e9)
            row = dict(seconds_to_90C=pc(o["t90"], (50, 95, 99)), wall_max_c=pc(o["wmax"], (50, 95)))
            if d["extras"]:
                need = np.maximum(o["t75"] - o["t90"], 0)
                row.update(seconds_until_extras_core_75=pc(o["t75"], (50, 95, 99)), hold_needed_after_90C_s=pc(need, (50, 95, 99)))
            h[f"{k}, {p} W"] = row
    d = D["ragu"]
    for mm in (12, 20):
        o = run(d, 3500, no_pasta=True, hold=1e9, lump_mm=mm)
        h[f"ragu, 3500 W, meat sauce in lumps of {mm} mm"] = dict(seconds_until_extras_core_75=pc(o["t75"], (50, 95, 99)), hold_needed_after_90C_s=pc(np.maximum(o["t75"] - o["t90"], 0), (50, 95, 99)))
        print(mm, "mm lumps", h[f"ragu, 3500 W, meat sauce in lumps of {mm} mm"], flush=True)
    res["energy_gap_worst"] = round(float(np.abs(run(D["cream_mushroom"], 3500, no_pasta=True, hold=1e9)["energy_gap"]).max()), 4)
    print("energy ledger, worst gap", res["energy_gap_worst"])
    q = res["extras_core_at_least_75_when_mixing_ends"] = {}
    for k in ("tomato", "ragu"):
        for p in (3500, 2900):
            for hs in (5, 10, 30, 40, 50, 60, 70, 80):
                o = run(D[k], p, hold=hs)
                q[f"{k}, {p} W, hold {hs} s"] = round(float((o["core_end"] >= 75).mean()), 4)
            print(k, p, {a.split("hold ")[1]: v for a, v in q.items() if a.startswith(f"{k}, {p}")}, flush=True)
    m = res["after_pasta_and_cheese"] = {}
    for k, d in D.items():
        for pm in (0, 500, 1000, 1500):
            o = run(d, 3500, hold=d["cook"]["sauce_hold_s"], p_mix=pm)
            e = o["end"]
            low = np.nanmin(o["mix"][:, 1:e + 1], 1)
            row = dict(mix_c_when_pasta_is_in=pc(o["mix"][:, 2]), mix_c_after_30s=pc(o["mix"][:, 30]), mix_c_after_60s=pc(o["mix"][:, 60]), lowest_mix_c=pc(low, (1, 5, 50)), sensor_at_end_c=pc(o["ir"][:, e], (1, 5, 50)),
                       sensor_78_or_more=round(float((o["ir"][:, e] >= 78).mean()), 3), mix_78_or_more=round(float((o["mix"][:, e] >= 78).mean()), 3), in_the_bowl_c=pc(o["mix"][:, e] - o["ladle"], (1, 5, 50)))
            m[f"{k}, {pm} W while mixing"] = row
    json.dump(res, open(os.path.join(HERE, "results", "rc_drum.json"), "w"), indent=1)
