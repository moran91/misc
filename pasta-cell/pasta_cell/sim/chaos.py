"""Random faults at random moments over many dishes.

    python -m pasta_cell.sim.chaos --runs 8 --dishes 25 --jobs 4

Any fault of the list may strike at any moment, whatever the machine is doing, also while it recovers from the one before.
After a while a technician repairs everything that is broken, and the next fault comes. Wanted: no broken rule, and the machine
always ends up working or stopped with a message for which somebody can do something, never standing there silently."""

import argparse
import json
import os
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

from ..errors import CommandError
from .faults import FAULTS
from .operator import Person
from .ptybus import Noise
from .rig import Rig
from .soak import NOISE

SILENT_S = 3600.0                      # nothing finished, no message and nobody asked for so long = hung
UNTIDY = tuple({x for f in FAULTS.values() for x in f.extra})


def run(seed: int, dishes: int) -> dict:
    t0 = time.perf_counter()
    rng = random.Random(f"chaos {seed}")
    with Rig(seed=seed, allow=UNTIDY) as rig:
        person = rig.person = Person(rig, random.Random(f"person {seed}"))
        rig.fill_everything()
        rig.machine.content.set_clean()
        for b in rig.buses.values():
            b.noise = Noise(**NOISE)
        menu = list(rig.cfg.recipes["dishes"])
        rig.dish_a = "rose" if "rose" in menu else menu[0]
        placed, struck, hung = 0, [], False
        next_fault, repair_at = rng.uniform(100, 700), None
        served, life, visits = 0, 0.0, 0
        limit = dishes * 3600.0
        while rig.clock.now() < limit:
            now, m = rig.clock.now(), rig.machine
            if m is not None and now >= next_fault and repair_at is None and m.mode != "stopped":
                name = rng.choice(sorted(FAULTS))
                f = FAULTS[name]
                try:
                    f.act(rig, rng)
                    struck.append((round(now), name))
                    repair_at = now + rng.uniform(200, 1500)
                except (IndexError, AttributeError, KeyError, TypeError):   # makes no sense now, for example no such cup left
                    next_fault = now + 20
            if repair_at is not None and (now >= repair_at or person.technician > visits + 2):
                rig.repair()
                for b in rig.buses.values():
                    b.noise = Noise(**NOISE)
                repair_at, visits = None, person.technician
                next_fault = now + rng.expovariate(1 / 400.0) + 30
            m = rig.machine
            if m is not None:
                open_ = [o for o in m.orders.all() if o["s"] in ("waiting", "making", "ready")]
                if placed < dishes and sum(o["s"] == "waiting" for o in open_) < 2:
                    try:
                        rig.press("order", dish=rng.choice(menu))
                        placed += 1
                    except CommandError:                      # for example a full disk
                        pass
                if placed >= dishes and not open_ and repair_at is None and m.mode == "ready" and m.line.dish is None:
                    break
                if len(rig.monitor.served) != served or m.mode in ("stopped", "loading") or person.job or person.away_until > now:
                    served, life = len(rig.monitor.served), now
                if now - life > SILENT_S:
                    hung = True
                    break
            rig.scan()
        rig.check_records()
        m = rig.machine
        return {"seed": seed, "placed": placed, "served": len(rig.monitor.served), "faults": struck, "hung": hung,
                "ended": m.mode if m else "off", "alarm": m.alarm.code if m and m.alarm else None, "violations": rig.monitor.found,
                "alarms": person.alarms, "technician": person.technician, "simulated_s": round(rig.clock.now()),
                "finished": rig.clock.now() < limit and not hung, "seconds": round(time.perf_counter() - t0),
                "log": rig.whole_log()}


def _job(args):
    try:
        return run(*args)
    except Exception as e:
        import traceback
        return {"seed": args[0], "placed": 0, "served": 0, "faults": [], "hung": False, "ended": "test crashed", "violations": [],
                "alarms": [], "finished": False, "log": [], "crash": f"{e}\n{traceback.format_exc()}"}


def main() -> int:
    if os.environ.get("PYTHONHASHSEED") != "0":              # the same seed must give exactly the same run
        os.execve(sys.executable, [sys.executable, "-m", "pasta_cell.sim.chaos", *sys.argv[1:]], {**os.environ, "PYTHONHASHSEED": "0"})
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=8)
    p.add_argument("--dishes", type=int, default=25)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--seed", type=int, default=500)
    p.add_argument("--out", help="write all results to this JSON file")
    a = p.parse_args()
    done = []
    with Pool(a.jobs) as pool:
        for r in pool.imap_unordered(_job, [(a.seed + i, a.dishes) for i in range(a.runs)]):
            done.append(r)
            print(f"seed {r['seed']}: {len(r['faults'])} faults, {r['served']} of {r['placed']} served, {len(r['violations'])} violations, "
                  f"{len(r['alarms'])} messages, ended {r['ended']}{', HUNG' if r['hung'] else ''}, {r.get('simulated_s')} s in {r.get('seconds')} s"
                  f"{'' if r['finished'] and not r['violations'] else '   <-- LOOK'}", flush=True)
            for v in r["violations"]:
                print("   ", v)
            if r.get("crash"):
                print(r["crash"])
            if a.out:
                Path(a.out).write_text(json.dumps(done, indent=1))
    print(f"total: {sum(len(r['faults']) for r in done)} faults in {sum(r['placed'] for r in done)} orders, "
          f"{sum(r['served'] for r in done)} bowls served, {sum(len(r['violations']) for r in done)} violations, "
          f"{sum(r['hung'] for r in done)} hung, {sum(not r['finished'] for r in done)} not finished")
    return 0 if all(r["finished"] and not r["violations"] for r in done) else 1


if __name__ == "__main__":
    raise SystemExit(main())
