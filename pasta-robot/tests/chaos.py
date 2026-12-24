"""Bad nights: random faults at random moments, on top of each other, with slow cables.

python3 tests/chaos.py [nights]    One person repairs what breaks, about a minute after the screen says so.
"""
import random
import sys
from collections import Counter
from multiprocessing import Pool

from helpers import Cook, Laggy
from morano import config
from morano.controller import Controller
from morano.sim import Sim

LAG, DT = 0.3, 0.1
SENSORS = ["drum.food_c", "drum.wall_c", "basket.pos", "drum.tilt", "drawer.pos", "bowl.empty", "bowl.present",
           "portion.seen", "boiler.temp_c", "lid.closed", "bowl.presses", "boiler.full", "boiler.level_ok"]


def hal_ok(ctl):
    return ctl.io.get("safety.ok")


class Trouble:
    def __init__(self, sim, ctl, rng, every_s):
        self.sim, self.ctl, self.rng, self.every = sim, ctl, rng, every_s
        self.log = []
        self.next, self.undo, self.seen, self.did = rng.expovariate(1 / every_s), [], {}, Counter()

    def fault(self):
        sim, rng = self.sim, self.rng
        L = rng.choice(list(sim.lanes))
        ln, kind = sim.lanes[L], rng.choice(["motor", "motor", "sensor", "sensor", "stop", "shuttle", "scale", "lid",
                                             "bowl", "water", "tank", "topping"])
        later = lambda s, f: self.undo.append((sim.t + s, f))
        if kind == "motor":
            a = getattr(ln, rng.choice(["basket", "tilt", "drawer", "carousel"]))
            a.stalled = True
            if rng.random() < 0.5:                          # half of them free themselves after a moment
                later(rng.uniform(1, 20), lambda: setattr(a, "stalled", False))
        elif kind == "sensor":
            tag = f"{L}.{rng.choice(SENSORS)}"
            sim.frozen[tag] = sim.get(tag)
            kind += " " + tag[2:]
            if tag.endswith(("wall_c", "boiler.temp_c", "portion.seen", "lid.closed", "present", "presses", "full", "level_ok")):
                later(400, lambda: sim.frozen.pop(tag, None))        # these need not stop a lane; found on a round
        elif kind == "stop":
            sim.safety_ok = False
            later(rng.uniform(1, 60), lambda: setattr(sim, "safety_ok", True))
        elif kind == "shuttle":
            sim.shuttle.stalled = True
            if rng.random() < 0.5:
                later(rng.uniform(1, 20), lambda: setattr(sim.shuttle, "stalled", False))
        elif kind == "scale":
            sim.frozen["cup.mass_g"] = sim.get("cup.mass_g")
        elif kind == "lid":
            ln.lid_closed = False
            later(rng.uniform(5, 90), lambda: setattr(ln, "lid_closed", True))
        elif kind == "bowl":
            if ln.drawer.pos < 5 and ln.drawer.target < 5 and ln.bowl and not ln.bowl.parts:
                bowl, ln.bowl = ln.bowl, None               # someone borrows the empty bowl
                later(rng.uniform(10, 120), lambda: setattr(ln, "bowl", ln.bowl or bowl))
        elif kind == "water":
            ln.level_ok = False
            later(rng.uniform(20, 200), lambda: setattr(ln, "level_ok", True))
        elif kind == "tank":
            sim.tank[rng.choice(list(sim.tank))] = 0.0
        else:
            sim.bridged[rng.choice(list(sim.bridged))] = 9
        self.did[kind] += 1
        self.log.append((round(sim.t), L, kind))

    def __call__(self):
        sim, ctl = self.sim, self.ctl
        if sim.t > self.next:
            self.fault()
            self.next = sim.t + self.rng.expovariate(1 / self.every)
        for job in [j for j in self.undo if j[0] <= sim.t]:
            self.undo.remove(job)
            job[1]()
        broken = [n for n in ("shuttle", *ctl.lanes, "start", "A.fill", "B.fill") if n in ctl.alerts]
        for n in list(self.seen):
            if n not in broken:
                del self.seen[n]
        for n in broken:
            if sim.t - self.seen.setdefault(n, sim.t) < 60 or not sim.safe:
                continue
            if ctl.stopped or not hal_ok(ctl):
                continue
            if n == "shuttle":
                sim.shuttle.stalled = False
                sim.frozen.pop("cup.mass_g", None)
                ctl.reset_shuttle()
            elif n == "start":
                ctl.start()
            elif n.endswith(".fill"):                       # they look at the water and free the float
                sim.frozen.pop(f"{n[0]}.boiler.full", None)
                ctl.boiler_checked(n[0])
            elif "shuttle" not in broken:
                ln = sim.lanes[n]
                for a in (ln.basket, ln.tilt, ln.drawer, ln.carousel):
                    a.stalled = False
                for tag in [t for t in sim.frozen if t.startswith(n + ".") or t.startswith("cup")]:
                    del sim.frozen[tag]
                ln.lid_closed = ln.level_ok = True
                sim.staff_clean(n)
                ctl.reset_lane(n)
            del self.seen[n]


