"""Test D: heating.  Lumped drum wall + sauce, pieces with a real temperature profile inside, thousands of random kitchens.

What is modelled
  wall    one temperature, heated by induction, cooled by the food it touches, by boiling of the sauce film it carries
          out of the food, and by losses to the casing
  sauce   one temperature, boils at 100 C, loses vapour through the mouth
  pieces  1-D heat conduction (8 layers): penne = wall of the tube heated from outside and (partly) inside,
          ravioli = 12 mm pillow, gnocchi = short thick cylinder.  One "average" piece carries the mass,
          one "coldest" piece (poorly mixed, a bit thicker, a bit colder) decides food safety.
  sensor  infrared: mostly sauce, some pasta surface, a little hot wall, +-1.5 C error

    python3 d_heat.py            baseline with the demo recipes, then the search for safe recipes (about 5 min)
"""
from __future__ import annotations
import json, os, sys
import numpy as np
from numba import njit, prange
from scipy.optimize import brentq
from geom import HERE, REVB_RECIPES
import yaml

NL = 8
RHO, CP, LV = 1080.0, 3450.0, 2.30e6      # cooked pasta kg/m3, J/kgK; J/kg vapour
R, L = 0.150, 0.300


def wetted(V_l, beta):
    """level pool of V litres in the tilted drum: heated side wall area, closed end area, free surface (m2)"""
    b = np.radians(beta)
    s = np.linspace(0, L, 300)

    def f(h):
        q0 = np.clip((s * np.sin(b) + R * np.cos(b) - h) / np.cos(b), -R, R)
        th = np.arccos(q0 / R)
        A = R * R * (th - np.sin(th) * np.cos(th))
        return np.trapezoid(A, s) * 1000, np.trapezoid(2 * R * th, s), A[0], np.trapezoid(2 * np.sqrt(np.maximum(R * R - q0 ** 2, 0)), s) / np.cos(b)

    h = brentq(lambda h: f(h)[0] - V_l, 1e-4, 0.3)
    return f(h)[1:]


@njit(cache=True)
def capacity(T, ice, Tf):
    """apparent heat capacity J/kgK with the ice (kg per kg at -5 C) melting between -5 and Tf"""
    if T >= Tf or ice <= 0:
        return CP
    # ice fraction x = x0 (1 - Tf/T) ; dx/dT = x0 Tf/T^2 (negative side)
    x0 = ice / (1 - Tf / -5.0)
    TT = min(T, Tf - 1e-3)
    return 2000.0 + 334e3 * x0 * abs(Tf) / (TT * TT)


@njit(cache=True)
def conduct(T, vol, area, dx, h_in, T_in, h_out, T_out, qout, k, dt, ice, Tf):
    """one explicit step for one piece (per m2 of outer area).  Returns heat taken up through both faces (W/m2 outer)"""
    n = T.shape[0]
    flux = np.empty(n + 1)
    flux[0] = area[0] * T_in_flux(h_in, T_in, T[0], k, dx)
    for i in range(1, n):
        kk = k
        if ice > 0 and (T[i] < Tf or T[i - 1] < Tf):
            kk = 1.1
        flux[i] = area[i] * kk * (T[i - 1] - T[i]) / dx
    fo = T_in_flux(h_out, T_out, T[n - 1], k, dx) + qout
    flux[n] = -area[n] * fo
    for i in range(n):
        T[i] += dt * (flux[i] - flux[i + 1]) / (RHO * capacity(T[i], ice, Tf) * vol[i])
    return flux[0] + area[n] * fo


@njit(cache=True)
def T_in_flux(h, Tf, Ts, k, dx):
    if h <= 0:
        return 0.0
    return (Tf - Ts) / (1.0 / h + 0.5 * dx / k)


