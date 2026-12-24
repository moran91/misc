"""The brain: takes orders, runs both lanes and the shared shuttle, and asks people for help.

Each activity is a generator that yields once per tick, so everything runs in one thread and the
same code drives the simulator (virtual clock) and the real machine (wall clock).
"""
from __future__ import annotations

import itertools
import math
from collections import Counter, deque
from dataclasses import dataclass, field, replace

from .config import Config, Recipe
from .guard import Guard, Interlock


class Fault(Exception):
    """Something physical did not happen in time. The lane stops and staff are told."""


@dataclass
class Order:
    id: int
    recipe: Recipe
    placed: float
    state: str = "queued"
    lane: str | None = None
    ready_at: float | None = None
    by_hand: list[str] = field(default_factory=list)
    dosed: dict = field(default_factory=dict)      # ingredient -> grams measured or metered
    peak_c: float = 0.0
    boil_done: float = 0.0          # how cooked the pasta is, 1.0 = perfect (an estimate from temperatures)
    pasta_due: float = 0.0
    sauce_in: bool = False
    sauce_ready: bool = False
    pasta_in: bool = False
    warn: list = field(default_factory=list)      # what staff must check before serving it
    note: str = ""


@dataclass
class Kit:
    """One delivery to a drum: weigh the solids, then add them and the liquids. Usually one trip."""
    lane: "Lane"
    order: Order
    doses: tuple
    urgent: bool
    posted: float
    open: bool = False      # the drum is ready to receive
    done: bool = False


class Lane:
    def __init__(self, name, cells):
        self.name, self.cells = name, list(cells)
        self.basket_order: Order | None = None
        self.drum_order: Order | None = None
        self.drum_q: deque[Order] = deque()
        self.zone: str | None = None       # who may use the space above the drum
        self.fault = ""
        self.drum_free_at = 0.0
        self.sauce_mean, self.sauce_dev = 65.0, 10.0      # learned: how long a sauce takes to be hot
        self.last_ready = 0.0
        self.tail_s = 110.0                # learned: from pasta done to a clean, empty drum
        self.enabled = True
        self.drum_busy = False
        self.still, self.heated_at = {}, 0.0      # last different thermometer readings, and when
        self.soft_t: float | None = None   # last time the pasta in the drum was counted as cooking
        self.bowl_ready, self.presses = False, None      # someone put an empty bowl in and pressed the green button
        self.fill_t, self.filled_t, self.fill_off = None, -1e9, False      # boiler top-up: open since, last closed, blocked

    @property
    def sauce_s(self):
        """Allow for a slow delivery: hot sauce can wait a minute, boiled pasta cannot."""
        return self.sauce_mean + 3 * self.sauce_dev

    def learn_sauce(self, took):
        self.sauce_dev += 0.25 * (abs(took - self.sauce_mean) - self.sauce_dev)
        self.sauce_mean += 0.25 * (took - self.sauce_mean)


EMPTY = "stopped"         # the fault of a lane that had no food in it when the machine stopped


