"""How exact are the doses? Fills the jug once on many simulated machines and compares what really arrived in it with what was wanted.

    python tools/doses.py [--machines 40] [--jobs 4]

Every machine has other pumps (10 % spread), pulsation, dripping nozzles and scale noise."""

import argparse
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def one(seed: int):
    from pasta_cell.dosing import Jug
    from pasta_cell.sim.operator import Person
    from pasta_cell.sim.rig import Rig
    out = []
    with Rig(seed=seed) as rig:
        w, m = rig.world, rig.machine
        rig.person = Person(rig, random.Random(seed))
        rig.fill_everything()
        m.content.set_clean()
        rig.run(1500, lambda: m.mode == "ready")
        real = Jug.fill

        async def fill(self, dish):
            before, t = dict(w.rack["J"].food.g), w.t
            await real(self, dish)
            now = w.rack["J"].food.g
            for k, aim in dish.r["jug"]["aimed_g"].items():
                out.append((k, now.get(k, 0.0) - before.get(k, 0.0) - aim))
            out.append(("seconds", w.t - t))
        Jug.fill = fill
        try:
            dishes = list(rig.cfg.recipes["dishes"])
            rig.press("order", dish=dishes[seed % len(dishes)])
            rig.run(1500, lambda: out)
        finally:
            Jug.fill = real
    return seed, out


def main() -> int:
    if os.environ.get("PYTHONHASHSEED") != "0":              # the same seed must give exactly the same run
        os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "PYTHONHASHSEED": "0"})
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--machines", type=int, default=40)
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    found, none = {}, []
    with Pool(a.jobs) as pool:
        for seed, out in pool.imap_unordered(one, range(a.machines)):
            if not out:
                none.append(seed)
            for k, v in out:
                found.setdefault(k, []).append(v)
    for k, v in found.items():
        print(f"{k:8} {len(v):3} doses, true error {min(v):+.2f} to {max(v):+.2f} g" if k != "seconds" else f"whole jug: {min(v):.0f} to {max(v):.0f} s")
    if none:
        print("no jug was filled on machines", none)
    return 1 if none else 0


if __name__ == "__main__":
    sys.exit(main())
