"""Test F: peristaltic pumps and tubes.  Pressure loss of thick (power-law) food in a tube, when the suction tube
starts to flatten, how long a dose takes and how far off it is.

    python3 f_pumps.py            all liquids, both pump places
    python3 f_pumps.py extras     only: spice paste thinned 1:1, shorter suck-back, dosing that always starts at the same roller position

Laminar power-law pipe flow: dp = 4 L/D * K * (8V/D * (3n+1)/(4n))^n    (checked against direct integration below)
"""
from __future__ import annotations
import json, os
import numpy as np
import yaml
from geom import HERE, REVB, REVB_RECIPES, machine

G = 9.81
# where the pump sits: suction length, suction lift, discharge length (m)
PLACES = {"spec: pump panel above the counter": (1.3, 0.7, 1.0), "pump low, beside the containers": (0.45, 0.2, 2.1)}
WALLS = {"soft tube, 1.6 mm wall": (30e3, 60e3), "stiff tube, 2.4 mm wall or more": (55e3, 85e3)}
#   Pa below atmosphere at which a pump tube no longer opens again by itself.  From catalogue suction lifts (about 5-6.5 m of water for
#   thin-walled, 8.8 m for thick-walled silicone tube when new), reduced for wear and warm tubes.  Not measured on our tubes.
IDS = [1.6, 3.2, 4.8, 6.4, 7.9, 9.5, 12.7]          # mm
ML_REV = {1.6: 0.22, 3.2: 0.8, 4.8: 1.7, 6.4: 2.8, 7.9: 3.8, 9.5: 5.5, 12.7: 10.0}   # typical three-roller heads (catalogue order of size)
# density, K (Pa.s^n) and n ranges, dose range in the demo recipes (g)
LIQ = {
    "cream": dict(rho=1010, K=(0.01, 0.15), n=(0.85, 1.0)),
    "tomato": dict(rho=1040, K=(5.0, 25.0), n=(0.25, 0.40)),
    "spice": dict(rho=1060, K=(10.0, 30.0), n=(0.25, 0.40)),
    "brine": dict(rho=1195, K=(0.0018, 0.0028), n=(1.0, 1.0)),
    "truffle_oil": dict(rho=915, K=(0.06, 0.16), n=(1.0, 1.0)),
    "spice_thinned_1_to_1": dict(rho=1030, K=(1.0, 4.0), n=(0.35, 0.50)),       # guess: half the solids makes a paste about 8 times thinner
}


def dp(K, n, D, Q, L):
    """Pa, D in m, Q in m3/s"""
    V = Q / (np.pi * D * D / 4)
    return 4 * L / D * K * (8 * V / D * (3 * n + 1) / (4 * n)) ** n


def reynolds(K, n, D, Q, rho):
    V = Q / (np.pi * D * D / 4)
    return rho * V ** (2 - n) * D ** n / (K * 8 ** (n - 1) * ((3 * n + 1) / (4 * n)) ** n)


def check_formula():
    """integrate the velocity profile numerically and compare the flow"""
    K, n, D, L, P = 15.0, 0.3, 0.0095, 1.3, 30e3
    R = D / 2
    r = np.linspace(0, R, 20001)
    tau = P * r / (2 * L)
    rate = (tau / K) ** (1 / n)
    v = np.concatenate([np.cumsum((0.5 * (rate[1:] + rate[:-1]) * np.diff(r))[::-1])[::-1], [0]])
    Q = np.trapezoid(2 * np.pi * r * v, r)
    return P, float(dp(K, n, D, Q, L))


def real_flow(Q0, K, n, rho, D, pflat, L, h):
    """flow that really passes when the pump tube fills more slowly as suction rises: Q = Q0 (1 - (ps/pflat)^2)"""
    lo, hi = 0.0, Q0
    for _ in range(50):
        q = 0.5 * (lo + hi)
        ps = rho * G * h + dp(K, n, D, max(q, 1e-12), L)
        want = Q0 * max(0.0, 1 - (ps / pflat) ** 2)
        if want > q:
            lo = q
        else:
            hi = q
    return q, rho * G * h + dp(K, n, D, max(q, 1e-12), L)