@njit(cache=True, parallel=True)
def simulate(S, ctl, tmax, dt, rec, nl=NL):
    """S: samples x parameters (see draw()), ctl: control numbers.  Returns results per sample (and traces if rec)"""
    n = S.shape[0]
    P1, Tset, thold, Phold, wall_lim, Tpre, thermostat, tmix = ctl[0], ctl[1], ctl[2], ctl[3], ctl[4], ctl[5], ctl[6], ctl[7]
    OUT = np.zeros((n, 15))
    nt = int(tmax / dt)
    ns = int(tmax / 1.0) + 1
    TR = np.zeros((n if rec else 1, ns, 6))
    for j in prange(n):
        (Cw, Tw0, eff, Uloss, Aside, Aend, Kw, phi, ms, cs, Ts0, mp, Lx, nu, h_ps, fb, cold_h, cold_L, Tp0, dTcold, k, alphaf,
         gm, delta, psi, wir, fwir, eir, Afree, ice, Aspec, hot, mfin, period) = S[j]
        kk = k * alphaf                                  # edge effect of short pieces folded into conductivity
        Tf = -1.2
        T = np.full(nl, Tp0)
        Tc = np.full(nl, Tp0 - dTcold)
        # geometry per m2 of outer area
        x = np.linspace(0.0, 1.0, nl + 1)
        if nu == 0:
            ar = np.ones(nl + 1)
        else:
            ar = x ** nu
        dx, dxc = Lx / nl, Lx * cold_L / nl
        vol = np.empty(nl)
        volc = np.empty(nl)
        for i in range(nl):
            if nu == 0:
                v = 1.0 / nl
            else:
                v = (x[i + 1] ** (nu + 1) - x[i] ** (nu + 1)) / (nu + 1)
            vol[i] = v * Lx
            volc[i] = v * Lx * cold_L
        Atot = mp / RHO / vol.sum()                      # outer area of all pieces, m2
        Tw, Ts = Tw0, Ts0
        msn, lost, wmax, scorch = ms, 0.0, Tw0, 0.0
        phase, t1, toff = 0, -1.0, -1.0
        heat_on = True
        leadA, coreA, coremax, t75 = 0.0, 0.0, -99.0, -1.0
        Tirf = 5.0
        added = False
        Ein, Eloss, Efin = 0.0, 0.0, 0.0
        tend = tmax
        for it in range(nt):
            t = it * dt
            # ---- sensor (1.5 s smoothing) and controller
            Tsurf = T[nl - 1]
            Tir = (1 - fwir) * (wir * Ts + (1 - wir) * Tsurf) + fwir * Tw + eir
            Tirf += (Tir - Tirf) * dt / 1.5
            if phase == 0:
                P = P1
                if Tirf >= Tpre:
                    P = min(P1, Phold)
                if Tirf >= Tset:
                    phase, t1 = 1, t
                    leadA, coreA = Tirf - Tc.min(), Tc.min()
            if phase == 1:
                P = Phold * min(1.0, max(0.0, (Tset + 1.5 - Tirf) / 3.0))
                if t - t1 >= thold:
                    phase, toff = 2, t
            if phase == 2:
                P = 0.0
            if Tw + hot > wall_lim:                      # software: back off when the wall sensor reads the limit
                P = P * max(0.0, 1.0 - (Tw + hot - wall_lim) / 10.0)
            if Tw + hot > thermostat:                    # hard-wired thermostat
                heat_on = False
            elif Tw + hot < thermostat - 10:
                heat_on = True
            Q = P * eff if heat_on else 0.0
            # ---- wall to food
            Ac = Aside + Aend
            hw = Kw
            qwf = hw * (Tw - Ts)                         # W/m2
            Qwf = qwf * Ac
            # film carried out of the food by the hot wall
            Au = 0.283 - Aside
            qfilm = 0.0
            if Tw > 100.0 and Ts > 40.0:
                supply = delta * 0.2 * (2 * 3.1416 * R / period) * 1000 * LV     # W the film could take if it boiled dry
                qfilm = min(supply, 900.0 * Au * (Tw - 100.0))
            back = psi if Ts < 92 else 0.0               # part of the steam condenses on the cooler food again
            # ---- vapour from the food surface
            pv = 0.0
            if Ts > 25:
                rho_v = 0.0173 * np.exp(0.0545 * (Ts - 20.0)) if Ts < 60 else 0.1302 * np.exp(0.0386 * (Ts - 60.0))
                pv = gm * max(0.0, rho_v - 0.012)        # kg/s
            # ---- pieces
            qdir = phi * Qwf / max(Atot, 1e-6)           # W/m2 directly from wall to piece surface
            up = conduct(T, vol, ar, dx, h_ps * fb if nu == 0 else 0.0, Ts, h_ps, Ts, qdir, kk, dt, ice, Tf)
            conduct(Tc, volc, ar, dxc, h_ps * fb * cold_h if nu == 0 else 0.0, Ts, h_ps * cold_h, Ts, qdir * cold_h, kk, dt, ice, Tf)
            Qps = up * Atot - qdir * Atot
            # ---- balances
            Tw += dt * (Q - Qwf - qfilm - Uloss * (Tw - 25.0)) / Cw
            dE = (1 - phi) * Qwf - Qps + back * qfilm - pv * LV
            Tsn = Ts + dt * dE / (max(msn, 0.03) * cs)
            boil = 0.0
            if Tsn > 100.3:
                boil = (Tsn - 100.3) * msn * cs / LV
                Tsn = 100.3
            Ts = Tsn
            Ein += Q * dt
            Eloss += Uloss * (Tw - 25.0) * dt
            dl = pv * dt + boil + (1 - back) * qfilm * dt / LV
            lost += dl
            Efin += dl * cs * Ts                         # sensible heat that leaves with the vapour
            msn = max(msn - dl, 0.03)
            if phase == 2 and not added and t - toff > 8.0:      # finish cup, 5 C
                Ts = (Ts * msn * cs + mfin * 2900.0 * 5.0) / (msn * cs + mfin * 2900.0)
                added = True
            # ---- bookkeeping
            if Tw + hot > wmax:
                wmax = Tw + hot
            scorch += dt / 60.0 * 10 ** ((Tw + hot - 140.0) / 28.0)
            c = Tc.min()
            if c > coremax:
                coremax = c
            if c >= 75.0 and t75 < 0:
                t75 = t
            if rec and it % int(1.0 / dt) == 0:
                q = it // int(1.0 / dt)
                TR[j, q, 0], TR[j, q, 1], TR[j, q, 2], TR[j, q, 3], TR[j, q, 4], TR[j, q, 5] = Tirf, Ts, c, Tw, T.min(), P
            if phase == 2 and t - toff > tmix:
                tend = t
                break
        # energy ledger: heat in = heat now stored + losses + vapour (checked in check_heat.py)
        Epc = 0.0
        for i in range(nl):
            Epc += mp * vol[i] / vol.sum() * CP * (T[i] - Tp0)
        if ice <= 0:
            stored = Cw * (Tw - Tw0) + Epc + lost * LV + Eloss
            Es = msn * cs * Ts - ms * cs * Ts0 + Efin
            resid = Ein - stored - Es
        else:
            resid = 0.0
        served = (msn * cs * Ts + mp * CP * (T * vol).sum() / vol.sum()) / (msn * cs + mp * CP)
        OUT[j] = np.array([t1, toff, tend, coremax, t75, leadA, coreA, lost * 1000, wmax, scorch, served, Tc.min(), Ts, T.min(), resid / max(Ein, 1.0)])
    return OUT, TR


