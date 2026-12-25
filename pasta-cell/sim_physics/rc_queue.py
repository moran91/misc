"""Rev C, question 7: one loader, one or two bath places, one jug, one drum.  Every trip is timed with the speeds in config/machine.yaml.

    python3 rc_queue.py           writes results/rc_queue.json

Orders arrive at random (Poisson) for 4 h, first come first served.  The loader always does the most urgent step that is possible; a basket goes into the
bath so that it is ready when the sauce is.  Heating times: median of rc_drum.py.
"""
from __future__ import annotations
import json, os
import numpy as np
from geom import HERE, machine, trapezoid_time as tz
import revc

M = machine()
AX, RK, BA, JU, PO, DR, WA = M["axes"], M["rack"], M["bath"], M["jug"], M["pour"], M["drum"], M["wash"]
MIX = {"cream_mushroom": 0.20, "rose": 0.20, "tomato": 0.20, "ragu": 0.10, "ravioli_cream": 0.15, "gnocchi_rose": 0.15}     # guess
GRIP, WEIGH, LID = 1.5, 1.0, 2.0          # s: close or open the tool; settle and weigh; wait for the lid after arriving above it
RACK_X = float(np.mean(RK["columns_x"]))
XB = float(np.mean([p["x"] for p in BA["places"].values()]))

BASE = dict(places=2, cycles=int(WA["cycles"]), deg_s=10.0, vz=AX["z"]["v"], dip=dict(penne=90, penne_mush=90, ravioli_mush=350, gnocchi=255), stroke_s=12.0,
            dose=dict(cream_mushroom=57, rose=53, tomato=48, ravioli_cream=41, gnocchi_rose=45, ragu=25), heat=None, hold=dict(tomato=60, ragu=70), hold_all=5.0, mix=35.0,
            pour_hold=14.0, trough=7.0, basket_tomatoes=False, cheese_first=False)


def setup(o):
    P = {**BASE, **(o or {})}
    if P["heat"] is None:
        h = json.load(open(os.path.join(HERE, "results", "rc_drum.json")))["heating"]
        P["heat"] = {k: h[f"{k}, 3500 W"]["seconds_to_90C"][0] for k in MIX}
    z = lambda d: tz(d, P["vz"], AX["z"]["a"])
    x = lambda a, b: tz(a - b, AX["x"]["v"], AX["x"]["a"])
    zt = RK["travel_z"]
    rack, bath, jug, up = z(zt - RK["pick_z"]), z(zt - BA["pick_z"]), z(zt - JU["pick_z"]), z(zt - PO["z"])
    th = lambda d: tz(d, AX["tilt"]["v"], AX["tilt"]["a"])
    tip = 2 * th(PO["tilt_deg"]) + PO["shakes"] * 2 * th(PO["shake_deg"]) + 0.5
    X = PO["x"]
    P["zone_t"] = x(X, 1360) + up
    pick = LID + rack + GRIP + WEIGH + rack
    put = LID + rack + GRIP + rack
    # (time before the loader enters the drum zone, time in the zone, time after it)
    P["T1"] = x(X, RACK_X) * 0.6 + pick + x(RACK_X, XB) + bath + GRIP + P["stroke_s"] + bath
    P["T5"] = (x(RACK_X, XB) + bath + GRIP + tz(BA["drain"]["lift_mm"], P["vz"], 600) + BA["drain"]["hold_s"] + 1.0 + z(540) + x(XB, 1360), 2 * P["zone_t"] + tip, x(1360, RACK_X) + put)
    P["T5_lift"] = x(RACK_X, XB) + bath + GRIP                       # until the basket leaves the water
    P["T3"] = P["T6"] = (x(X, RACK_X) * 0.5 + pick + x(RACK_X, 1360), 2 * P["zone_t"] + tip, x(1360, RACK_X) + put)
    P["T4"] = (x(RACK_X, JU["x"]) + jug + GRIP + 1.5 + jug + x(JU["x"], 1360), 2 * P["zone_t"] + 2 * th(PO["tilt_deg"]) + 8.0, x(1360, JU["x"]) + jug + GRIP + jug)
    t = lambda d: d / P["deg_s"] + 0.7
    P["to_cook"], P["to_pour"] = t(DR["load_deg"] - DR["cook_deg"]), t(DR["cook_deg"] - DR["pour_deg"])
    P["pour_s"] = P["trough"] + P["to_pour"] + P["pour_hold"] + 2.0
    P["wash_s"] = P["trough"] + P["to_pour"] + P["cycles"] * (7.0 + WA["spin_s"] + WA["drain_s"]) + (P["cycles"] - 1) * 2 * P["to_pour"] + P["to_pour"] + t(DR["load_deg"] - DR["pour_deg"])
    y = revc.recipes()
    P["ex"] = {k: "extras" in d and not (P["basket_tomatoes"] and k == "tomato") for k, d in y["dishes"].items()}
    P["dips"] = {k: P["dip"][d["basket"]] for k, d in y["dishes"].items()}
    P["holds"] = {k: P["hold"].get(k, P["hold_all"]) if P["ex"][k] else P["hold_all"] for k in y["dishes"]}
    return P