def study(liq, d_mm, g_s, dose, n=3000, seed=0, suck_g=None, place="spec: pump panel above the counter", wall="soft tube, 1.6 mm wall", roller=1.0):
    """roller = share of one pulse that is left to chance (1 = start anywhere, 0.1 = start at a marked position)"""
    r = np.random.default_rng(seed)
    p = LIQ[liq]
    rho = p["rho"]
    K = np.exp(r.uniform(np.log(p["K"][0]), np.log(p["K"][1]), n))
    nn = r.uniform(*p["n"], n)
    pf = r.uniform(*WALLS[wall], n)
    LS, H, LD = PLACES[place]
    D = d_mm / 1000
    Q0 = g_s / rho / 1000
    flow, ps = np.array([real_flow(Q0, a, b, rho, D, c, LS, H) for a, b, c in zip(K, nn, pf)]).T
    pd = dp(K, nn, D, flow, LD) + rho * G * (0.7 - H)
    f = flow * rho * 1000                                     # g/s
    # dose error.  The pump is calibrated once with "this week's" sauce; from then on the sauce batch, wear, the roller position and the
    # sucked-back column change
    K2 = K * np.exp(r.normal(0, 0.25, n))                     # batch / temperature changes: +-25 %
    f2 = np.array([real_flow(Q0, a, b, rho, D, c, LS, H)[0] for a, b, c in zip(K2, nn, pf)]) * rho * 1000
    pulse = ML_REV[d_mm] / 3 * rho / 1000                     # one roller = one pulse, g
    col = suck_g if suck_g is not None else 0.12 * np.pi * D * D / 4 * rho * 1000
    err = dose * (f2 / np.maximum(f, 1e-9) - 1) + dose * r.normal(0, 0.015, n) + r.uniform(-0.5, 0.5, n) * pulse * roller + col * r.normal(0, 0.12, n)
    return dict(tube_id_mm=d_mm, pump_rpm=round(g_s / rho * 1000 / ML_REV[d_mm] * 60), wanted_g_s=g_s,
                flow_g_s=[round(float(np.percentile(f, q)), 2) for q in (5, 50, 95)],
                suction_kpa=[round(float(np.percentile(ps, q)) / 1000, 1) for q in (5, 50, 95)],
                discharge_kpa=[round(float(np.percentile(pd, q)) / 1000, 1) for q in (5, 50, 95)],
                starved_share=round(float((f < 0.9 * g_s).mean()), 3),
                dose_g=dose, dose_time_s=[round(float(np.percentile(dose / np.maximum(f, 1e-6), q)), 1) for q in (50, 95)],
                dose_error_g_95=round(float(np.percentile(np.abs(err), 95)), 2), dose_error_pct_95=round(float(np.percentile(np.abs(err), 95)) / dose * 100, 1),
                line_content_g=round(float((LS + LD) * np.pi * D * D / 4 * rho * 1000)), re_max=round(float(reynolds(K, nn, D, flow, rho).max())))


def hangs(liq, d_mm):
    """does the column stay in an open vertical nozzle?  thick food: yield-like stress K*(0.1/s)^n against its weight; thin: surface tension"""
    p = LIQ[liq]
    D = d_mm / 1000
    tau = np.array([p["K"][0] * 0.1 ** p["n"][1], p["K"][1] * 0.1 ** p["n"][0]])
    need = p["rho"] * G * D / 4
    cap = 3.7 * np.sqrt(0.045 / (p["rho"] * G)) * 1000        # largest tube a flat meniscus can hold, mm
    return dict(stress_needed_pa=round(need, 1), stress_available_pa=[round(float(t), 1) for t in tau], largest_id_held_by_surface_tension_mm=round(float(cap), 1))


