"""Long runs: many orders in a random mix, a person at the machine, light noise on the buses.

    python -m pasta_cell.sim.soak --runs 10 --dishes 30 --jobs 4 [--recipes FILE]

Without --recipes it takes the long menu of recipes.demo12.yaml: 12 dishes, for which the cold counter is too small to hold every
cup twice. The short menu: --recipes config/recipes.demo.yaml. Every run is another machine (its pumps, heater, scales, speeds are drawn from their tolerance range).
"""

import argparse
import json
import os
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

from .. import config
from .operator import Person
from .ptybus import Noise
from .rig import Rig

NOISE = {"lose": 0.0005, "lose_request": 0.0005, "late": 0.0005, "garble": 0.001}         # per telegram


def first_cups(rig) -> dict:
    """What stands in the counter before the first order: only what the screen proposes for an empty one."""
    rig.scan()
    return {r["slot"]: r["type"] for r in rig.machine.inventory.proposals()}


def run(seed: int, dishes: int, noise: bool = True, only: str | None = None, queue: int = 3, trace=None, recipes: str | None = None) -> dict:
    t0 = time.perf_counter()
    with Rig(seed=seed, cfg=config.load(recipes=recipes)) as rig:
        rng = random.Random(f"orders {seed}")
        person = rig.person = Person(rig, random.Random(f"person {seed}"))
        rig.fill_everything(first_cups(rig))
        rig.machine.content.set_clean()
        if noise:
            for b in rig.buses.values():
                b.noise = Noise(**NOISE)
        if trace:
            rig.after_scan.append(trace)
        menu = [only] if only else list(rig.cfg.recipes["dishes"])
        placed = 0
        limit = dishes * 1200 + 1800
        while rig.clock.now() < limit:
            m = rig.machine
            if m is None:                                     # the person has just switched it off
                rig.scan()
                continue
            open_ = [o for o in m.orders.all() if o["s"] in ("waiting", "making", "ready")]
            if m.mode != "stopped" and placed < dishes and sum(o["s"] == "waiting" for o in open_) < queue:
                rig.press("order", dish=rng.choice(menu))
                placed += 1
                continue
            if placed >= dishes and not open_ and m.line.dish is None and m.line.next is None:
                break
            rig.scan()
        m = rig.machine
        rig.check_records()
        records = [r for r in m.records.read_all() if "event" not in r]
        pours = [s["start"] for s in m.timeline if s["step"] == "pour"]
        temps = [b.pour_temp for b, _, _ in rig.monitor.served]
        log = [str(x) for x in rig.whole_log()]
        return {
            "seed": seed, "dishes": dishes, "served": len(rig.monitor.served), "simulated_s": round(rig.clock.now()),
            "finished": placed >= dishes and not [o for o in m.orders.all() if o["s"] in ("waiting", "making", "ready")],
            "violations": rig.monitor.found, "alarms": [a for a in person.alarms if a[1] != "POWER_UP"],
            "refused": [(r["n"], r["dish"], r["result"], r.get("why")) for r in records if r["result"] != "ready"],
            "failed_orders": sum(o["s"] == "failed" for o in m.orders.all()), "records": len(records),
            "coldest": min(temps, default=None), "hottest": max(temps, default=None),
            "between_pours": [round(b - a) for a, b in zip(pours, pours[1:])],
            "bus": {n: {a: dict(vars(s)) for a, s in b.stats.items()} for n, b in m.buses.items()},
            # how much lighter (+) or heavier (-) than expected the bowls were, in percent
            "light_pct": [round(100 * (1 - r["poured_g"] / r["expected_g"]), 2) for r in records if r.get("expected_g") and r.get("poured_g")],
            "clean_jugs": sum("clean jug was put in" in x for x in log), "loadings": sum("loading finished" in x for x in log),
            "thrown_cups": person.thrown, "left_cups": sum(c is not None and c.food.mass > 0.5 * c.net_at_load for c in (rig.world.rack[n] for n in rig.world.slots)),
            "warmest_core": round(rig.monitor.warmest_core, 2),
            "turned_again": sum("missing in the bowl after turn 1" in x for x in log),
            "notes": sorted(person.told), "longest_scan_s": round(m.longest_scan, 3),
            "seconds": round(time.perf_counter() - t0), "log": rig.whole_log(),
        }