def simulate(P, arrive, kind):
    """list scheduling.  Returns ready time, loader busy seconds, seconds each basket was in the water, drum busy seconds"""
    n = len(arrive)
    loader = drum_free = jug_free = 0.0
    bath = [0.0] * P["places"]
    ready, wet, busy, drum_busy = np.zeros(n), np.zeros(n), 0.0, 0.0
    fill = lambda k: (sum(P["T3"]) if P["ex"][k] else 0) + P["T4"][0] + P["T4"][1]
    after = P["T5"][1] + P["T5"][2] + sum(P["T6"][:2]) + 2 * P["to_cook"] + P["mix"] + P["pour_s"] + P["wash_s"]
    inwater = {}                                                 # dish -> (time the basket went in, place)
    todo1 = 0                                                    # next dish whose basket is still in the rack
    dose_ready = {}

    def need(i, start):
        """when dish i wants its pasta if its drum work starts at `start`"""
        return start + fill(kind[i]) + P["to_cook"] + P["heat"][kind[i]] + P["holds"][kind[i]] + P["to_cook"]

    def baskets(limit, dfree, cur):
        """put later baskets into the bath in the gaps of the loader before `limit`"""
        nonlocal loader, busy, todo1
        while todo1 < n and todo1 <= cur + 2:
            i = todo1
            f = dfree
            for j in range(cur + 1, i):
                f = need(j, max(f, arrive[j])) + after
            want = need(i, max(f, arrive[i])) - P["dips"][kind[i]] - P["T1"] - P["T5_lift"] if i > cur else 0.0
            if P["dips"][kind[i]] > 200:
                want -= 60.0                                     # slow pasta may go in up to 60 s early, still inside its maximum time
            p = int(np.argmin(bath))
            s = max(loader, arrive[i], bath[p] - P["T1"] * 0.7, want)
            if s + P["T1"] > limit:
                return
            loader, busy = s + P["T1"], busy + P["T1"]
            inwater[i] = (loader - P["T1"] * 0.35, p)
            bath[p] = 1e18
            todo1 += 1

    for i in range(n):
        k = kind[i]
        t0 = max(arrive[i], 0.0)
        s = max(jug_free, arrive[i])
        dose_ready[i] = s + P["dose"][k]
        start = max(drum_free, t0)

        def own_basket(earliest):
            nonlocal loader, busy, todo1
            p = int(np.argmin(bath))
            s = max(loader, t0, bath[p] - P["T1"] * 0.7, earliest)
            loader, busy = s + P["T1"], busy + P["T1"]
            inwater[i] = (loader - P["T1"] * 0.35, p)
            bath[p] = 1e18
            todo1 = i + 1

        # when would the jug be in the drum if the loader went for it now, and when must the basket go in to be ready together with the sauce
        a4 = P["T4"]
        x3 = sum(P["T3"]) if P["ex"][k] else 0.0
        jug_est = max(max(loader, start - P["T3"][0]) + x3, dose_ready[i] - a4[0] * 0.4, start - a4[0]) + a4[0] + a4[1]
        want = jug_est + P["to_cook"] + P["heat"][k] + P["holds"][k] + P["to_cook"] - P["dips"][k] - P["T1"] * 0.65
        late = todo1 <= i and want >= jug_est + a4[2] - 10.0       # basket after the jug
        if todo1 <= i and not late:
            own_basket(want)
        if P["ex"][k]:
            a = P["T3"]
            s = max(loader, t0, start - a[0])
            loader, busy = s + sum(a), busy + sum(a)
        s = max(loader, dose_ready[i] - a4[0] * 0.4, start - a4[0])
        jug_out = s + a4[0] + a4[1]
        loader, busy = s + sum(a4), busy + sum(a4)
        jug_free = loader
        if late:
            own_basket(want)
        tin, place = inwater[i]
        t_heat = jug_out + P["to_cook"]
        t_sauce = max(t_heat + P["heat"][k] + P["holds"][k], tin + P["dips"][k])          # the sauce waits for slow pasta
        if P["cheese_first"]:                                    # small cup while the sauce heats: the drum swings to LOAD and back, heat pauses
            t_sauce = max(t_heat + P["heat"][k] + P["holds"][k] + 2 * P["to_cook"] + P["T6"][1], tin + P["dips"][k])
            loader, busy = max(loader, t_heat + 20) + sum(P["T6"]), busy + sum(P["T6"])
        t_load = t_sauce + P["to_cook"]
        a = P["T5"]
        lift = max(t_load - a[0] + P["T5_lift"], tin + P["dips"][k])
        baskets(lift - P["T5_lift"], t_load + after, i)                                     # free time while the drum heats
        s = max(loader, lift - P["T5_lift"])
        wet[i] = s + P["T5_lift"] - tin
        bath[place] = s + P["T5_lift"]
        loader, busy = max(s + a[0], t_load) + a[1] + a[2], busy + sum(a)
        if P["cheese_first"]:
            out = loader - P["T5"][2]
        else:
            a = P["T6"]
            s = loader
            out = s + a[0] + a[1]
            loader, busy = s + sum(a), busy + sum(a)
        done = out + P["to_cook"] + P["mix"] + P["pour_s"]
        ready[i] = done + tz(72, AX["wheel"]["v"], AX["wheel"]["a"]) + 0.5
        drum_free = done + P["wash_s"]
        drum_busy += drum_free - (jug_out - P["T4"][1])
        baskets(loader + 60, drum_free, i)
    return ready, busy, wet, drum_busy, max(drum_free, loader)