def extras():
    """spice paste is the smallest dose of the thickest food: what makes it accurate?"""
    t = {}
    thin = "spice_thinned_1_to_1"
    for place in PLACES:
        for name, liq, dose, roller, back in (("paste as is, 12 cm suck-back", "spice", 15, 1.0, 0.12), ("paste as is, 2 cm suck-back", "spice", 15, 1.0, 0.02),
                                              ("paste as is, 2 cm suck-back, starts at a marked roller position", "spice", 15, 0.1, 0.02),
                                              ("paste thinned 1:1 (double dose), 12 cm suck-back", thin, 30, 1.0, 0.12), ("paste thinned 1:1 (double dose), 2 cm suck-back", thin, 30, 1.0, 0.02),
                                              ("paste thinned 1:1 (double dose), 2 cm suck-back, starts at a marked roller position", thin, 30, 0.1, 0.02)):
            for d in (6.4, 7.9, 9.5):
                col = back * np.pi * (d / 1000) ** 2 / 4 * LIQ[liq]["rho"] * 1000
                r = study(liq, d, 2.0, dose, suck_g=col, place=place, wall="stiff tube, 2.4 mm wall or more", roller=roller)
                t[f"{place} | {name} | {d} mm"] = {k: r[k] for k in ("starved_share", "dose_time_s", "dose_error_g_95", "dose_error_pct_95", "line_content_g")}
                print(f"  {place[:28]:28s} {name:86s} {d:4} mm  starved {r['starved_share']*100:3.0f} %  time {r['dose_time_s']} s  error95 {r['dose_error_g_95']} g = {r['dose_error_pct_95']} %")
    return t


if __name__ == "__main__":
    import sys
    if "extras" in sys.argv:
        fn = os.path.join(HERE, "results", "f_pumps.json")
        old = json.load(open(fn))
        old["spice_extras"] = extras()
        json.dump(old, open(fn, "w"), indent=1)
        sys.exit()
    out = {"formula_check_pa": check_formula()}
    print("formula check: pressure put in %.0f Pa, formula gives %.0f Pa" % out["formula_check_pa"])
    P = machine(REVB)["pumps"]
    y = yaml.safe_load(open(REVB_RECIPES))
    big = {}
    for d in y["dishes"].values():
        for k, v in {**d.get("doses_g", {}), **d.get("after_heat_g", {})}.items():
            big[k] = max(big.get(k, 0), v)
    big["cream"] = max(big["cream"], 300)
    big["tomato"] = max(big["tomato"], 300)
    small = dict(cream=30, tomato=200, spice=5, brine=3, truffle_oil=2)
    out["largest_dose_g"] = big
    for liq, p in P.items():
        gs = p["g_per_rev"] * p["rpm"] / 60
        d_cfg = float(np.sqrt(p["line_g"] / LIQ[liq]["rho"] * 1e-3 / 2.3 * 4 / np.pi) * 1000)
        near = min(IDS, key=lambda d: abs(d - d_cfg))
        print(f"\n{liq}: config {gs:.2f} g/s, line content {p['line_g']} g means about {d_cfg:.1f} mm tube; biggest dose {big[liq]} g")
        out[liq] = dict(config_g_s=round(gs, 2), config_tube_mm=round(d_cfg, 1), layouts={})
        for place in PLACES:
            for wall in WALLS:
                rows = []
                for d in IDS:
                    if (liq in ("cream", "tomato", "spice") and d < 4.8 and d != near) or (liq == "truffle_oil" and d > 4.8) or (liq == "brine" and d > 6.4):
                        continue
                    s = study(liq, d, gs, big[liq], suck_g=p["suck_back_g"] if d == near else None, place=place, wall=wall)
                    s["small_dose"] = {k: study(liq, d, gs, small[liq], place=place, wall=wall)[k] for k in ("dose_g", "dose_error_g_95")}
                    s["hang"] = hangs(liq, d)
                    rows.append(s)
                out[liq]["layouts"][f"{place} | {wall}"] = rows
                print(" ", place, "|", wall)
                for s in rows:
                    print(f"     ID {s['tube_id_mm']:4} mm {s['pump_rpm']:4d} rpm  suction {s['suction_kpa']} kPa  flow {s['flow_g_s']} g/s  starved in {s['starved_share']*100:.0f} %  "
                          f"dose {s['dose_g']} g in {s['dose_time_s']} s  error95 {s['dose_error_g_95']} g ({s['dose_error_pct_95']} %)  small dose {s['small_dose']}  line {s['line_content_g']} g  discharge {s['discharge_kpa']}")
    out["spice_extras"] = extras()
    json.dump(out, open(os.path.join(HERE, "results", "f_pumps.json"), "w"), indent=1)
