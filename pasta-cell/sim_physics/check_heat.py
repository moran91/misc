"""Checks of the heating model: exact conduction solution, energy balance, time step and layer halving."""
import json, os
import numpy as np
import d_heat as h
from geom import HERE

out = {}


def slab_exact(tau_t, n=40):
    k = np.arange(n)
    return (4 / np.pi * (-1.0) ** k / (2 * k + 1) * np.exp(-((2 * k + 1) * np.pi / 2) ** 2 * tau_t)).sum()


def conduction():
    rows = []
    k = 0.48
    a = k / (h.RHO * h.CP)
    for name, L, nu, first in (("ravioli slab 6 mm half", 0.006, 0, None), ("gnocchi cylinder r 9.5 mm", 0.0095, 1, None)):
        for nl in (8, 16, 32):
            x = np.linspace(0, 1, nl + 1)
            ar = np.ones(nl + 1) if nu == 0 else x ** nu
            vol = np.array([(x[i + 1] ** (nu + 1) - x[i] ** (nu + 1)) / (nu + 1) for i in range(nl)]) * L
            T = np.full(nl, 5.0)
            t, dt, t75 = 0.0, 0.02, None
            while t < 900:
                h.conduct(T, vol, ar, L / nl, 0.0, 90.0, 1e6, 90.0, 0.0, k, dt, 0.0, -1.2)
                t += dt
                if T[0] >= 75.0:
                    t75 = t
                    break
            if nu == 0:
                from scipy.optimize import brentq
                ex = brentq(lambda tt: 90 - 85 * slab_exact(a * tt / L ** 2) - 75, 20, 900)
            else:
                from scipy.special import j0, j1, jn_zeros
                z = jn_zeros(0, 30)
                f = lambda tt: 90 - 85 * (2 / (z * j1(z)) * np.exp(-z ** 2 * a * tt / L ** 2)).sum() - 75
                from scipy.optimize import brentq
                ex = brentq(f, 20, 900)
            rows.append(dict(case=name, layers=nl, time_to_core_75_s=round(t75, 1), exact_s=round(ex, 1)))
    return rows


out["conduction_90C_bath_from_5C"] = conduction()
D = h.dishes()
rows = []
for name in ("cream_mushroom", "ravioli_cream", "gnocchi_rose"):
    ctl = h.control(3500, 90, 60)
    S = h.draw(D[name], 400, 1)
    S[:, 32] = 0.0                                          # no finish cup, so the ledger closes
    for dt, nl in ((0.05, 8), (0.025, 8), (0.02, 16)):
        O, _ = h.simulate(S, ctl, 900.0, dt, False, nl)
        o = {k: O[:, i] for i, k in enumerate(h.OUT_NAMES)}
        rows.append(dict(dish=name, dt=dt, layers=nl, core_max_mean=round(o["core_max"].mean(), 2), core_p1=round(np.percentile(o["core_max"], 1), 2),
                         t_target=round(np.median(o["t_target"]), 1), water_g=round(np.median(o["water_g"]), 2),
                         energy_gap_pct=[round(100 * np.percentile(o["energy_gap"], q), 2) for q in (2, 50, 98)]))
out["steps_layers_energy"] = rows
for k, v in out.items():
    print(k)
    for r in v:
        print("  ", json.dumps(r))
json.dump(out, open(os.path.join(HERE, "results", "check_heat.json"), "w"), indent=1)
