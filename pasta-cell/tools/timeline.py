"""Makes every demo dish on the simulated machine, writes out/timeline_<dish>.json and prints cycle time and dishes per hour.

    python tools/timeline.py [--orders 6]

Per dish: the first dish alone (order to bowl), then the same dish back to back."""

import argparse
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def one(job):
    from pasta_cell.sim.rig import Rig
    from pasta_cell.sim.operator import Person
    import random
    dish, n, seed = job
    with Rig(seed=seed) as rig:
        rig.person = Person(rig, random.Random(seed))
        rig.fill_everything(rig.default_cups(dish))
        rig.machine.content.set_clean()
        rig.run(1500, lambda: rig.machine.mode == "ready")
        t0 = rig.clock.now()
        orders = [int(rig.press("order", dish=dish)) for _ in range(n)]
        rig.run(n * 900 + 600, lambda: all(rig.machine.orders.get(o)["s"] in ("served", "failed") for o in orders)
                and rig.machine.line.dish is None)
        steps = [{**s, "start": round(s["start"] - t0, 1), "end": round(s.get("end", rig.clock.now()) - t0, 1)}
                 for s in rig.machine.timeline if s["start"] >= t0]
        rig.check_records()
        return {"dish": dish, "seed": seed, "orders": n, "served": len(rig.monitor.served), "rule_violations": rig.monitor.found,
                "steps": steps}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--orders", type=int, default=6)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    from pasta_cell import config
    dishes = list(config.load().recipes["dishes"])
    (ROOT / "out").mkdir(exist_ok=True)
    print(f"{'dish':18} {'order to bowl':>14} {'pour to pour':>14} {'dishes per hour':>16}  served  violations")
    with Pool(a.jobs) as pool:
        for r in pool.imap(one, [(d, a.orders, a.seed) for d in dishes]):
            pours = [s for s in r["steps"] if s["step"] == "pour"]
            gaps = sorted(b["start"] - x["start"] for x, b in zip(pours, pours[1:]))
            middle = gaps[len(gaps) // 2] if gaps else 0
            r.update(first_bowl_s=pours[0]["end"], pour_to_pour_s=[round(g) for g in gaps])
            (ROOT / "out" / f"timeline_{r['dish']}.json").write_text(json.dumps(r, indent=1))
            print(f"{r['dish']:18} {pours[0]['end']:12.0f} s {middle:12.0f} s {3600 / middle if middle else 0:16.1f}  "
                  f"{r['served']}/{r['orders']}  {len(r['rule_violations'])}", flush=True)


if __name__ == "__main__":
    if os.environ.get("PYTHONHASHSEED") != "0":              # the same seed must give exactly the same run
        os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "PYTHONHASHSEED": "0"})
    main()
