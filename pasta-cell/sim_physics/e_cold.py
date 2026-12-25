"""Test E: how long do cups in the open top of the chilled counter stay cold?

3-D heat conduction in the food (quarter of a cup), cold well air on the pan's sides and bottom, and on the open top:
heat radiation from the warm kitchen, stirred-in warm air, condensation of moisture, or a cover in between.
Limits (new): food at or below 5 C, at most 120 min.  Cups go in at 3 C.

    python3 e_cold.py
"""
from __future__ import annotations
import json, os
import numpy as np
from numba import njit, prange
from geom import HERE, KIT, FINISH

SB = 5.67e-8


def view_factor(a, b, h):
    """two equal parallel rectangles a x b at distance h: share of the radiation from one that reaches the other"""
    X, Y = a / h, b / h
    return 2 / (np.pi * X * Y) * (np.log(np.sqrt((1 + X * X) * (1 + Y * Y) / (1 + X * X + Y * Y)))
                                  + X * np.sqrt(1 + Y * Y) * np.arctan(X / np.sqrt(1 + Y * Y))
                                  + Y * np.sqrt(1 + X * X) * np.arctan(Y / np.sqrt(1 + X * X)) - X * np.arctan(X) - Y * np.arctan(Y))


@njit(cache=True)
def sat(T):
    """water vapour density at saturation, kg/m3"""
    p = 610.94 * np.exp(17.625 * T / (T + 243.04))
    return p / (461.5 * (T + 273.15))


@njit(cache=True)
def top_flux(Ts, c):
    """W/m2 into the food surface.  c: see draw()"""
    (Tk, RH, Tw, F, hmix, eps_f, cover, eps_in, eps_out, Uc, hgap, fopen, hcold) = c
    rho_c = 1230.0

    def open_flux(h):
        q = eps_f * F * SB * ((Tk + 273.15) ** 4 - (Ts + 273.15) ** 4) + h * (Tk - Ts)
        dv = RH * sat(Tk) - sat(Ts)
        return q + h / rho_c * dv * 2.47e6 * (1.0 if dv > 0 else 0.3)

    qcold = hcold * (Tw - Ts)                      # cold air blown over the cups, if any
    if cover < 0.5:
        return open_flux(hmix) + qcold
    # cover: outer face sees the kitchen, inner face sees the food; steady state (it is thin)
    lo, hi = Ts, Tk
    e = 1.0 / (1.0 / eps_f + 1.0 / eps_in - 1.0)
    for _ in range(40):
        Ti = 0.5 * (lo + hi)                       # inner face
        qi = e * F * SB * ((Ti + 273.15) ** 4 - (Ts + 273.15) ** 4) + hgap * (Ti - Ts)
        To = Ti + qi / Uc
        qo = eps_out * SB * ((Tk + 273.15) ** 4 - (To + 273.15) ** 4) + 4.0 * (Tk - To)
        if qo > qi:
            lo = Ti
        else:
            hi = Ti
    qclosed = e * F * SB * ((Ti + 273.15) ** 4 - (Ts + 273.15) ** 4) + hgap * (Ti - Ts)
    return (1 - fopen) * qclosed + fopen * open_flux(3.0 * hmix) + qcold


NX, NY, NZ = 6, 9, 14
TAB0, TABD, TABN = -6.0, 0.5, 100            # surface temperatures for which the top heat flow is tabulated


@njit(cache=True)
def look(tab, Ts):
    u = (Ts - TAB0) / TABD
    i = int(u)
    i = 0 if i < 0 else TABN - 2 if i > TABN - 2 else i
    return tab[i] + (u - i) * (tab[i + 1] - tab[i])


