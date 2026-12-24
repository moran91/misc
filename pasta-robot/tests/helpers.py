import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))       # so the scripts here run from anywhere

from morano import config
from morano.controller import Controller
from morano.sim import Sim

DT = 0.05            # single dishes
SERVICE_DT = 0.1     # whole evenings


class Laggy:
    """The machine as seen over slow cables: every reading is the one from the start of the round."""

    def __init__(self, sim):
        self.sim, self.seen = sim, {}

    def get(self, tag):
        if tag not in self.seen:
            self.seen[tag] = self.sim.get(tag)
        return self.seen[tag]

    def set(self, tag, value):
        self.sim.set(tag, value)


def build(lanes=("A", "B"), seed=1, **kw):
    cfg = config.load()
    sim = Sim(cfg.machine, lanes, seed, **kw)
    ctl = Controller(sim, cfg, lanes, clock=lambda: sim.t)
    return cfg, sim, ctl


def run(sim, ctl, seconds, until=None, every=None, dt=DT):
    end = sim.t + seconds
    while sim.t < end:
        ctl.tick()
        sim.step(dt)
        if every:
            every()
        if until and until():
            return True
    return until is None


class Cook:
    """One person who does what the screen asks: tops up tanks, refills carousels, and fills the topping hoppers
    in a refill break, behind the door that stops the machine."""

    def __init__(self, sim, ctl, react_s=60, fill_s=40, door_s=60):
        self.sim, self.ctl, self.react, self.fill = sim, ctl, react_s, fill_s
        self.job, self.since, self.busy_s, self.trips = None, {}, 0.0, 0
        self.door_s, self.breaks, self.filled = door_s, 0, False

    def __call__(self):
        sim, ctl = self.sim, self.ctl
        if self.job:
            until, lane = self.job
            self.busy_s += SERVICE_DT
            if sim.t < until:
                return
            if lane == "door":
                for k, a in ctl.m["augers"].items():
                    sim.hopper[k], sim.bridged[k] = float(a["hopper_g"]), 0
                sim.refill_door, self.filled = False, True
            elif lane:
                plan = ctl.fill_plan(lane)
                for i, kind in plan.items():
                    sim.lanes[lane].cells[i] = kind
                ctl.loaded(lane, plan)
                sim.lanes[lane].lid_closed = True
            self.job = None
        if self.filled and ("start" in ctl.alerts or "refill" in ctl.alerts) and not ctl.stopped and ctl.io.get("safety.ok"):
            self.filled = False
            ctl.start(filled=True)
        if "toppings" in ctl.alerts and self.waited("toppings"):
            ctl.plan_break()
        if "refill" in ctl.alerts and not self.filled and sim.safe and self.waited("refill", 10):
            sim.refill_door = True
            self.job, self.trips, self.breaks = (sim.t + self.door_s, "door"), self.trips + 1, self.breaks + 1
            return
        for k, t in ctl.m["pumps"].items():
            full = float(t["tank_g"])
            if ctl.stock[k] < 0.2 * full or k in ctl.alerts:
                if self.waited(k):
                    sim.tank[k] = full
                    ctl.refilled(k)
                    self.job, self.trips = (sim.t + 20, None), self.trips + 1
                    return
        for n in ctl.lanes:
            s = sim.lanes[n]
            if f"{n}.carousel" in ctl.alerts and self.waited(n) and s.carousel.pos == s.carousel.target:
                s.lid_closed = False
                self.job, self.trips = (sim.t + self.fill, n), self.trips + 1
                return

    def waited(self, key, react=None):
        """People do not react at once."""
        t0 = self.since.setdefault(key, self.sim.t)
        if self.sim.t - t0 < (self.react if react is None else react):
            return False
        del self.since[key]
        return True


def service(hours=3, per_hour=30, lanes=("A", "B"), seed=1, tweak=None, react_s=60, **kw):
    cfg, sim, ctl = build(lanes, seed, **kw)
    if tweak:
        tweak(sim, ctl)
    rng = random.Random(seed + 1000)
    keys = list(cfg.recipes)
    next_order = [rng.expovariate(per_hour / 3600)]
    stop, cook = hours * 3600, Cook(sim, ctl, react_s)

    def every():
        if sim.t >= next_order[0] and sim.t < stop:
            ctl.place(rng.choice(keys))
            next_order[0] += rng.expovariate(per_hour / 3600)
        cook()

    run(sim, ctl, stop, every=every, dt=SERVICE_DT)
    run(sim, ctl, 3600, until=lambda: all(o.state == "ready" for o in ctl.orders), every=every, dt=SERVICE_DT)
    sim.cook = cook
    return cfg, sim, ctl
