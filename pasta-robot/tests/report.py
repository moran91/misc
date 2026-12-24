"""Runs busy services and prints what a head chef and an engineer would ask about."""
import statistics as st
import sys
from collections import Counter
from multiprocessing import Pool

from helpers import service


def grade(cfg, sim, ctl):
    done = [o for o in ctl.orders if o.ready_at]
    waits = sorted((o.ready_at - o.placed) / 60 for o in done)
    served = {n: [f for _, lane, f in sim.served if lane == n] for n in ctl.lanes}
    foods = [f for n in ctl.lanes for f, (_, fit) in zip(served[n], ctl.poured[n]) if fit]
    hours = max(o.ready_at for o in done) / 3600 if done else 1
    return {
        "orders": len(ctl.orders), "ready": len(done), "per_hour": round(len(done) / hours, 1),
        "wait_median_min": round(st.median(waits), 1) if waits else None,
        "wait_p90_min": round(waits[int(len(waits) * 0.9)], 1) if waits else None,
        "temp_min_c": round(min(f.temp for f in foods)), "temp_max_c": round(max(f.temp for f in foods)),
        "peak_min_c": round(min(f.peak_c for f in foods)),
        "doneness": (round(min(f.doneness for f in foods), 2), round(max(f.doneness for f in foods), 2)),
        "overcooked": sum(f.doneness > 1.15 for f in foods), "undercooked": sum(f.doneness < 0.95 for f in foods),
        "scorched": sum(f.scorch > 1 for f in foods), "soft_warned": sum(bool(o.warn) for o in done), "by_hand": sum(bool(o.by_hand) for o in ctl.orders),
        "thrown_away": sum(not fit for n in ctl.lanes for _, fit in ctl.poured[n]),
        "restarted": sum(o.note == "restarted" for o in ctl.orders),
        "crashes_spills": dict(Counter(v for _, v in sim.violations)),
        "cook_busy_pct": round(100 * sim.cook.busy_s / sim.t), "cook_trips": sim.cook.trips,
        "refill_breaks": sim.cook.breaks,
        "lane_faults": [t for _, t in ctl.log if "Empty it" in t],
    }


def one(job):
    rate, lanes, seed = job
    return job, grade(*service(per_hour=rate, lanes=lanes, seed=seed))


if __name__ == "__main__":       # report.py RATE LANES SEEDS [RATE LANES SEEDS ...]
    a = sys.argv[1:] or ["30", "AB", "4"]
    jobs = [(float(r), tuple(ln), s) for r, ln, n in zip(a[::3], a[1::3], a[2::3]) for s in range(1, int(n) + 1)]
    with Pool() as pool:
        for (rate, lanes, seed), g in pool.imap(one, jobs):
            print(f"{rate:g}/h lanes {''.join(lanes)} seed {seed}: {g}", flush=True)
