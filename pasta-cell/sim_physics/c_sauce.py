"""Test C, the parts rigid pieces cannot show: running sauce at the drum lip, the film that stays in the drum, splashing.
Hand formulas with wide input ranges, so read the results as "about".

    python3 c_sauce.py
"""
from __future__ import annotations
import json, os
import numpy as np
from geom import Drum, Funnel, HERE

G = 9.81
D = Drum()


def lip_stream(tilt_dps=(7, 20), n=4000, seed=1, litres=(0.2, 0.45)):
    """thin sauce: at which drum angle does it reach the lip, and where does it cross a given height?
    Level pool in the turning drum, broad-crested overflow at the lip: v = sqrt(g h), h from the volume that must leave per second."""
    r = np.random.default_rng(seed)
    beta = np.radians(np.linspace(30, -45, 301))
    s = np.linspace(0, D.length, 120)

    def held(b):
        """litres the drum holds at this angle with the surface at the lip"""
        q0 = (s * np.sin(b) - (D.length * np.sin(b) - D.r * np.cos(b))) / np.cos(b)
        q0 = np.clip(q0, -D.r, D.r)
        th = np.arccos(q0 / D.r)
        return np.trapezoid(D.r ** 2 * (th - np.sin(th) * np.cos(th)), s) * 1000

    cap = np.array([held(b) if b > 0 else 0.0 for b in beta])
    out = []
    for _ in range(n):
        V = r.uniform(*litres)
        w = np.radians(r.uniform(*tilt_dps))
        k = np.argmax(cap < V)                                   # first angle at which it runs over
        b0 = beta[k]
        # overflow lasts while the pool empties; take speeds at the start and near the end
        for frac in (0.1, 0.5, 0.9):
            b = b0 - frac * max(b0 + np.radians(4), np.radians(6))
            width = 2 * D.r * np.sin(np.radians(r.uniform(25, 45)))
            q = V / 1000 / max((b0 + np.radians(4)) / w, 0.4)
            h = (q / width / np.sqrt(G)) ** (2 / 3)
            v = np.sqrt(G * h) + max(0.0, -np.sin(b)) * r.uniform(0.2, 0.6)
            lip = D.low_lip(np.degrees(b))
            out.append((np.degrees(b), lip[0], lip[1], v))
    o = np.array(out)
    res = {}
    for z in (0.985, 0.950, 0.890, 0.855):
        fall = o[:, 2] - z
        th = np.radians(np.minimum(o[:, 0], 0))
        vy, vz = o[:, 3] * np.cos(th), -o[:, 3] * np.sin(th)
        t = (-vz + np.sqrt(vz ** 2 + 2 * G * fall)) / G
        y = o[:, 1] - vy * t
        res[f"Z{z*1000:.0f}"] = [round(float(np.percentile(y, q)) * 1000) for q in (1, 50, 99)]
    res["drum_angle_when_it_starts"] = [round(float(np.percentile(o[::3, 0], q))) for q in (1, 50, 99)]
    res["speed_at_lip_m_s"] = [round(float(np.percentile(o[:, 3], q)), 2) for q in (1, 50, 99)]
    return res


def film(n=20000, seed=2):
    """sauce left on the non-stick wall.  Two limits: slow draining of a viscous film, and a yield stress that holds a film for ever"""
    r = np.random.default_rng(seed)
    lu = lambda a, b: np.exp(r.uniform(np.log(a), np.log(b), n))
    out = {}
    for name, mu, ty in (("thin cream", lu(0.01, 0.06), np.zeros(n)), ("thick cream sauce", lu(0.08, 0.6), r.uniform(0, 2, n)), ("tomato sauce", lu(0.3, 1.5), r.uniform(1, 8, n))):
        area = r.uniform(0.12, 0.25, n)                          # wall touched by the dish
        for t in (3.0, 8.0):
            sl = np.sin(np.radians(45))
            drain = (2 / 3) * np.sqrt(mu * D.length / (1030 * G * sl * t))
            hold = ty / (1030 * G * sl)
            wiped = r.uniform(0.25, 0.7, n)                      # the pasta that slides out wipes part of it off
            g = np.minimum(np.maximum(drain, hold), 0.002) * area * 1030 * 1000 * wiped
            out[f"{name}, {t:.0f} s at the pour angle"] = [round(float(np.percentile(g, q))) for q in (5, 50, 95)]
    return out


def splash(n=20000, seed=3):
    """falling sauce: splashing number K = We^0.5 Re^0.25.  On a wet surface droplets are thrown up above about 60-170 (sources differ)."""
    r = np.random.default_rng(seed)
    lu = lambda a, b: np.exp(r.uniform(np.log(a), np.log(b), n))
    out = {}
    for name, mu in (("thin cream", (0.01, 0.06)), ("thick cream sauce", (0.08, 0.6)), ("tomato sauce", (0.3, 1.5))):
        for case, drop in (("from the lip straight into the bowl", r.uniform(0.28, 0.36, n)), ("from the funnel outlet", r.uniform(0.12, 0.17, n)), ("deck 60 mm lower, from the lip", r.uniform(0.34, 0.42, n))):
            v = np.sqrt(2 * G * drop + r.uniform(0, 0.5, n) ** 2)
            d = lu(0.004, 0.015)
            m = lu(*mu)
            K = np.sqrt(1030 * v ** 2 * d / 0.045) * (1030 * v * d / m) ** 0.25
            lim = r.uniform(60, 170, n)
            up = r.uniform(0.1, 0.45, n) * v * np.sin(np.radians(r.uniform(45, 80, n)))
            height = up ** 2 / 2 / G
            free = r.uniform(0.018, 0.045, n)                    # rim above the food while the bowl fills
            out[f"{name}, {case}"] = dict(speed_m_s=[round(float(np.percentile(v, q)), 1) for q in (5, 95)], share_that_splashes=round(float((K > lim).mean()), 2),
                                          share_with_droplets_over_the_rim=round(float(((K > lim) & (height > free)).mean()), 2))
    return out


if __name__ == "__main__":
    o = dict(running_sauce_lands_at_y_mm=lip_stream(), sauce_left_in_drum_g=film(), splash=splash())
    print("thin sauce crosses these heights at Y (1, 50, 99 %):", json.dumps(o["running_sauce_lands_at_y_mm"]))
    print("sauce left in the drum, g (5, 50, 95 %):")
    for k, v in o["sauce_left_in_drum_g"].items():
        print("  ", k, v)
    print("splashing")
    for k, v in o["splash"].items():
        print("  ", k, v)
    json.dump(o, open(os.path.join(HERE, "results", "c_sauce.json"), "w"), indent=1)