def night(seed, hours=1.5, per_hour=20, every_s=240):
    cfg, rng = config.load(), random.Random(seed)
    sim = Sim(cfg.machine, ("A", "B"), seed)
    hal = Laggy(sim)
    ctl = Controller(hal, cfg, ("A", "B"), clock=lambda: sim.t)
    cook, trouble, order_at, n = Cook(sim, ctl), Trouble(sim, ctl, rng, every_s), 30.0, 0
    end = hours * 3600
    while sim.t < end or (sim.t < end + 4500 and any(o.state != "ready" for o in ctl.orders)):
        if sim.t > end:
            trouble.next = 1e9
            if sim.t < end + 1:                             # closing time: everything gets a check
                sim.frozen.clear()
        elif sim.t > order_at:
            ctl.place(rng.choice(list(cfg.recipes)))
            order_at += rng.expovariate(per_hour / 3600)
        if n % round(LAG / DT) == 0:
            hal.seen.clear()
            ctl.tick()
        cook()
        trouble()
        sim.step(DT)
        n += 1
    bad = []
    for L in ctl.lanes:
        for o, fit in ctl.poured[L]:                        # the first bowl taken after "ready" is this dish
            t, f = next(((t, f) for t, lane, f in sim.served if lane == L and -LAG <= t - (o.ready_at or 1e9) < 60), (0, None))
            if fit and f and not o.warn and not (not f.double and not f.short and f.temp >= 75 and f.peak_c >= 75 and 0.9 <= f.doneness <= 1.2 and f.scorch < 1
                                           and f.pasta == o.recipe.pasta):
                bad.append((round(t), L, o.recipe.key, f.pasta, round(f.temp), round(f.doneness, 2), round(f.scorch, 1)))
    return dict(seed=seed, orders=len(ctl.orders), ready=sum(o.state == "ready" for o in ctl.orders), faults=trouble.did,
                trouble=trouble.log, violations=[(round(t), v) for t, v in sim.violations], bad=bad,
                lanes=[(n, ln.fault) for n, ln in ctl.lanes.items() if ln.fault], alerts=dict(ctl.alerts))


def safe_night(seed):
    try:
        return night(seed)
    except Exception as e:                                   # a crash of the program is a finding too
        import traceback
        return dict(seed=seed, crash=traceback.format_exc().splitlines()[-4:], error=repr(e))


if __name__ == "__main__":
    total, seen = Counter(), Counter()
    with Pool() as pool:
        for r in pool.imap_unordered(safe_night, range(int(sys.argv[1]) if len(sys.argv) > 1 else 40)):
            if "error" in r:
                total["program crashed"] += 1
                print(r)
                continue
            seen.update(r["faults"])
            total.update(nights=1, orders=r["orders"], ready=r["ready"], wasted_pasta=sum("two portions" in v for _, v in r["violations"]),
                         spills_crashes_overheating=sum("two portions" not in v for _, v in r["violations"]), bad=len(r["bad"]))
            if any("two portions" not in v for _, v in r["violations"]) or r["bad"] or r["ready"] < r["orders"]:
                print({k: v for k, v in r.items() if k not in ("faults", "trouble") and v})
    print(dict(total), "faults:", sum(seen.values()), dict(seen))
