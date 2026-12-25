"""Test H: how many dishes per hour can one drum make, and how long do guests wait?

    python3 h_queue.py

Step times come from the axis speeds in config/machine.yaml, the heating times from results/d_recipes.json, the pour from
test C.  Orders arrive at random (Poisson) for a 4 h service; first come, first served; one drum works on one dish at a time.
"""
from __future__ import annotations
import json, os
import numpy as np
from geom import HERE, REVB, machine, trapezoid_time as tz

M = machine(REVB)
AX, P, DR, W, R, PU = M["axes"], M["pour"], M["drum"], M["wash"], M["rack"], M["pumps"]
MIX = {"cream_mushroom": 0.20, "rose": 0.20, "tomato": 0.20, "ragu": 0.10, "ravioli_cream": 0.15, "gnocchi_rose": 0.15}   # my guess of a menu mix


def move(ax, d):
    return tz(d, AX[ax]["v"], AX[ax]["a"])


def cup_trip(rng, n, tilt, extra=0.0):
    """loader: time from the start until the cup is empty and out of the zone; time from the moment it enters the zone until it has left"""
    x = rng.choice(R["columns_x"], n)
    y = rng.choice(list(R["rows_y"].values()), n)
    dz = R["travel_z"] - R["pick_z"]
    pick = np.array([move("x", abs(1000 - a)) for a in x]) * 0.5 + 2 * move("z", dz) + 2.0 + 1.0            # get there, down, grip, weigh, up
    xy = np.maximum([move("x", 1320 - a) for a in x], [move("y", abs(b - P["y"])) for b in y])
    zone_in = move("x", 320) + move("z", R["travel_z"] - P["z"])
    tip = 2 * move("tilt", tilt) + P["shakes"] * 2 * move("tilt", P["shake_deg"]) + 0.5 + extra + 1.0           # + weigh
    out = move("z", R["travel_z"] - P["z"]) + move("x", 320)
    return pick + xy + tip + out, zone_in + tip + out


def service(rng, n, heat, dish_p, wash_scale=1.0, overlap=False):
    """seconds the drum is busy with one dish, and seconds from its start until the bowl stands in the window"""
    names = list(MIX)
    d = rng.choice(len(names), n, p=dish_p)
    w = rng.uniform(7, 20, n)                                              # deg/s of the cook head's own tilt motor: not published
    tilt = lambda deg: deg / w + 0.7
    trip, zone = cup_trip(rng, n, P["tilt_deg"])
    dose = np.array([25, 24, 26, 6, 18, 19])[d] + 2.0                      # pumps side by side, longest one counts
    H = np.array([rng.choice(heat[k], n) for k in names])[d, np.arange(n)]
    load, cook, pour = DR["load_deg"], DR["cook_deg"], DR["pour_deg"]
    t_fill = (zone if overlap else trip) + tilt(load - cook) + (0 if overlap else 0.0)
    t_heat = np.maximum(H, dose + 20)
    t_fin = tilt(load - cook) + zone + tilt(load - cook) + 13.0            # finish cup waits outside the zone; mix
    t_pour = 5.0 + tilt(cook - pour) + 4.0 + 2.0                           # trough away, tip, hold, weigh
    ready = t_fill + t_heat + t_fin + t_pour + tilt(cook - pour) * 0 + move("wheel", M["wheel"]["station_deg"]) + 1.0
    t_wash = 5.0 + tilt(cook - pour) + W["cycles"] * (7.0 + W["spin_s"] + 2 * tilt(cook - pour) + W["drain_s"]) + tilt(load - cook)
    busy = ready + wash_scale * t_wash
    return busy, ready, dict(fill=float(np.mean(t_fill)), heat=float(np.mean(t_heat)), finish=float(np.mean(t_fin)), pour=float(np.mean(t_pour)), wash=float(np.mean(wash_scale * t_wash)))


def day(rng, rate, heat, drums=1, hours=4.0, **kw):
    n = rng.poisson(rate * hours)
    if n == 0:
        return np.array([])
    t = np.sort(rng.uniform(0, hours * 3600, n))
    busy, ready, _ = service(rng, n, heat, np.array(list(MIX.values())), **kw)
    free = np.zeros(drums)
    wait = np.empty(n)
    for i in range(n):
        k = int(np.argmin(free))
        s = max(t[i], free[k])
        wait[i] = s + ready[i] - t[i]
        free[k] = s + busy[i]
    return wait


