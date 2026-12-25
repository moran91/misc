"""Rev C, question 5: rack under two half lids (16 mm twin-wall polycarbonate).  Same food model as e_cold.py.

    python3 rc_lids.py            writes results/rc_lids.json

Every pick opens one half for 12 s, 4 picks per dish.  A used basket (260 g steel, 15-40 g of water, 45 C) goes back into its slot once per dish: about
11 kJ, of which 30-70 % is assumed to reach the food in the same half; the slots next to it get 1-2.5 times the average.
"""
from __future__ import annotations
import json, os
import numpy as np
import e_cold as e
from geom import HERE, KIT, FINISH

e.FOODS.update({
    "basket, penne 280 g": dict(cup=KIT, g=280, rho=460, k=(0.15, 0.28)),
    "basket, ravioli 200 g": dict(cup=KIT, g=200, rho=520, k=(0.18, 0.32)),
    "pan, meat sauce 220 g": dict(cup=KIT, g=220, rho=1030, k=(0.45, 0.55)),
    "small cup, cheese 40 g": dict(cup=FINISH, g=40, rho=360, k=(0.08, 0.15)),
})
FOODS = ("basket, penne 280 g", "basket, ravioli 200 g", "pan, meat sauce 220 g", "small cup, cheese 40 g")
HALF = 0.22                      # m2, one half of the opening


def case(food, rate, basket=True, fan=False, n=400, seed=0, well=(1.0, 2.0), T0=(3.0, 3.0), hours=4.0):
    fopen = 2 * 12.0 * rate / 3600                          # two of the four picks are in this half
    A, _ = e.draw(food, "clear 16 mm twin-wall", n, seed=seed, kitchen=(29, 31), well=well, T0=T0, fopen=(fopen + 0.002, fopen + 0.010), hcold=(6, 12) if fan else (0, 0))
    r = np.random.default_rng(seed + 9)
    q = rate / 2 * 10.7e3 * r.uniform(0.3, 0.7, n) * r.uniform(1.0, 2.5, n) / 3600 / HALF if basket else np.zeros(n)
    A = np.column_stack([A, q])
    m = int(hours * 60)
    dz = A[:, 2].min() / e.NZ                                # explicit steps: a thin, dense layer needs shorter ones
    dt = min(8.0, 60.0 / np.ceil(60.0 / (0.35 * dz ** 2 * A[:, 4].min() / A[:, 3].max())))
    R = e.simulate(A, hours * 3600.0, dt, m)
    o = {}
    for nm, i in (("core", 1), ("top10mm", 2)):
        over = R[:, :, i] > 5.0
        mins = np.where(over.any(1), over.argmax(1), m)
        o[f"{nm}_minutes_below_5C"] = [int(np.percentile(mins, p)) for p in (5, 50, 95)]
        o[f"{nm}_ok_at_60_90_120min"] = [round(float((R[:, q, i] <= 5.0).mean()), 3) for q in (60, 90, 120)]
        o[f"{nm}_ok_at_180min"] = round(float((R[:, 180, i] <= 5.0).mean()), 3)
        o[f"{nm}_c_at_180min"] = round(float(np.median(R[:, 180, i])), 1)
    return o


if __name__ == "__main__":
    res = dict(case="cups in at 3 C, counter air 1-2 C, kitchen 29-31 C; minutes at or below 5 C as [5 %, median, 95 %] of 400 random cases, 240 = still cold after 4 h")
    t = res["cases"] = {}
    for f in FOODS:
        for nm, kw in (("no fan, hot basket goes back into the rack", {}), ("no fan, hot baskets stay outside", dict(basket=False)), ("fan, hot basket goes back into the rack", dict(fan=True)),
                       ("fan, hot baskets stay outside", dict(fan=True, basket=False))):
            for rate in (0, 5, 10, 15):
                t[f"{f} | {nm} | {rate} dishes/h"] = case(f, rate, **kw)
        for nm, kw in (("fan, hot baskets stay outside, counter air 0-1 C", dict(fan=True, basket=False, well=(0, 1))),):
            for rate in (5, 10, 15):
                t[f"{f} | {nm} | {rate} dishes/h"] = case(f, rate, **kw)
    for f in FOODS:
        print(f)
        for nm in list(dict.fromkeys(k.split(" | ")[1] for k in t))[-2:] + ["no fan, hot baskets stay outside"]:
            print(f"   {nm:50s}", " ".join(f"{k.split(' | ')[2][:-9]}/h core {v['core_minutes_below_5C'][:2]} ok60-180 {v['core_ok_at_60_90_120min']}{v['core_ok_at_180min']} top {v['top10mm_minutes_below_5C'][:2]} {v['top10mm_ok_at_60_90_120min']}{v['top10mm_ok_at_180min']};"
                                           for k, v in t.items() if k.startswith(f + " | " + nm + " | ")))
    json.dump(res, open(os.path.join(HERE, "results", "rc_lids.json"), "w"), indent=1)