OUT_NAMES = ["t_target", "t_off", "t_end", "core_max", "t_core75", "ir_lead", "core_at_target", "water_g", "wall_max", "scorch",
             "served_c", "core_end", "sauce_end", "avg_core_end", "energy_gap"]


# ------------------------------------------------------------------ dishes
def dishes():
    y = yaml.safe_load(open(REVB_RECIPES))
    out = {}
    for k, d in y["dishes"].items():
        kit = y["kits"][d["kit"]]["contents_g"]
        solids = sum(v for n, v in kit.items() if n != "meat_sauce")
        sauce = sum(d["doses_g"].values()) + kit.get("meat_sauce", 0)
        kind = "ravioli" if "ravioli" in kit else "gnocchi" if "gnocchi" in kit else "penne"
        thick = 1.0 if "cream" in k else 0.75 if k != "ragu" else 0.5
        out[k] = dict(solids=solids, sauce=sauce, kind=kind, thick=thick, finish=y["finishes"][d["finish"]]["net_g"] + 2,
                      cook=d["cook"], mix=d["mix_s"], cream=d["doses_g"].get("cream", 0) >= 100)
    return out


def draw(dish, n, seed=0, beta=25.0, rpm=18.0, start=(3.0, 8.0), frozen=False, renew=(0.25, 0.65), scale=1.0, first_dish=None):
    """random kitchens.  Ranges and where they come from are listed in test-log.md"""
    r = np.random.default_rng(seed)
    U = lambda a, b: r.uniform(a, b, n)
    LU = lambda a, b: np.exp(r.uniform(np.log(a), np.log(b), n))
    solids, sauce = dish["solids"] * scale / 1000, dish["sauce"] * scale / 1000
    vol = (solids + sauce) / 1.0                         # litres, about 1.0 kg/l once sauce fills the gaps
    a_side, a_end, a_free = wetted(vol, beta)
    spread = U(1.0, 1.6)                                 # turning drags the food up the wall
    Aside = a_side * spread
    period = 60.0 / rpm
    tc = Aside / a_side * 0.17 / (2 * np.pi * R / period)            # contact time of a wall spot with the food
    Kw = U(*renew) * 2 * np.sqrt(0.50 * 1040 * 3600 / (np.pi * tc)) * dish["thick"] ** 0.5
    kind = dish["kind"]
    if kind == "penne":
        Lx, nu, af = U(0.0020, 0.0028), np.zeros(n), np.ones(n)
        cL = U(1.0, 1.8)                                 # the coldest piece may stay stuck to a neighbour
    elif kind == "ravioli":
        Lx, nu = U(0.0055, 0.0068), np.zeros(n)
        af, cL = 1 + (Lx / 0.021) ** 2 * 2, U(1.0, 1.12)
    else:
        Lx, nu = U(0.0088, 0.0105), np.ones(n)
        af, cL = 1 + 0.427 * (Lx / 0.0145) ** 2, U(1.0, 1.12)
    fb = U(0.1, 0.9) if kind == "penne" else np.zeros(n)
    Tw0 = U(20, 60) if first_dish is None else np.full(n, first_dish)
    T0 = U(*start)
    cs = 3300.0 if dish["cream"] else 3700.0
    S = np.column_stack([
        U(1800, 4200), Tw0, U(0.78, 0.88), U(1.5, 5.0), Aside, a_end * U(0.2, 0.6), Kw, U(0.1, 0.4), np.full(n, sauce), np.full(n, cs),
        T0 if not frozen else U(2, 6), np.full(n, solids), Lx, nu, LU(150, 700), fb, U(0.35, 0.8), cL, T0, U(0, 1.5),
        U(0.42, 0.56), af, LU(2e-4, 8e-4), LU(5e-6, 6e-5), U(0.2, 0.7), U(0.5, 0.9), U(0.0, 0.05), r.normal(0, 1.5, n),
        np.full(n, a_free), np.full(n, 0.44 if frozen else 0.0), np.zeros(n), U(5, 30), np.full(n, dish["finish"] / 1000), np.full(n, period)])
    return S