def table(name, heat, drums=1, days=400, **kw):
    rng = np.random.default_rng(4)
    busy, ready, parts = service(rng, 20000, heat, np.array(list(MIX.values())), **kw)
    row = dict(drum_busy_s=round(float(busy.mean())), most_per_hour=round(3600 / float(busy.mean()) * drums, 1), alone_ready_min=round(float(np.median(ready)) / 60, 1),
               parts_s={k: round(v) for k, v in parts.items()}, wait_min={})
    for rate in (5, 10, 15, 20):
        w = np.concatenate([day(rng, rate, heat, drums, **kw) for _ in range(days)]) / 60
        row["wait_min"][str(rate)] = [round(float(np.median(w)), 1), round(float(np.percentile(w, 95)), 1)]
    # highest rate at which 95 % of the orders are ready within 20 min
    best = 0.0
    for rate in np.arange(1, 40, 0.5):
        w = np.concatenate([day(rng, rate, heat, drums, **kw) for _ in range(days // 2)]) / 60
        if np.percentile(w, 95) <= 20:
            best = float(rate)
        else:
            break
    row["rate_ok_per_hour"] = best
    print(f"  {name:74s} drum busy {row['drum_busy_s']} s per dish -> at most {row['most_per_hour']}/h; 95 % within 20 min up to {best}/h; wait [median, 95 %] min {row['wait_min']}  {row['parts_s']}", flush=True)
    return row


if __name__ == "__main__":
    d = json.load(open(os.path.join(HERE, "results", "d_recipes.json")))
    demo = {k: np.array(d["demo_recipes"][k]["time_total_s"]) - 15 for k in MIX}
    s = d["sides"]
    safe = {k: np.array([s[f"{k}, 3500 W"]["seconds"][2]]) for k in MIX}                    # 99 % value: before any test in the real drum
    probe = {k: np.array([s[f"{k}, 3500 W"]["seconds"][1]]) for k in MIX}                   # 90 % value: after probe tests (guess of what they will allow)
    thin = dict(probe, ravioli_cream=np.array([s["ravioli only 8 mm thick"]["seconds"][1]]), gnocchi_rose=np.array([s["gnocchi only 12 mm thick"]["seconds"][1]]))
    out = {"note": "wait = order to bowl in the window, min; menu mix " + json.dumps(MIX)}
    print("heating times used (s):", {k: [int(demo[k].mean()), int(safe[k][0]), int(probe[k][0]), int(thin[k][0])] for k in MIX})
    out["demo recipes (cores stay cold, not allowed)"] = table("demo recipes (cores stay cold, not allowed)", demo)
    out["safe times before any real test"] = table("safe times before any real test", safe)
    out["after probe tests"] = table("after probe tests", probe)
    out["after probe tests, thin ravioli and small gnocchi"] = table("after probe tests, thin ravioli and small gnocchi", thin)
    out["same, one wash cycle"] = table("same, one wash cycle", thin, wash_scale=0.55)
    out["same, cup waits at the drum"] = table("same, one wash cycle, next cup already waiting", thin, wash_scale=0.55, overlap=True)
    out["two drums, after probe tests, thin pieces"] = table("two drums, after probe tests, thin pieces (loader and window never the limit)", thin, drums=2)
    # check against the textbook queue: one server, fixed service time, 60 % busy, long run
    rng = np.random.default_rng(1)
    S, lam, n = 300.0, 0.6 / 300.0, 400000
    a = rng.exponential(1 / lam, n)
    w = np.zeros(n)
    for i in range(1, n):
        w[i] = max(0.0, w[i - 1] + S - a[i])
    out["check"] = dict(simulated_mean_wait_s=round(float(w.mean()), 1), formula_s=round(0.6 * S / (2 * 0.4), 1))
    print("check with the M/D/1 formula:", out["check"])
    json.dump(out, open(os.path.join(HERE, "results", "h_queue.json"), "w"), indent=1)