@njit(cache=True, parallel=True)
def simulate(A, tmax, dt, nout):
    """A rows: hx, hy, H, k, rhoc, hside, hbot, T0, + 13 top parameters.  Output: per time [mean, core, top 10 mm, warmest cell]"""
    n = A.shape[0]
    nt = int(tmax / dt)
    every = nt // nout
    R = np.zeros((n, nout + 1, 4))
    for j in prange(n):
        hx, hy, H, k, rc, hs, hb, T0 = A[j, :8]
        c = (A[j, 8], A[j, 9], A[j, 10], A[j, 11], A[j, 12], A[j, 13], A[j, 14], A[j, 15], A[j, 16], A[j, 17], A[j, 18], A[j, 19], A[j, 20])
        Tw = A[j, 10]
        tab = np.empty(TABN)
        for q in range(TABN):
            tab[q] = top_flux(TAB0 + q * TABD, c) + (A[j, 21] if A.shape[1] > 21 else 0.0)
        dx, dy, dz = hx / NX, hy / NY, H / NZ
        T = np.full((NX, NY, NZ), T0)
        N = T.copy()
        ax, ay, az = k / dx ** 2 / rc, k / dy ** 2 / rc, k / dz ** 2 / rc
        bs_x = 1.0 / (1.0 / hs + 0.5 * dx / k) / dx / rc
        bs_y = 1.0 / (1.0 / hs + 0.5 * dy / k) / dy / rc
        bb = 1.0 / (1.0 / hb + 0.5 * dz / k) / dz / rc
        ntop = max(1, int(round(0.010 / dz)))
        for it in range(nt + 1):
            if it % every == 0 and it // every <= nout:
                q = it // every
                R[j, q, 0] = T.mean()
                R[j, q, 1] = T[0, 0, NZ // 2]
                R[j, q, 2] = T[:, :, NZ - ntop:].mean()
                R[j, q, 3] = T.max()
            for a in range(NX):
                for b in range(NY):
                    # surface temperature: half a cell between centre and surface
                    Tc = T[a, b, NZ - 1]
                    Ts = Tc
                    for _ in range(3):
                        qf = look(tab, Ts)
                        Ts = 0.5 * Ts + 0.5 * (Tc + qf * 0.5 * dz / k)
                    qf = k * (Ts - Tc) / (0.5 * dz)
                    for z in range(NZ):
                        t = T[a, b, z]
                        d = 0.0
                        if a > 0:
                            d += ax * (T[a - 1, b, z] - t)
                        d += ax * (T[a + 1, b, z] - t) if a < NX - 1 else bs_x * (Tw - t)
                        if b > 0:
                            d += ay * (T[a, b - 1, z] - t)
                        d += ay * (T[a, b + 1, z] - t) if b < NY - 1 else bs_y * (Tw - t)
                        d += az * (T[a, b, z - 1] - t) if z > 0 else bb * (Tw - t)
                        d += az * (T[a, b, z + 1] - t) if z < NZ - 1 else qf / dz / rc
                        N[a, b, z] = t + dt * d
            T, N = N, T
    return R


FOODS = {  # bulk density kg/l, heat conduction of the bed W/mK, net g in the kit
    "loose pasta 300 g": dict(cup=KIT, g=300, rho=460, k=(0.15, 0.28)),
    "ravioli 220 g": dict(cup=KIT, g=220, rho=520, k=(0.18, 0.32)),
    "gnocchi 250 g": dict(cup=KIT, g=250, rho=620, k=(0.20, 0.34)),
    "pasta + meat sauce 500 g": dict(cup=KIT, g=500, rho=800, k=(0.35, 0.50)),
    "cheese finish 40 g": dict(cup=FINISH, g=40, rho=360, k=(0.08, 0.15)),
}
COVERS = {  # cover?, emissivity inside / outside, conductance of the sheet W/m2K, share of time open
    "open": dict(cover=0),
    "clear single sheet": dict(cover=1, ein=0.90, eout=0.90, U=70.0),
    "clear double sheet (10 mm air)": dict(cover=1, ein=0.90, eout=0.90, U=5.0),
    "clear 30 mm insulated (3 sheets)": dict(cover=1, ein=0.90, eout=0.90, U=2.3),
    "clear 16 mm twin-wall": dict(cover=1, ein=0.90, eout=0.90, U=4.3),        # catalogue U about 2.5 W/m2K with air on both sides
    "stainless sheet": dict(cover=1, ein=0.20, eout=0.25, U=5000.0),
    "stainless + 20 mm foam": dict(cover=1, ein=0.20, eout=0.25, U=1.6),
}


def draw(food, cover, n, seed=0, kitchen=(25, 30), well=(1.0, 2.0), T0=(3.0, 3.0), fopen=(0.05, 0.20), hcold=(0.0, 0.0), load=1.0, mix=(0.5, 4.0)):
    r = np.random.default_rng(seed)
    U = lambda a, b: r.uniform(a, b, n)
    f, cv = FOODS[food], COVERS[cover]
    cup = f["cup"]
    vol = f["g"] * load / 1000 / f["rho"]                             # m3
    d = np.linspace(0, cup.depth, 400)[::-1]                          # from the bottom up
    hx, hy = cup.half(d)
    a = 4 * hx * hy - (4 - np.pi) * cup.corner_r ** 2
    z = np.cumsum(a) * (cup.depth / 400)
    H = min(np.searchsorted(z, vol) * cup.depth / 400, cup.depth * 0.97)
    hx, hy = cup.half(cup.depth - H / 2)
    depth_below_rim = cup.depth - H
    F0 = view_factor(2 * cup.ix, 2 * cup.iy, max(depth_below_rim, 0.004))
    F = F0 + (1 - F0) * U(0.35, 0.60)                                 # shiny pan walls pass on part of the rest
    k = U(*f["k"])
    hcontact, hair = U(8, 30), U(4, 15)                               # food to pan, pan to well air
    hs = 1 / (1 / hcontact + 1 / hair)
    A = np.column_stack([np.full(n, hx), np.full(n, hy), np.full(n, H), k, np.full(n, f["rho"] * 3450.0), hs, hs, U(*T0),
                         U(*kitchen), U(0.45, 0.70), U(*well), F, U(*mix), np.full(n, 0.95), np.full(n, cv["cover"]),
                         np.full(n, cv.get("ein", 0.9)), np.full(n, cv.get("eout", 0.9)), np.full(n, cv.get("U", 1.0)),
                         0.025 / (depth_below_rim + 0.04) + U(0.1, 0.8), U(*fopen), U(*hcold)])
    return A, dict(level_below_rim_mm=round(depth_below_rim * 1000), view_factor=round(float(F0), 2), food_depth_mm=round(H * 1000))


def evaluate(food, cover, n=400, hours=3.0, **kw):
    A, info = draw(food, cover, n, **kw)
    nout = int(hours * 60)
    R = simulate(A, hours * 3600.0, 8.0, nout)
    t = np.arange(nout + 1)

    def minutes_ok(i, lim):
        over = R[:, :, i] > lim
        first = np.where(over.any(1), over.argmax(1), nout)
        return first

    o = dict(info)
    for nm, i in (("core", 1), ("top10mm", 2)):
        for lim in (5.0, 8.0):
            m = minutes_ok(i, lim)
            o[f"{nm}_min_below_{lim:.0f}C"] = [int(np.percentile(m, q)) for q in (5, 50, 95)]
        o[f"{nm}_C_at_60_120_240min"] = [[round(float(np.percentile(R[:, tt, i], q)), 1) for q in (5, 50, 95)] for tt in (60, 120, 240) if tt <= nout]
        o[f"{nm}_ok5_at_120min"] = round(float((R[:, 120, i] <= 5.0).mean()), 3)
    return o, R, t


def line(name, o):
    c, t = o["core_C_at_60_120_240min"], o["top10mm_C_at_60_120_240min"]
    print(f"  {name:62s} at 120 min core {c[1]} top {t[1]} | minutes at or below 5 C: core {o['core_min_below_5C']} top {o['top10mm_min_below_5C']} | share still ok at 120 min: core {o['core_ok5_at_120min']:.2f} top {o['top10mm_ok5_at_120min']:.2f}", flush=True)


def numerics():
    """halve the time step, and refine the grid"""
    A, _ = draw("loose pasta 300 g", "open", 150)
    base = simulate(A, 7200.0, 8.0, 120)[:, 120].mean(0)
    half = simulate(A, 7200.0, 4.0, 120)[:, 120].mean(0)
    src = open(os.path.abspath(__file__)).read().replace("NX, NY, NZ = 6, 9, 14", "NX, NY, NZ = 10, 15, 26").replace("cache=True", "cache=False")
    import types
    f = types.ModuleType("fine")
    f.__file__ = os.path.abspath(__file__)
    exec(compile(src, "fine", "exec"), f.__dict__)
    fine = f.simulate(A, 7200.0, 2.0, 120)[:, 120].mean(0)
    return dict(order=["mean", "core", "top 10 mm", "warmest cell"], normal=base.round(3).tolist(), half_step=half.round(3).tolist(), fine_grid=fine.round(3).tolist())


if __name__ == "__main__":
    PICK, HATCH = (0.03, 0.10), (0.005, 0.02)      # share of time open: whole cover opens at each pick / only a flap over one column
    res = {"assumed": "3 C in, counter air 1-2 C, kitchen 25-30 C, 45-70 % humidity; numbers are [5 %, median, 95 %] of 400 random cases"}
    res["numerics_after_2h"] = numerics()
    print(json.dumps(res["numerics_after_2h"]))
    cases = [(f"open, {f}", f, "open", {}) for f in FOODS]
    P = "loose pasta 300 g"
    cases += [
        ("open, counter air -1 to 0 C", P, "open", dict(well=(-1, 0))),
        ("open, cups go in at 1 C", P, "open", dict(T0=(1, 1))),
        ("open, half load (150 g)", P, "open", dict(load=0.5)),
        ("open, cold air blown over the cups", P, "open", dict(hcold=(6, 12))),
        ("clear cover, never opened", P, "clear single sheet", dict(fopen=(0, 0))),
        ("clear cover, opens at each pick", P, "clear single sheet", dict(fopen=PICK)),
        ("clear cover, flap over one column", P, "clear single sheet", dict(fopen=HATCH)),
        ("clear cover, flap, counter air -1 to 0 C", P, "clear single sheet", dict(fopen=HATCH, well=(-1, 0))),
        ("clear cover, flap, cold air led under the cover", P, "clear single sheet", dict(fopen=HATCH, hcold=(6, 12))),
        ("clear double cover, flap", P, "clear double sheet (10 mm air)", dict(fopen=HATCH)),
        ("clear double cover, flap, cold air under the cover", P, "clear double sheet (10 mm air)", dict(fopen=HATCH, hcold=(6, 12))),
        ("clear double cover, flap, cold air under it, air 0 to 1 C", P, "clear double sheet (10 mm air)", dict(fopen=HATCH, hcold=(6, 12), well=(0, 1))),
        ("steel cover, opens at each pick", P, "stainless sheet", dict(fopen=PICK)),
        ("steel cover, flap", P, "stainless sheet", dict(fopen=HATCH)),
        ("steel cover, flap, cold air led under the cover", P, "stainless sheet", dict(fopen=HATCH, hcold=(6, 12))),
        ("insulated steel cover, flap", P, "stainless + 20 mm foam", dict(fopen=HATCH)),
        ("insulated steel cover, flap, cold air under it", P, "stainless + 20 mm foam", dict(fopen=HATCH, hcold=(6, 12))),
    ]
    for f in FOODS:
        cases.append((f"BEST steel cover, flap, cold air under it: {f}", f, "stainless sheet", dict(fopen=HATCH, hcold=(6, 12))))
        cases.append((f"BEST clear double cover, flap, cold air under it: {f}", f, "clear double sheet (10 mm air)", dict(fopen=HATCH, hcold=(6, 12))))
        cases.append((f"simple clear cover, opens at each pick: {f}", f, "clear single sheet", dict(fopen=PICK)))
    res["cases"] = {}
    for name, f, cv, kw in cases:
        o, _, _ = evaluate(f, cv, **kw)
        res["cases"][name] = o
        line(name, o)
    json.dump(res, open(os.path.join(HERE, "results", "e_cold.json"), "w"), indent=1)
