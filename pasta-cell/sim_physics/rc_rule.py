"""Rule for the software: how many openings of its half lid may a cup see, and how old may it get?     python3 rc_rule.py  -> results/rc_rule.json

Same food model as rc_lids.py.  Openings come evenly at o per hour; the cup may be used until min(max age, N / o).  A pair (max age, N) is good if in 99 % of
the random cases the core stays at 5 C or below up to that moment, for EVERY pace from 4 to 30 openings an hour (30 = 15 dishes an hour).
Fans: two 80 mm fans on a duct of 50 cm2.  Hand calculation, not measured: 45-90 m3/h, 0.2-0.4 m/s over the cups, 2.5-8 W/m2K at the food, and the air gets
0.2-1.0 K warmer on its way, because the lids let in about 25 W.
"""
from __future__ import annotations
import json, os
import numpy as np
import e_cold as e
import rc_lids as l
from geom import HERE

PACE, AGES, OPEN_S = (4, 8, 12, 20, 30), (180, 150, 120, 90, 60), 12.0


def series(food, o, well, n=600, seed=77):
    f = OPEN_S * o / 3600
    A, _ = e.draw(food, "clear 16 mm twin-wall", n, seed=seed, kitchen=(29, 31), well=well, T0=(3.0, 3.0), fopen=(f + 0.002, f + 0.010), hcold=(2.5, 8.0))
    A = np.column_stack([A, A[:, 20] * np.random.default_rng(seed + 1).uniform(0.2, 1.0, n)])
    dz = A[:, 2].min() / e.NZ
    dt = min(8.0, 60.0 / np.ceil(60.0 / (0.35 * dz ** 2 * A[:, 4].min() / A[:, 3].max())))
    R = e.simulate(A, 10800.0, dt, 180)[:, :, 1:3]
    return np.maximum.accumulate(R, axis=1) <= 5.0                    # cold up to this minute?  [case, minute, core / top]


if __name__ == "__main__":
    out = {}
    for well in ((0.0, 1.0), (1.0, 2.0)):
        for food in l.FOODS:
            S = {o: series(food, o, well) for o in PACE}
            good = lambda age, N, i: min(float(S[o][:, int(min(age, 60 * N / o)), i].mean()) for o in PACE)
            row = {}
            for age in AGES:
                Ns = [N for N in range(2, 91, 2) if good(age, N, 0) >= 0.99]
                N = max(Ns) if Ns else 0
                row[f"max age {age} min"] = dict(openings=N, core_share=round(good(age, N, 0), 3) if N else None, top10mm_share=round(good(age, N, 1), 3) if N else None,
                                                 openings_if_the_top_10_mm_must_hold_too=max([q for q in range(2, 91, 2) if good(age, q, 1) >= 0.99], default=0))
            out[f"{food} | counter air {well[0]:.0f}-{well[1]:.0f} C"] = row
            print(food, well, {k[8:]: (v["openings"], v["top10mm_share"], v["openings_if_the_top_10_mm_must_hold_too"]) for k, v in row.items()}, flush=True)
            json.dump(dict(note=__doc__, rule=out), open(os.path.join(HERE, "results", "rc_rule.json"), "w"), indent=1)
