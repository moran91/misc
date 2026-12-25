"""Test G: bowl wheel.  How fast may the wheel turn before sauce comes over the rim or the bowl tips?

    python3 g_wheel.py

Worst case for spilling: the dish behaves like a thin soup.  First sloshing mode of a round bowl as a weakly damped
oscillator, driven by the start, the stop and the curve.  Real saucy pasta is far stiffer, so this is on the safe side.
"""
from __future__ import annotations
import json, os
import numpy as np
from geom import HERE, trapezoid, trapezoid_time

G = 9.81
R_PATH, STEP = 0.170, 72.0
FILL, RIM, R_TOP, R_BOT = 0.050, 0.068, 0.092, 0.075


def slosh_freq(fill):
    r = R_BOT + (R_TOP - R_BOT) * fill / RIM
    k = 1.841 / r
    return np.sqrt(G * k * np.tanh(k * fill)), r


def rise(v, a, fill=FILL, zeta=0.03, step=STEP, jerk_t=0.0):
    """largest rise of the liquid at the wall (m) for a move of `step` deg at v deg/s, a deg/s2.  Two horizontal directions."""
    w, r = slosh_freq(fill)
    T = trapezoid_time(step, v, a)
    dt = 0.0005
    n = int((T + 2.0) / dt)
    t = np.arange(n) * dt
    pv = np.array([trapezoid(x, step, v, a)[1] for x in t])       # deg/s
    if jerk_t:                                                    # smoothed start and stop
        k = max(1, int(jerk_t / dt))
        pv = np.convolve(pv, np.ones(k) / k, "same")
    om = np.radians(pv)
    al = np.gradient(om, dt)
    acc = np.stack([al * R_PATH, om ** 2 * R_PATH])                # along the path, towards the centre
    q, qd = np.zeros(2), np.zeros(2)
    m = 0.0
    for i in range(n):
        qdd = -2 * zeta * w * qd - w * w * q + w * w * acc[:, i] / G * r
        qd += qdd * dt
        q += qd * dt
        m = max(m, float(np.hypot(*q)))
    return m, T


def tip_margin(a, push_h=0.025, cg=0.035, base=0.070, mu=0.35):
    """bowl pushed by the wheel pocket at push_h above the deck.  Ratio of holding to tipping moment about its base edge (>1 = stays flat)"""
    acc = np.radians(a) * R_PATH
    F = acc + mu * G                                               # per kg, pushing force needed against friction
    tipping = abs(F * push_h - acc * cg)
    return G * base / max(tipping, 1e-9)


if __name__ == "__main__":
    out = {}
    w, r = slosh_freq(FILL)
    out["slosh_hz"] = round(w / 2 / np.pi, 2)
    # check of the oscillator: slow constant push must give the static tilt r*a/g
    print("first slosh mode %.2f Hz; freeboard %.0f mm" % (out["slosh_hz"], (RIM - FILL) * 1000))
    for z in (0.02, 0.10):
        m, T = rise(40, 60, zeta=z)
        print(f"config 40 deg/s, 60 deg/s2: rise {m*1000:.1f} mm (damping {z}), step takes {T:.2f} s, tipping margin {tip_margin(60):.1f}")
    out["config"] = dict(v=40, a=60, rise_mm=round(rise(40, 60, zeta=0.02)[0] * 1000, 1), step_s=round(rise(40, 60)[1], 2), tip_margin=round(tip_margin(60), 1))
    rows = []
    print("rise in mm (thin soup, damping 2 %); step time in s")
    for a in (60, 100, 150, 200, 300, 450, 600):
        row = []
        for v in (40, 60, 80, 120):
            m, T = rise(v, a, zeta=0.02)
            row.append((round(m * 1000, 1), round(T, 2)))
            rows.append(dict(v=v, a=a, rise_mm=round(m * 1000, 1), step_s=round(T, 2)))
        print("  a", a, dict(zip((40, 60, 80, 120), row)))
    out["grid"] = rows
    full = {}
    for fill in (0.050, 0.055, 0.060, 0.063):
        free = (RIM - fill) * 1000
        best = None
        for a in (60, 80, 100, 120, 150, 200, 250, 300):
            for v in (40, 50, 60, 80, 100):
                m, T = rise(v, a, fill=fill, zeta=0.02)
                if m * 1000 <= free / 2 and (best is None or T < best[2]):      # safety factor 2
                    best = (v, a, round(T, 2), round(m * 1000, 1))
        full[f"{int(fill*1000)} mm"] = dict(freeboard_mm=round(free), fastest_with_factor_2=best)
        print("fill", int(fill * 1000), "mm: freeboard", round(free), "mm, fastest move that uses at most half of it (v, a, s, mm):", best)
    out["limits"] = full
    # half time step
    json.dump(out, open(os.path.join(HERE, "results", "g_wheel.json"), "w"), indent=1)