def study(name, over=None, days=150, rates=(5, 8, 10, 12, 15), show=True):
    P = setup(over)
    names, pr = list(MIX), np.array(list(MIX.values()))
    alone = {k: round(float(simulate(P, np.zeros(1), [k])[0][0])) for k in names}
    rng = np.random.default_rng(2)
    kind = [names[j] for j in rng.choice(6, 400, p=pr)]
    r, busy, wet, db, end = simulate(P, np.zeros(400), kind)
    dmax = {k: P["dips"][k] for k in names}
    row = dict(dishes_per_hour_max=round(3600 * 399 / (r[-1] - r[0]), 1), alone_s=alone, alone_mean_s=round(float(sum(alone[k] * p for k, p in MIX.items()))), loader_busy_share_at_full_load=round(busy / end, 2),
               drum_busy_share_at_full_load=round(db / end, 2), extra_time_in_water_s_50_95=[round(float(np.percentile([w - P["dips"][k] for w, k in zip(wet, kind)], q))) for q in (50, 95)], wait_min_50_95={}, served_within_15_min={})
    for rate in rates:
        w, lb, tt = [], 0, 0
        for d in range(days):
            m = rng.poisson(rate * 4)
            if not m:
                continue
            a = np.sort(rng.uniform(0, 4 * 3600, m))
            ks = [names[j] for j in rng.choice(6, m, p=pr)]
            rr, b, _, _, e = simulate(P, a, ks)
            w.append(rr - a); lb += b; tt += max(e, 4 * 3600)
        w = np.concatenate(w) / 60
        row["wait_min_50_95"][str(rate)] = [round(float(np.median(w)), 1), round(float(np.percentile(w, 95)), 1)]
        row["served_within_15_min"][str(rate)] = round(float((w <= 15).mean()), 2)
        row.setdefault("loader_busy_share", {})[str(rate)] = round(lb / tt, 2)
    if show:
        print(f"{name:66s} max {row['dishes_per_hour_max']}/h alone {row['alone_mean_s']} s loader {row['loader_busy_share_at_full_load']} drum {row['drum_busy_share_at_full_load']} wait {row['wait_min_50_95']}", flush=True)
    return row