class Controller:
    def __init__(self, hal, cfg: Config, lanes=("A", "B"), cells=None, clock=lambda: 0.0):
        self.cfg, self.m, self.clock = cfg, cfg.machine, clock
        self.io = Guard(hal, self.m, lanes)
        kinds = list(self.m["pasta"])
        default = ["pasta", kinds[1], "pasta", kinds[2], "pasta", kinds[3]] * 2
        self.lanes = {n: Lane(n, (cells or {}).get(n, default)) for n in lanes}
        self.ids = itertools.count(1)
        self.queue: deque[Order] = deque()
        self.orders: list[Order] = []
        self.kits: list[Kit] = []
        self.stock = {k: float(p["tank_g"]) for k, p in self.m["pumps"].items()}
        self.stock |= {k: float(a["hopper_g"]) for k, a in self.m["augers"].items()}
        self.jammed: set[str] = set()
        self.lag, self.last_tick = 0.1, clock()
        self.poured = {n: [] for n in lanes}         # (order, fit to serve), in the order they came out
        self.log: list[tuple[float, str]] = []
        self.alerts: dict[str, str] = {}
        self.warm_since: dict[str, float] = {}
        self.accepting, self.stopped, self.on_break, self.next_slow = True, False, False, 0.0
        self.tasks = {}
        self.start_tasks()

    # -- what staff can do ----------------------------------------------------------------------
    def place(self, key, extras=(), without=()):
        if not self.accepting:
            raise ValueError("the machine is not taking orders: " + "; ".join(self.alerts.values()))
        r = self.cfg.with_changes(self.cfg.recipes[key], extras, without)
        o = Order(next(self.ids), r, self.clock())
        self.orders.append(o)
        self.queue.append(o)
        return o

    def refilled(self, channel):
        t = self.m["pumps"].get(channel) or self.m["augers"][channel]
        self.stock[channel] = float(t.get("tank_g") or t["hopper_g"])
        self.jammed.discard(channel)
        self.clear(channel)

    def fill_plan(self, lane):
        """Which pasta to put in each empty cell: what is waiting now, then what sells most."""
        ln, plan = self.lanes[lane], {}
        have = Counter(c for x in self.lanes.values() for c in x.cells if c)
        waiting = Counter(o.recipe.pasta for o in self.queue)
        sold = Counter(o.recipe.pasta for o in self.orders[-40:])
        for i, c in enumerate(ln.cells):
            if c is None:
                kind = max(self.m["pasta"], key=lambda k: (
                    waiting[k] - have[k] > 0, (sold[k] + 2) / (have[k] + 1)))
                plan[i] = kind
                have[kind] += 1
        return plan

    def loaded(self, lane, plan):
        """Staff have put these portions in: {cell number from 0: pasta}."""
        for i, kind in plan.items():
            self.lanes[lane].cells[i] = kind
        self.clear(f"{lane}.carousel")

    def reset_lane(self, lane):
        """Staff have emptied and checked the lane."""
        ln = self.lanes[lane]
        if self.stopped:
            raise ValueError("release the emergency stop and close the doors first")
        if not ln.fault:
            raise ValueError(f"lane {lane} is working; there is nothing to reset")
        ln.fault, ln.zone, ln.drum_free_at = "", None, self.clock()
        self.io.food_in[lane] = False
        self.clear(lane)
        self.start_lane(ln)
        # The shuttle was off too. If it is broken it waits for its own reset.
        if "shuttle" not in self.tasks and "shuttle" not in self.alerts:
            self.tasks["shuttle"] = self.shuttle_task()
        if not any(x.fault == EMPTY for x in self.lanes.values()):
            self.clear("start")

    def plan_break(self):
        """The topping hoppers are behind a door that stops the whole machine. So finish what is cooking, start
        nothing new, and only then ask someone to open it: no food is thrown away."""
        self.on_break = True
        self.clear("toppings")

    def start(self, filled=False):
        """One press after a stop, for every lane that had no food in it. `filled`: all topping hoppers are full."""
        if self.stopped or not self.io.get("safety.ok"):
            raise ValueError("release the emergency stop and close the doors first")
        if filled:
            for k in self.m["augers"]:
                self.refilled(k)
        self.on_break = False
        self.clear("refill")
        for n, ln in self.lanes.items():
            if ln.fault == EMPTY:
                self.reset_lane(n)

    def boiler_checked(self, lane):
        self.lanes[lane].fill_off = False
        self.clear(f"{lane}.fill")

    def reset_shuttle(self):
        if self.stopped:
            raise ValueError("release the emergency stop and close the doors first")
        if "shuttle" in self.tasks:
            raise ValueError("the shuttle is working; there is nothing to reset")
        self.clear("shuttle")
        self.tasks["shuttle"] = self.shuttle_task()

    def alert(self, key, text):
        if self.alerts.get(key) != text:
            self.alerts[key] = text
            self.say(f"ALERT {text}")

    def clear(self, key):
        self.alerts.pop(key, None)

    def say(self, text):
        self.log.append((round(self.clock(), 1), text))

    # -- running --------------------------------------------------------------------------------
    def start_lane(self, ln):
        self.tasks[f"{ln.name}.home"] = self.home_lane(ln)

    def home(self, axis, timeout):
        """A motor whose power was cut does not know where it is: send it slowly to its home switch."""
        if not self.io.get(f"{axis}.homed"):
            self.io.set(f"{axis}.home", True)
            yield from self.wait(lambda: self.io.get(f"{axis}.homed"), timeout,
                                 f"the {axis.split('.')[-1]} did not find its start position")
            self.io.set(f"{axis}.home", False)

    def home_lane(self, ln):
        self.io.set(f"{ln.name}.basket.speed", self.m["basket"]["slow"])
        yield from self.home(f"{ln.name}.basket", 20)        # first, down into the water: away from drum and shuttle
        yield from self.wait(lambda: self.io.get(f"{ln.name}.lid.closed"), 300, "the carousel lid was left open")
        yield from self.home(f"{ln.name}.drawer", 10)
        self.tasks[f"{ln.name}.basket"] = self.basket_task(ln)
        self.tasks[f"{ln.name}.drum"] = self.drum_task(ln)

    def start_tasks(self):
        self.tasks = {"shuttle": self.shuttle_task()}
        for ln in self.lanes.values():
            self.start_lane(ln)

    def tick(self):
        now = self.clock()
        self.lag += 0.1 * (min(2.0, now - self.last_tick) - self.lag)     # how old a reading can be
        self.last_tick = now
        for ln in self.lanes.values():
            self.button(ln)
        if self.watch():
            return
        for ln in self.lanes.values():
            self.soften(ln)
        for key in list(self.tasks):
            if key not in self.tasks:            # its lane was stopped earlier in this same tick
                continue
            try:
                next(self.tasks[key])
            except StopIteration:
                del self.tasks[key]
            except (Fault, Interlock) as e:
                self.on_fault(key, e)

    def soften(self, ln):
        """Pasta goes on cooking in the hot sauce. Keep count, so soft pasta is never served as good."""
        o, now = ln.drum_order, self.clock()
        if o and o.pasta_in and ln.soft_t is not None:
            warm = max(0.0, (self.io.get(f"{ln.name}.drum.food_c") - 75) / 23)
            o.boil_done += (now - ln.soft_t) * self.m["cook"]["softening"] * warm / self.m["pasta"][o.recipe.pasta]["boil_s"]
        ln.soft_t = now if o and o.pasta_in else None

    def button(self, ln):
        """The green button beside the drawer means: an empty bowl is in it and my hands are out."""
        n = self.io.get(f"{ln.name}.bowl.presses")
        if ln.presses is not None and n > ln.presses and not ln.fault and self.io.get(f"{ln.name}.drawer.pos") < 5:
            ln.bowl_ready = True
        ln.presses = n

    def top_up(self, ln, now):
        """Steam and pasta take about 5 litres an hour out of a 7 litre boiler. Little and often, so it stays hot."""
        L, b, full = ln.name, self.m["boiler"], self.io.get(f"{ln.name}.boiler.full")
        if full or ln.fault or ln.fill_off:                  # never with someone's hands in the lane
            if ln.fill_t is not None:
                ln.fill_t, ln.filled_t = None, now
            if full and ln.fill_off:
                self.boiler_checked(L)
        elif ln.fill_t is None:
            if now - ln.filled_t > b["fill_every_s"]:
                ln.fill_t = now
        elif now - ln.fill_t > b["fill_max_s"]:
            ln.fill_t, ln.fill_off = None, True
            self.alert(f"{L}.fill", f"Lane {L}: the boiler is not filling up. Look at its water, the tap and the float")
        self.io.set(f"{L}.boiler.fill", ln.fill_t is not None)

    def stop_all(self, know_food=True):
        self.stopped = True
        for ln in self.lanes.values():
            food = ln.drum_busy or ln.basket_order
            self.fail_lane(ln, "switched on, and there may be food inside" if not know_food else
                           "stopped with food inside" if food else EMPTY)
        self.tasks = {}
        self.clear("start")

    def watch(self):
        """Safety chain, water and food temperatures. Returns True while the machine is stopped."""
        g, now = self.io.get, self.clock()
        if not g("safety.ok"):
            if not self.stopped:
                self.alert("safety", "Stopped: emergency stop or a guard door is open")
                self.stop_all()
            return True
        if self.stopped:
            self.stopped = False
            self.clear("safety")
            self.kits.clear()                                # nothing moves yet: that takes a press on the screen
            if any(ln.fault == EMPTY for ln in self.lanes.values()):
                self.alert("start", "Stopped. Look that nobody is near the machine, then press start")
        if now < self.next_slow:
            return False
        self.next_slow = now + 1.0
        for ln in self.lanes.values():
            if not ln.fault and not any(k.startswith(ln.name + ".") for k in self.tasks):
                self.fail_lane(ln, "its program stopped")        # never go quiet without saying so
            low = not g(f"{ln.name}.boiler.level_ok")
            self.io.set(f"{ln.name}.boiler.setpoint", 99.5 if ln.enabled and not low else 0.0)
            self.top_up(ln, now)
            self.io.set(f"{ln.name}.bowl.lamp", not ln.fault and not ln.bowl_ready and g(f"{ln.name}.drawer.pos") < 5)
            if low:
                self.alert(f"{ln.name}.boiler", f"Lane {ln.name}: boiler water is low, its heating is off")
            else:
                self.clear(f"{ln.name}.boiler")
        for tag, what in (("fridge.temp_c", "fridge"), ("chill.temp_c", "topping box")):
            if g(tag) <= self.m["limits"]["fridge_max_c"]:
                self.warm_since.pop(tag, None)
                self.clear(tag)
            elif now - self.warm_since.setdefault(tag, now) > self.m["limits"]["fridge_alarm_s"]:
                self.alert(tag, f"The {what} is too warm: check the food before using it")
        self.watch_carousels()
        self.watch_hoppers()
        self.accepting = not any(t in self.alerts for t in ("fridge.temp_c", "chill.temp_c"))
        return False

    def on_fault(self, key, e):
        if key == "shuttle":
            self.tasks.pop("shuttle", None)
            self.alert("shuttle", f"Shuttle: {e}")
            self.kits.clear()
            for ln in self.lanes.values():
                self.fail_lane(ln, str(e))
            return
        self.fail_lane(self.lanes[key.split(".")[0]], str(e))

    def fail_lane(self, ln, text):
        if ln.fault:
            return
        ln.fault, ln.bowl_ready = text, False
        if text != EMPTY:
            self.alert(ln.name, f"Lane {ln.name}: {text}. Empty it, check it, press reset.")
        self.io.set(f"{ln.name}.drum.power", 0.0)
        self.io.set(f"{ln.name}.boiler.fill", False)
        self.io.set(f"{ln.name}.bowl.lamp", False)
        self.io.halt(f"{ln.name}.drawer")                 # the only moving part that people can reach
        for o in {id(o): o for o in (ln.basket_order, ln.drum_order, *ln.drum_q) if o}.values():
            if o.state != "ready":
                self.recook(o, text)
        ln.basket_order = ln.drum_order = None
        ln.drum_q.clear()
        ln.drum_busy = False
        self.kits = [k for k in self.kits if k.lane is not ln]
        self.tasks.pop(f"{ln.name}.home", None)
        self.tasks.pop(f"{ln.name}.basket", None)
        self.tasks.pop(f"{ln.name}.drum", None)

    def recook(self, o, why):
        """Start this order again from raw ingredients, ahead of everyone else."""
        for i, x in enumerate(self.orders):
            if x is o:
                self.orders[i] = Order(o.id, o.recipe, o.placed, note="restarted")
                self.queue.appendleft(self.orders[i])
                self.say(f"Order {o.id} {o.recipe.name} will be cooked again: {why}")

    def wait(self, cond, timeout, what):
        t0 = self.clock()
        while not cond():
            if self.clock() - t0 > timeout:
                raise Fault(what)
            yield

    def pause(self, seconds):
        t0 = self.clock()
        while self.clock() - t0 < seconds:
            yield

    def move(self, target_tag, pos_tag, value, tol, timeout, what):
        self.io.set(target_tag, value)
        yield from self.wait(lambda: abs(self.io.get(pos_tag) - value) <= tol, timeout, what)

    # -- choosing work ---------------------------------------------------------------------------
    def cookable(self, o, ln):
        if o.recipe.pasta not in ln.cells:
            return False
        for d in o.recipe.sauce + o.recipe.finish:
            if d.channel.startswith("P") and self.stock[d.channel] < d.grams * 1.1:
                self.alert(d.channel, f"Refill {self.m['pumps'][d.channel]['fluid']}")
                return False
        return True

    def next_order(self, ln):
        if self.on_break or not self.io.get(f"{ln.name}.boiler.level_ok"):
            return None
        for o in self.queue:
            if self.cookable(o, ln):
                self.queue.remove(o)
                return o
        return None

    def watch_carousels(self):
        need = {o.recipe.pasta for o in self.queue}
        for ln in self.lanes.values():
            missing = [k for k in need if k not in ln.cells]
            if ln.cells.count(None) >= 6 or missing:
                self.alert(f"{ln.name}.carousel", f"Lane {ln.name}: refill the pasta carousel")

    def watch_hoppers(self):
        low = [a["solid"] for k, a in self.m["augers"].items() if k in self.jammed or self.stock[k] < 0.25 * a["hopper_g"]]
        if self.on_break:
            if not any(ln.basket_order or ln.drum_q or ln.drum_busy for ln in self.lanes.values()) and not self.kits:
                self.alert("refill", "Ready: open the upper door, fill every hopper, close it, press start")
        elif low:
            self.alert("toppings", "Running low: " + ", ".join(low) + ". Keep the door shut and press refill break")
        else:
            self.clear("toppings")

    # -- lane: pasta -----------------------------------------------------------------------------
    def basket_task(self, ln):
        L, g, s = ln.name, self.io.get, self.io.set
        self.io.set(f"{L}.basket.speed", self.m["basket"]["slow"])     # no splashing in boiling water
        yield from self.move(f"{L}.basket.target", f"{L}.basket.pos", 0, 1, 10, "the basket did not return")
        while True:
            yield
            if not ln.enabled or g(f"{L}.boiler.temp_c") < self.m["cook"]["boil_c"] - 6:
                continue
            if self.clock() - ln.last_ready > 45 and not ln.bowl_ready and g(f"{L}.drawer.pos") < 5:
                self.ask_bowl(ln)
                continue                                     # nowhere to put another dish
            if f"{L}.bowl" in self.alerts and not ln.drum_busy:
                self.clear(f"{L}.bowl")
            o = self.next_order(ln)
            if o is None:
                continue
            ln.basket_order, o.lane = o, L
            p = self.m["pasta"][o.recipe.pasta]
            # start the pasta so that it finishes when the drum is clean and the new sauce is hot
            while self.clock() < ln.drum_free_at + ln.sauce_s - p["boil_s"] - 10:
                yield
            o.state = "pasta"
            yield from self.drop_portion(ln, o)
            o.pasta_due = self.clock() + p["boil_s"]
            ln.drum_q.append(o)
            t = self.clock()
            while o.boil_done < 1 - self.m["cook"]["finishes_s"] / p["boil_s"]:       # the rest happens in the sauce
                yield
                o.boil_done += (self.clock() - t) * max(0.0, (g(f"{L}.boiler.temp_c") - 75) / 23) / p["boil_s"]
                t = self.clock()
            # Lift out of the water to a resting angle that is clear of the shuttle, drain, and wait
            # there. Only then ask for the space over the drum: claiming it before the sauce is in
            # made the basket and the shuttle wait for each other for ever.
            lifted = self.clock()
            yield from self.move(f"{L}.basket.target", f"{L}.basket.pos", self.m["basket"]["hold"], 1, 5,
                                 "the basket is stuck")
            yield from self.pause(self.m["cook"]["drain_s"])
            yield from self.wait(lambda: o.sauce_in, 300, "the sauce never arrived")
            yield from self.take_zone(ln, "basket")
            yield from self.wait(lambda: o.sauce_ready, 240, "the sauce never got hot")
            yield from self.wait(lambda: g(f"{L}.drum.tilt") > self.m["angles"]["load"] - 3, 10, "the drum did not stand up")
            b, t = self.m["basket"], self.clock()
            self.io.set(f"{L}.basket.speed", b["flip"])
            yield from self.move(f"{L}.basket.target", f"{L}.basket.pos", b["dump"], 1, 8, "the basket is stuck")
            if self.clock() - t > b["flip_max_s"] + 2 * self.lag:
                raise Fault("the basket tipped too slowly, so pasta may lie beside the drum")
            for a in (b["dump"] - 15, b["dump"]) * 2:
                yield from self.move(f"{L}.basket.target", f"{L}.basket.pos", a, 1, 3, "the basket is stuck")
            self.io.set(f"{L}.basket.speed", b["slow"])
            self.io.set(f"{L}.basket.target", 0)
            yield from self.wait(lambda: g(f"{L}.basket.pos") < 55, 8, "the basket is stuck")
            o.pasta_in = True
            o.boil_done += (self.clock() - lifted) * self.m["cook"]["steaming"] / p["boil_s"]
            yield from self.wait(lambda: g(f"{L}.basket.pos") < 1, 8, "the basket did not return")
            ln.zone, ln.basket_order = None, None

    def drop_portion(self, ln, o):
        L, g, s, kind, missed = ln.name, self.io.get, self.io.set, o.recipe.pasta, 0
        while kind in ln.cells:
            cell = yield from self.turn_to(ln, kind)
            if cell is None:
                continue                                     # someone opened the lid: start over
            before = g(f"{L}.portion.seen")
            s(f"{L}.gate.open", True)
            t0 = self.clock()
            while g(f"{L}.portion.seen") == before and self.clock() - t0 < 2.5:
                yield
            yield from self.pause(0.5)
            s(f"{L}.gate.open", False)
            ln.cells[cell] = None
            if g(f"{L}.portion.seen") > before:
                if missed:
                    o.warn.append("CHECK IT: there may be two portions of pasta")
                return
            missed += 1
            self.say(f"Lane {L}: cell {cell + 1} did not drop")
            if missed == 2:                                  # do not go on filling the basket blindly
                raise Fault("two pasta portions did not drop, or their light sensor is dirty")
        raise Fault(f"no {kind} portion dropped")

    def turn_to(self, ln, kind):
        """Bring a cell with this pasta over the hole. The lid switch cuts the wheel's motor on its own."""
        L, g = ln.name, self.io.get
        yield from self.wait(lambda: g(f"{L}.lid.closed") and not g(f"{L}.gate.open"), 300, "the carousel lid was left open")
        if kind not in ln.cells:
            return None
        if not g(f"{L}.carousel.homed"):
            self.io.set(f"{L}.carousel.home", True)
        else:
            here = round(g(f"{L}.carousel.pos"))
            goal = here + next(i for i in range(12) if ln.cells[(here + i) % 12] == kind)
            self.io.set(f"{L}.carousel.target", goal)
        t0, homing = self.clock(), not g(f"{L}.carousel.homed")
        yield
        while g(f"{L}.lid.closed") and self.clock() - t0 < 25:
            if homing and g(f"{L}.carousel.homed"):
                self.io.set(f"{L}.carousel.home", False)
                return None                                  # now it knows where it is: choose again
            if not homing and not g(f"{L}.carousel.homed"):
                return None
            if not homing and abs(g(f"{L}.carousel.pos") - goal) <= 0.02:
                return goal % 12
            yield
        if g(f"{L}.lid.closed"):
            raise Fault("the carousel is stuck")
        return None

    def take_zone(self, ln, who):
        yield from self.wait(lambda: ln.zone is None, 120, f"the {who} could not get over the drum")
        ln.zone = who

    # -- lane: sauce, toss, pour, rinse ------------------------------------------------------------
    def heat(self, ln, hold_c=None):
        """One control step: as much heat as the wall allows. The hot wall goes on heating the food after
        the power is off, so its limit comes down as the food gets close to the toss temperature."""
        L, g, now = ln.name, self.io.get, self.clock()
        # A living thermometer never shows exactly the same tenth of a degree for long while we heat.
        if now - ln.heated_at > 2:
            ln.still.clear()
        ln.heated_at = now
        for tag, name, limit in (("wall_c", "wall", 6), ("food_c", "food", 12)):
            v = g(f"{L}.drum.{tag}")
            if ln.still.setdefault(tag, (v, now))[0] != v:
                ln.still[tag] = (v, now)
            elif now - ln.still[tag][1] > limit:
                raise Fault(f"the drum's {name} thermometer is stuck")
        c = self.m["cook"]
        room = min(c["wall_max_c"], c["toss_c"] + c["wall_over_c"] + c["wall_slope"] * (c["toss_c"] - g(f"{L}.drum.food_c"))
                   ) - g(f"{L}.drum.wall_c")
        power = max(0.0, min(100.0, room * 5))
        if hold_c is not None:
            power = min(power, max(0.0, (hold_c - g(f"{L}.drum.food_c")) * 12))
        self.io.set(f"{L}.drum.power", power)

    def drum_task(self, ln):
        L, g, s, c = ln.name, self.io.get, self.io.set, self.m["cook"]
        ang = self.m["angles"]
        tilt = lambda a, t=8: self.move(f"{L}.drum.tilt_target", f"{L}.drum.tilt", a, 1.5, t, "the drum tilt is stuck")
        yield from self.slide(ln, 0)
        yield from tilt(ang["cook"])
        early = None
        while True:
            if not ln.drum_q:
                yield
                continue
            o = ln.drum_order = ln.drum_q.popleft()
            ln.drum_busy = True
            ln.drum_free_at = o.pasta_due + ln.tail_s
            while self.clock() < o.pasta_due - ln.sauce_s:
                yield
            t0 = self.clock()
            if early and early.order is o:
                kit = early
            else:
                kit = Kit(ln, o, o.recipe.sauce, False, t0)
                self.kits.append(kit)
            kit.open = True
            yield from self.wait(lambda: kit.done, 300, "the sauce ingredients never arrived")
            if g(f"{L}.drum.food_c") > 60:                   # fridge-cold sauce just went in
                raise Fault("the food thermometer reads hot with cold sauce in the drum")
            o.sauce_in = True
            o.state = "sauce"
            s(f"{L}.drum.rpm", 18)
            while g(f"{L}.drum.food_c") < c["sauce_ready_c"]:
                self.heat(ln)
                if self.clock() - t0 > 240:
                    raise Fault("the sauce never got hot")
                yield
            ln.learn_sauce(self.clock() - t0)
            yield from tilt(ang["load"])
            o.sauce_ready = True
            t1 = self.clock()
            while not o.pasta_in:
                self.heat(ln, hold_c=c["sauce_ready_c"])
                if self.clock() - t1 > 240:
                    raise Fault("the pasta never arrived")
                yield
            yield from tilt(ang["cook"])

            o.state = "toss"
            t2, finish = self.clock(), None
            while self.clock() - t2 < c["toss_s"] or g(f"{L}.drum.food_c") < c["serve_c"]:
                self.heat(ln, hold_c=c["toss_c"])
                o.peak_c = max(o.peak_c, g(f"{L}.drum.food_c"))
                if finish is None and self.clock() - t2 > c["toss_s"] - 20:
                    finish = Kit(ln, o, o.recipe.finish, True, self.clock())
                    self.kits.append(finish)
                if self.clock() - t2 > 180:
                    raise Fault("the dish never got hot")
                yield
            s(f"{L}.drum.power", 0.0)                        # "turn off the heat, then add the cheese"
            finish.open = True
            yield from self.wait(lambda: finish.done, 120, "the cheese never arrived")
            o.state = "finish"
            yield from self.pause(c["finish_s"])
            yield from self.pour(ln, o, tilt)
            early = None
            if ln.drum_q and ln.drum_q[0].pasta_due - self.clock() < ln.sauce_s + 30:
                early = Kit(ln, ln.drum_q[0], ln.drum_q[0].recipe.sauce, False, self.clock())
                self.kits.append(early)
            yield from self.rinse(ln, tilt)
            ln.tail_s += 0.25 * (self.clock() - o.pasta_due - ln.tail_s)
            ln.drum_order, ln.drum_busy = None, False

    def ask_bowl(self, ln):
        self.alert(f"{ln.name}.bowl", f"Lane {ln.name}: take the finished dish, put in an empty bowl, press the green button")

    def slide(self, ln, to):
        """The drawer is the one moving part that people can touch. It waits while the wheel's lid is open, because
        someone is standing there, and it lets go within seconds when it meets something."""
        L, g, d = ln.name, self.io.get, self.m["drawer"]
        there = lambda x: abs(g(f"{L}.drawer.pos") - x) <= 3
        while True:
            yield from self.wait(lambda: g(f"{L}.lid.closed"), 300, "the carousel lid was left open")
            t0 = self.clock()
            self.io.set(f"{L}.drawer.target", to)
            while not there(to) and g(f"{L}.lid.closed") and self.clock() - t0 < d["stuck_s"]:
                yield
            if there(to):
                return
            if g(f"{L}.lid.closed"):
                if to:                                       # caught something on the way in: open again
                    self.io.set(f"{L}.drawer.target", 0)
                    t0 = self.clock()
                    while not there(0) and self.clock() - t0 < d["stuck_s"]:
                        yield
                raise Fault("the drawer met something or is stuck")
            self.io.halt(f"{L}.drawer")

    def pour(self, ln, o, tilt):
        L, g, s = ln.name, self.io.get, self.io.set
        t0, stale, tries = self.clock(), False, 0
        seen = lambda: g(f"{L}.bowl.present") and g(f"{L}.bowl.empty")       # both look at the place under the drum
        while True:
            while not ln.bowl_ready:
                self.ask_bowl(ln)
                if not stale and self.clock() - t0 > 20 and (o.boil_done > self.m["cook"]["soft_at"]
                                                             or self.clock() - t0 > self.m["limits"]["wait_bowl_s"]):
                    stale = True                             # cook it again; this one will be thrown away
                    self.recook(o, "waited too long for a bowl")
                yield
            ln.bowl_ready = False
            self.clear(f"{L}.bowl")
            yield from self.slide(ln, self.m["drawer"]["pour"])
            yield from self.pause(0.3)
            if seen():
                break
            yield from self.slide(ln, 0)
            tries += 1
            if tries == 3:
                raise Fault("the sensors saw no empty bowl three times: look at the bowl and clean the sensors")
        s(f"{L}.drum.rpm", self.m["angles"]["pour_rpm"])
        yield from tilt(self.m["angles"]["pour"])
        yield from self.pause(6)
        yield from tilt(self.m["angles"]["cook"])
        self.io.food_in[L] = False
        dirty = seen()
        yield from self.slide(ln, 0)
        self.poured[L].append((o, not stale))
        ln.last_ready = self.clock()
        if stale:
            self.alert(f"{L}.waste", f"Lane {L}: throw this dish away, it waited too long. A new one is coming.")
            return
        self.clear(f"{L}.waste")
        o.state, o.ready_at = "ready", self.clock()
        extra = "; add by hand: " + ", ".join(o.by_hand) if o.by_hand else ""
        if o.boil_done > self.m["cook"]["soft_at"]:
            o.warn.append("TASTE IT: the pasta may be soft")
        extra += "".join("; " + w for w in o.warn)
        garnish = f"; garnish: {o.recipe.garnish}" if o.recipe.garnish else ""
        self.say(f"Order {o.id} {o.recipe.name} ready in lane {L}{garnish}{extra}")
        if dirty:
            raise Fault("the bowl sensor says empty, but a dish was just poured: serve it and clean the sensor")

    def rinse(self, ln, tilt):
        L, s, c = ln.name, self.io.set, self.m["cook"]
        for _ in range(c["rinses"]):
            s(f"{L}.drum.rpm", 35)
            s(f"{L}.rinse.on", True)
            yield from self.pause(c["rinse_s"])
            s(f"{L}.rinse.on", False)
            yield from tilt(self.m["angles"]["empty"])
            yield from self.pause(4)
            yield from tilt(self.m["angles"]["cook"])
        s(f"{L}.drum.rpm", 0)

    # -- the shuttle -------------------------------------------------------------------------------
    def shuttle_task(self):
        g, s = self.io.get, self.io.set
        go = lambda x: self.move("shuttle.target", "shuttle.pos", x, 1, 8, "the shuttle is stuck")
        def discard():
            yield from go(self.m["shuttle"]["waste_x"])
            s("cup.open", True)
            yield from self.wait(lambda: g("cup.mass_g") < 3, 5, "the topping cup did not empty")
            s("cup.open", False)
            yield from go(0)

        yield from self.home("shuttle", 15)         # its home switch is on the pantry, so this enters no lane
        s("cup.open", False)
        yield from discard()                        # after a stop, whatever is in the cup is thrown away
        while True:
            yield
            if not self.kits:
                continue
            kit = min(self.kits, key=lambda k: (not k.urgent, k.posted))
            self.kits.remove(kit)
            ln, L = kit.lane, kit.lane.name
            live = lambda: not ln.fault and (kit.order is ln.drum_order or kit.order in ln.drum_q)
            for trip, load in enumerate(self.loads(kit)):
                for d in load:
                    yield from go(self.m["augers"][d.channel]["x"])
                    yield from self.weigh(kit.order, d)
                yield from self.wait(lambda: not live() or (kit.open and ln.zone is None), 200,
                                     "the shuttle could not get over the drum")
                if not live():
                    yield from discard()
                    break
                ln.zone = "shuttle"
                yield from go(self.m["lanes"][L]["x"])
                self.io.food_in[L] = True
                s("cup.open", True)
                if trip == 0:
                    yield from self.pump(kit)
                yield from self.wait(lambda: g("cup.mass_g") < 3, 5, "the topping cup did not empty")
                s("cup.open", False)
                yield from go(0)
                ln.zone = None
            else:
                kit.done = True

    def loads(self, kit):
        """Splits the toppings into cups that do not heap over the rim: a list of lists of doses."""
        limit, cups = self.m["cup"]["fill_ml"], [[0.0, []]]
        for d in kit.doses:
            if d.channel.startswith("S"):
                ml = d.grams / self.m["augers"][d.channel]["g_ml"]
                n = math.ceil(ml / limit)
                for _ in range(n):
                    cup = next((c for c in cups if c[0] + ml / n <= limit), None)
                    if cup is None:
                        cups.append(cup := [0.0, []])
                    cup[0] += ml / n
                    cup[1].append(replace(d, grams=d.grams / n))
        return [c[1] for c in cups]

    def weigh(self, o, d):
        g, s, a = self.io.get, self.io.set, self.m["augers"][d.channel]
        if d.channel in self.jammed:
            o.by_hand.append(f"{d.grams:.0f} g {d.ingredient}")
            return
        yield from self.pause(0.3)
        tare = g("cup.mass_g")
        last, last_t, tries, seen = 0.0, self.clock(), 0, set()
        late = 0.25 * a["g_s"] * self.lag / 2             # what still falls before a late reading shows it
        while (got := g("cup.mass_g") - tare) < d.grams - late:
            left = d.grams - got
            seen.add(got)
            s(f"auger.{d.channel}", 100 if left > max(3.0, a["g_s"] * max(1.0, 2.5 * self.lag)) else 25)
            if got > last + 0.8:
                last, last_t = got, self.clock()
            elif self.clock() - last_t > 2.5:                # nothing falling: back it off and retry
                if len(seen) == 1:
                    s(f"auger.{d.channel}", 0)
                    raise Fault("the topping scale is not reading")
                tries += 1
                if tries > 3:
                    s(f"auger.{d.channel}", 0)
                    self.jammed.add(d.channel)
                    self.alert(d.channel, f"{a['solid']} hopper is empty or jammed: add it by hand until the next refill break")
                    o.by_hand.append(f"{left if got > 2 else d.grams:.0f} g {d.ingredient}")
                    break
                s(f"auger.{d.channel}", -100)
                yield from self.pause(0.6)
                last_t = self.clock()
            yield
        s(f"auger.{d.channel}", 0)
        yield from self.pause(0.3)
        got = g("cup.mass_g") - tare
        o.dosed[d.ingredient] = round(o.dosed.get(d.ingredient, 0) + got, 1)     # it may come in two cups
        self.stock[d.channel] = max(0.0, self.stock[d.channel] - got)

    def pump(self, kit):
        g, s = self.io.get, self.io.set
        todo = {}
        for d in kit.doses:
            if d.channel.startswith("P"):
                todo[d.channel] = (g(f"pump.{d.channel}.ml"), d.grams / self.m["pumps"][d.channel]["density"], d)
                s(f"pump.{d.channel}", 100)
        t0, dry = self.clock(), {}
        while todo:
            for ch, (start, ml, d) in list(todo.items()):
                if ch in dry:
                    if ch in self.alerts:                    # paused until someone presses "refilled"
                        continue
                    del dry[ch]
                    t0 = self.clock()                        # the wait for a refill does not count
                    s(f"pump.{ch}", 100)
                    continue
                elif not g(f"pump.{ch}.wet"):
                    s(f"pump.{ch}", 0)
                    dry[ch] = True
                    self.alert(ch, f"Refill {self.m['pumps'][ch]['fluid']}: a dish is waiting for it")
                    continue
                # Slow down near the end: at full speed one late reading would add a lot of truffle oil.
                p = self.m["pumps"][ch]
                left = ml - (g(f"pump.{ch}.ml") - start)
                speed = max(4.0, min(100.0, 100 * left / (p["ml_s"] * max(0.25, 2.5 * self.lag))))
                if left <= p["ml_s"] * speed / 100 * self.lag / 2:
                    s(f"pump.{ch}", 0)
                    kit.order.dosed[d.ingredient] = round((ml - left) * p["density"], 1)
                    self.stock[ch] -= d.grams
                    del todo[ch]
                else:
                    s(f"pump.{ch}", speed)
            if self.clock() - t0 > (180 if dry else 60):
                raise Fault("a sauce tank stayed empty" if dry else "a pump did not finish")
            yield