def _job(args):
    try:
        return run(*args[:4], recipes=args[4])
    except Exception as e:                                    # a crash of the test itself must not hide
        import traceback
        return {"seed": args[0], "dishes": args[1], "served": 0, "finished": False, "violations": [], "alarms": [],
                "refused": [], "crash": f"{e}\n{traceback.format_exc()}"}


def main() -> int:
    if os.environ.get("PYTHONHASHSEED") != "0":              # the same seed must give exactly the same run
        os.execve(sys.executable, [sys.executable, "-m", "pasta_cell.sim.soak", *sys.argv[1:]], {**os.environ, "PYTHONHASHSEED": "0"})
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=10)
    p.add_argument("--dishes", type=int, default=30)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--seed", type=int, default=100)
    p.add_argument("--quiet-bus", action="store_true", help="no noise on the buses")
    p.add_argument("--only", help="only this dish")
    p.add_argument("--recipes", default=str(config.DEFAULT_DIR / "recipes.demo12.yaml"), help="recipe file (default: recipes.demo12.yaml)")
    p.add_argument("--out", help="write all results to this JSON file")
    a = p.parse_args()
    try:                                                     # a mistake in the file: say it once, not in every run
        menu = config.load(recipes=a.recipes).recipes["dishes"]
    except config.ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    if a.only and a.only not in menu:
        print(f"There is no dish {a.only}. Dishes: {', '.join(menu)}", file=sys.stderr)
        return 2
    jobs = [(a.seed + i, a.dishes, not a.quiet_bus, a.only, a.recipes) for i in range(a.runs)]
    done = []
    with Pool(a.jobs) as pool:
        for r in pool.imap_unordered(_job, jobs):
            done.append(r)
            bad = r["violations"] or not r["finished"]
            print(f"seed {r['seed']}: {r['served']}/{r['dishes']} served, {len(r['violations'])} violations, "
                  f"stops {[c for _, c in r['alarms']]}, refused {[(x[1], x[3]) for x in r['refused']]}, "
                  f"{r.get('simulated_s')} s simulated in {r.get('seconds')} s{'   <-- LOOK' if bad else ''}", flush=True)
            if r.get("crash"):
                print(r["crash"])
            for v in r["violations"]:
                print("   ", v)
    if a.out:
        Path(a.out).write_text(json.dumps(done, indent=1))
    gaps = sorted(g for r in done for g in r.get("between_pours", []))
    n, served = sum(r["dishes"] for r in done), sum(r["served"] for r in done)
    print(f"total: {served} of {n} dishes served, {sum(len(r['violations']) for r in done)} violations, "
          f"{sum(len(r['refused']) for r in done)} dishes refused, {sum(len(r['alarms']) for r in done)} stops, "
          f"{sum(not r['finished'] for r in done)} runs not finished")
    if gaps:
        print(f"dishes per hour {3600 * len(gaps) / sum(gaps):.1f}, loadings {sum(r.get('loadings', 0) for r in done)}, clean jugs "
              f"{sum(r.get('clean_jugs', 0) for r in done)}, full cups thrown away {sum(len(r.get('thrown_cups', [])) for r in done)}, "
              f"warmest cup when used {max(r.get('warmest_core', 0) for r in done):.1f} C in the middle")
        print(f"seconds from pour to pour: middle {gaps[len(gaps) // 2]}, fastest {gaps[0]}, "
              f"90 % below {gaps[int(len(gaps) * 0.9)]}")
        print(f"true temperature when poured: {min(r['coldest'] for r in done if r.get('coldest')):.1f} to "
              f"{max(r['hottest'] for r in done if r.get('hottest')):.1f} C")
    return 0 if served == n and all(r["finished"] and not r["violations"] for r in done) else 1


if __name__ == "__main__":
    raise SystemExit(main())