def control(P1, Tset, hold, Phold=None, wall=1e3, Tpre=None, thermostat=190.0, mix=15.0):
    return np.array([P1, Tset, hold, P1 if Phold is None else Phold, wall, Tset if Tpre is None else Tpre, thermostat, mix], float)


def run(dish, ctl, n=2000, seed=0, tmax=900.0, dt=0.05, rec=False, **kw):
    S = draw(dish, n, seed, **kw)
    O, TR = simulate(S, ctl, tmax, dt, rec)
    return {k: O[:, i] for i, k in enumerate(OUT_NAMES)}, TR, S


def short(o):
    p = lambda k, q: round(float(np.percentile(o[k], q)), 1)
    return dict(core75_share=round(float((o["core_max"] >= 75).mean()), 4), core_p1=p("core_max", 1), core_median=p("core_max", 50),
                time_total_s=[p("t_end", 50), p("t_end", 95)], time_to_target_s=[p("t_target", 50), p("t_target", 95)],
                ir_ahead_of_core_c=[p("ir_lead", 50), p("ir_lead", 95)], water_lost_g=[p("water_g", 50), p("water_g", 95)],
                wall_max_c=[p("wall_max", 50), p("wall_max", 95)], scorch_index=[p("scorch", 50), p("scorch", 95)],
                served_c=[p("served_c", 5), p("served_c", 50)])


if __name__ == "__main__":
    D = dishes()
    POW = {"high": 3500.0, "medium": 2300.0, "low": 1200.0}
    res = {}
    for k, d in D.items():
        c = d["cook"]
        ctl = control(POW[c["power"]], c["target_c"], c["hold_s"], mix=d["mix"])
        o, _, _ = run(d, ctl, rpm=8.0 if c.get("gentle") else 18.0)
        res[k] = short(o)
        print(k, json.dumps(res[k]))