if __name__ == "__main__":
    res = dict(note="wait = order until the bowl stands in the window, minutes [median, 95 %]; menu mix " + json.dumps(MIX))
    P = setup(None)
    res["seconds"] = {k: (round(float(P[k]), 1) if np.isscalar(P[k]) else [round(float(v), 1) for v in P[k]]) for k in ("T1", "T3", "T4", "T5", "T6", "to_cook", "to_pour", "pour_s", "wash_s")}
    print(res["seconds"])
    t = res["cases"] = {}
    slow = {k: v["seconds_to_90C"][1] for k, v in json.load(open(os.path.join(HERE, "results", "rc_drum.json")))["heating"].items() if "seconds_to_90C" in v}
    C = [("rev C with the safe times, 2 wash cycles, 2 bath places", {}), ("1 wash cycle", dict(cycles=1)), ("1 bath place", dict(places=1)), ("1 wash cycle, tomatoes in the basket", dict(cycles=1, basket_tomatoes=True)),
         ("1 wash cycle, tomatoes in the basket, cheese before the pasta", dict(cycles=1, basket_tomatoes=True, cheese_first=True)), ("1 wash cycle, lift at 400 mm/s", dict(cycles=1, vz=400)), ("1 wash cycle, ravioli 8 mm, gnocchi 12 mm", dict(cycles=1, dip=dict(penne=90, penne_mush=90, ravioli_mush=190, gnocchi=175))),
         ("cooker tilts at 7 deg/s", dict(deg_s=7.0)), ("cooker tilts at 20 deg/s", dict(deg_s=20.0)), ("slow heating (95 % kitchen)", dict(heat={k: slow[f"{k}, 3500 W"] for k in MIX})), ("2900 W", dict(heat={k: json.load(open(os.path.join(HERE, 'results', 'rc_drum.json')))["heating"][f"{k}, 2900 W"]["seconds_to_90C"][0] for k in MIX}))]
    for n, o in C:
        t[n] = study(n, o)
    print("alone", t[C[0][0]]["alone_s"], "within 15 min", t[C[0][0]]["served_within_15_min"], "loader", t[C[0][0]]["loader_busy_share"], "extra water time", t[C[0][0]]["extra_time_in_water_s_50_95"])
    # refill: what runs out first
    y = revc.recipes()
    big = sum(p * (1 + ("extras" in y["dishes"][k] and y["loads"][y["dishes"][k]["extras"]]["cup"] == "pan")) for k, p in MIX.items())
    small = sum(p * (1 + ("extras" in y["dishes"][k] and y["loads"][y["dishes"][k]["extras"]]["cup"] == "small")) for k, p in MIX.items())
    use = {l: sum(p * y["dishes"][k]["jug_g"].get(l, 0) for k, p in MIX.items()) for l in M["pumps"]}
    res["refill_after_dishes"] = dict(big_slots=round(12 / big, 1), small_slots=round(12 / small, 1), **{f"{l} container": round(M["pumps"][l]["tank_g"] / u) for l, u in use.items()}, bowls_on_wheel=4)
    print("refill after dishes", res["refill_after_dishes"])
    json.dump(res, open(os.path.join(HERE, "results", "rc_queue.json"), "w"), indent=1)
