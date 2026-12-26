"""Cups in the counter, sauces, and the temperature history of the counter (rule 8)."""

from itertools import product
from math import exp

from .config import limit_at
from .errors import CommandError

MINUTE = 60.0
PARTS = ("basket", "extras", "finish")           # of a dish, in the order in which their cups are fetched for planning

# What a slot can hold (journal key "slot:A-K1", missing = empty):
#   ok       a full cup that may be used, until the wall time `until`
#   used     an emptied cup, to be taken out
#   blocked  do not use, `why` says the reason (a code in messages.yaml)
#   gone     the machine expected a cup and did not find one


class Inventory:
    def __init__(self, m):
        self.m, self.store, self.clock = m, m.store, m.clock
        c = m.cfg
        rack = c.machine["rack"]
        self.max_age = rack["max_age_min"] * MINUTE
        self.max_open_age = rack["max_age_open_min"] * MINUTE
        self.max_open_s, self.air_cold = rack["max_open_s_total"], rack["air_cold_c"]
        self.air_hot, self.hot_max_s, self.hot_max_cs = rack["air_hot_c"], rack["hot_max_min"] * MINUTE, rack["hot_max_c_min"] * MINUTE
        self.max_c = rack["max_product_c"]
        ctl = c.control["counter"]
        self.margin_c, self.warn_c = ctl["margin_c"], ctl["warn_below_max_c"]
        self.margin_s, self.margin_openings = ctl["age_margin_s"], ctl["openings_margin"]
        self.counter = ctl
        self.gap_max = c.control["waits"]["temp_gap_max_min"] * MINUTE
        self.dose = c.control["dose"]
        self.low_level = c.control["low_level_g"]
        self.loads = c.recipes["loads"]
        self.vessels = c.control["vessels"]
        self.places = {n: m.loader.geo.places[n] for n in m.loader.geo.slots}
        self.slots = list(self.places)
        self.recent: list[float] = []             # last product temperatures
        self.recent_air: list[float] = []
        self.air_t = m.clock.wall()               # wall time of the last reading of the air
        self.air_sum = self.store["air_sum"] or {"t": self.air_t, "s": 0.0}      # degrees times seconds since the machine was built
        self.air_mean = None                      # average of about the last half hour
        self.last_reading_t = None                # wall time
        self.checked = -1e9
        self.low_was: dict = {}

    # --- cups -----------------------------------------------------------------------------------------

    def slot(self, name: str) -> dict:
        return self.store["slot:" + name] or {"s": "empty"}

    def set_slot(self, name: str, state: str, **change) -> None:
        if state == "empty":
            self.store.put("slot:" + name, None)
        else:
            self.store.put("slot:" + name, {**self.slot(name), "s": state, **change})

    def kind_of(self, slot: str) -> str:
        """big or small"""
        return self.places[slot].slot_type

    def fits(self, slot: str, type_: str) -> bool:
        return self.vessels[self.loads[type_]["cup"]]["place"] == self.kind_of(slot)

    def label(self, type_: str) -> str:
        return self.loads.get(type_, {}).get("label", type_)

    def age(self, slot: str) -> float:
        """Seconds since loading."""
        return self.clock.wall() - self.slot(slot).get("t", 0.0)

    def left(self, slot: str) -> float:
        """Seconds until the cup must not be used any more."""
        s, wall = self.slot(slot), self.clock.wall()
        if not s.get("t") or wall < s["t"] - 1:
            return -1.0
        return min(s.get("until", 0.0), s["t"] + self.max_age) - wall

    def opens(self, type_: str) -> int:
        """How often its lid opens for a cup: to take it out, and again to put it back empty. A used basket goes to another place."""
        return 1 if self.loads[type_]["cup"] == "basket" else 2

    def mean_air(self, slot: str) -> float | None:
        """Average of the counter air since the cup was put in. None = nobody knows."""
        s = self.slot(slot)
        t0, sum0 = s.get("air0") or (None, 0.0)
        if s.get("air_warm") or t0 is None:
            return None
        t = self.air_sum["t"] - t0
        return (self.air_sum["s"] - sum0) / t if t > 60.0 else self.air_c

    def open_limit(self, type_: str, age_s: float, mean: float | None) -> float:
        """Rule 8: so many seconds may its half lid have been open altogether over a cup of this age. mean: the average of the counter
        air since it was put in, None = nobody knows."""
        margin = self.counter["air_margin_c"]
        if mean is not None and mean > self.air_hot - margin and (age_s > self.hot_max_s or age_s * mean > self.hot_max_cs):
            return 0.0
        warm = mean is None or mean > self.air_cold - margin
        return limit_at(self.max_open_s[self.loads[type_]["cold_class"]]["warm" if warm else "cold"], age_s / MINUTE)

    def open_s_left(self, slot: str, careful: bool = False) -> float:
        """For so many seconds may its lid still be open until the cup hangs in the tool. careful: for a plan, the cup will be older
        when its turn comes, and the air may be warmer until then."""
        s, age, mean = self.slot(slot), self.age(slot), self.mean_air(slot)
        if careful:
            age += self.counter["ahead_s"]
            mean = None if mean is None else mean + self.counter["air_ahead_c"]
        return self.open_limit(s["type"], age, mean) - (self.m.lids.open_total(self.places[slot].lid) - s.get("lid_s", 0.0))

    def openings_left(self, slot: str, careful: bool = False) -> int:
        """The same as a number of openings. The one through which the cup is taken out counts as well."""
        return self._as_openings(self.open_s_left(slot, careful))

    def _as_openings(self, seconds: float) -> int:
        return max(0, int((seconds - self.counter["first_s"]) // self.counter["opening_s"]) + 1)

    def usable(self, slot: str, spare: float = 90.0, openings: int = 0, careful: bool = False, loading_s: float = 0.0) -> bool:
        """openings: so often its lid will open before the opening through which it is taken out. careful: for planning. loading_s: and
        so many seconds for a loading."""
        lid_shut = self.store["lid:" + self.places[slot].lid] is None
        need = loading_s + openings * self.counter["opening_s"] + (self.counter["first_s"] if lid_shut else 6.0)
        return self.slot(slot)["s"] == "ok" and self.left(slot) > spare and not self.too_warm and self.open_s_left(slot, careful) >= need

    def life(self, slot: str) -> float:
        """About how many seconds until it is over with this cup, by time or by openings of its lid."""
        return min(self.left(slot), self.openings_left(slot, True) * self.counter["opening_every_s"])

    def needs(self, type_: str) -> float:
        """Seconds a cup must still last when it is taken out: until its food is in the drum."""
        return 90.0 + self.loads[type_].get("dip_max_s", 0.0)

    def cups(self, type_: str, taken=(), last_chance: bool = False) -> list[str]:
        """Slots with a cup of this type that lasts long enough for a dish, the one that runs out first at the front. Cups
        that have already been out of the cold for a while come last: they might not last until they are needed.
        last_chance: the dish is already under way, any cup will do that may be used at all."""
        limit = self.m.cfg.control["loader"]["out_of_cold_max_s"] / 3
        away = {(self.store["held"] or {}).get("home")}
        spare = 0.0 if last_chance else self.margin_s
        return sorted((n for n in self.slots if self.slot(n).get("type") == type_ and n not in taken and n not in away
                       and self.usable(n, spare + self.needs(type_), careful=not last_chance)),
                      key=lambda n: (self.slot(n).get("out_s", 0) > limit, self.life(n), n))

    def load(self, slot: str, type_: str | None) -> None:
        """A person says what stands in a slot now."""
        if slot not in self.slots:
            raise CommandError(f"There is no place {slot}.")
        if type_ is None:
            self.set_slot(slot, "empty")
            return
        if type_ not in self.loads:
            raise CommandError("There is no such cup.")
        if not self.fits(slot, type_):
            raise CommandError("This kind of cup does not belong into this row.")
        if self.no_new_cups:
            raise CommandError("The counter is too warm. No cups can be loaded until it is cold again.")
        now = round(self.clock.wall(), 1)
        self.store.put("slot:" + slot, {"s": "ok", "type": type_, "t": now, "until": round(now + self.max_age, 1),
                                          "lid_s": round(self.m.lids.open_total(self.places[slot].lid), 1),
                                          "air0": [round(self.air_sum["t"], 1), round(self.air_sum["s"], 1)], "air_warm": self.air_unknown})

    def stood_open(self, half: str, since: float) -> None:
        """Rule 8: the lid has been open for too long at the wall time `since`; from then on the short limit counts."""
        end = round(since + self.max_open_age, 1)
        for n in self.slots:
            s = self.slot(n)
            if self.places[n].lid == half and s["s"] == "ok" and s.get("until", 0.0) > end:
                self.set_slot(n, "ok", until=end)
                self.m.notes.show("LID_LONG_OPEN", half, side=half, minutes=round(self.max_open_age / 60))

    # --- temperature and time -------------------------------------------------------------------------

    @property
    def product_c(self) -> float | None:
        """Middle of the last readings of the product dummy."""
        v = sorted(self.recent)
        return v[len(v) // 2] if v else None

    @property
    def air_c(self) -> float | None:
        v = sorted(self.recent_air)
        return v[len(v) // 2] if len(v) >= 3 else None

    @property
    def air_unknown(self) -> bool:
        return self.clock.wall() - self.air_t > self.counter["air_gap_s"]

    def _watch_air(self, air: float | None, wall: float) -> None:
        """Rule 8 counts with the average of the air since a cup was put in: food follows the air slowly. Not known for a while = warm."""
        a, saved = self.air_sum, self.store["air_t"]       # saved: before a power cut, for example
        gap = max(wall - self.air_t, wall - saved if saved and not self.recent_air else 0.0)
        if air is not None and -20 < air < 60:
            self.recent_air = (self.recent_air + [air])[-5:]
            self.air_t = wall
            t = self.air_c if self.air_c is not None else air
            dt = min(max(0.0, wall - a["t"]), 600.0)
            self.air_sum = a = {"t": wall, "s": a["s"] + t * dt}
            self.air_mean = t if self.air_mean is None else self.air_mean + (t - self.air_mean) * min(1.0, dt / self.counter["air_mean_s"])
            if not saved or not 0 <= wall - saved < 30:
                self.store.update({"air_t": round(wall, 1), "air_sum": {"t": round(a["t"], 1), "s": round(a["s"], 1)}})
        if gap > self.counter["air_gap_s"]:
            touched = [n for n in self.slots if self.slot(n)["s"] == "ok" and not self.slot(n).get("air_warm")]
            for n in touched:
                self.set_slot(n, "ok", air_warm=True)
            if touched:
                self.m.log(f"counter air: no reading for {gap:.0f} s. For {len(touched)} cups the lid may be open for a shorter time now")
        if self.air_mean is not None and self.air_mean > self.air_cold and len(self.recent_air) >= 3:
            self.m.notes.show("AIR_WARM", temp=f"{self.air_mean:.1f}", max=f"{self.air_cold:.0f}")
        elif self.air_mean is not None and self.air_mean < self.air_cold - self.counter["air_margin_c"]:
            self.m.notes.clear("AIR_WARM")
        if self.no_new_cups and not self.too_warm:
            self.m.notes.show("AIR_HOT", temp=f"{self.air_mean:.1f}", max=f"{self.air_cold:.0f}")
        else:
            self.m.notes.clear("AIR_HOT")

    @property
    def too_warm(self) -> bool:
        t = self.product_c
        return t is not None and t > self.max_c - self.margin_c

    @property
    def air_ahead(self) -> float | None:
        """The average of the air that a cup will see which is put in now. When the counter is cold again, the last hour does not count."""
        mean = None if self.air_unknown else self.air_mean
        if mean is not None and self.air_c is not None and self.air_c <= self.air_cold:
            mean = min(mean, self.air_cold + 0.3)
        return None if mean is None else mean + self.counter["air_ahead_c"]

    @property
    def no_new_cups(self) -> bool:
        """The counter is so warm that a cup would be over before it can be used. Loading would only waste food."""
        return self.too_warm or (self.air_ahead or 0.0) > self.air_hot - self.counter["air_margin_c"]

    def block_all(self, why: str) -> int:
        n = 0
        for name in self.slots:
            if self.slot(name)["s"] == "ok":
                self.set_slot(name, "blocked", why=why)
                n += 1
        return n

    def check(self) -> None:
        """Every few seconds: is the counter cold enough, are cups too old, is there enough sauce?"""
        now = self.clock.now()
        if now - self.checked < 5.0:
            return
        self.checked = now
        wall = self.clock.wall()
        s = self.m.io.sensors["temps"]
        value = s.value[1] if s.value and s.age < 15.0 else None
        self._watch_air(s.value[0] if s.value and s.age < 15.0 else None, wall)
        beat = self.store["counter"]                       # {"t": wall time of the last good reading, "c": value}
        if beat and wall < beat["t"] - 60:                 # the clock runs behind: no age can be trusted any more
            if self.block_all("CLOCK_WRONG"):
                self.m.notes.show("CLOCK_WRONG")
            self.store.put("counter", {"t": round(wall, 1), "c": beat["c"]})
            beat = self.store["counter"]
        if value is not None and -20 < value < 60:
            self.recent = (self.recent + [value])[-5:]
            if len(self.recent) >= 3:
                if beat and wall - beat["t"] > self.gap_max and self.block_all("COLD_UNKNOWN"):
                    self.m.notes.show("COLD_UNKNOWN", minutes=round((wall - beat["t"]) / 60))
                if not beat or wall - beat["t"] > 55:
                    self.store.put("counter", {"t": round(wall, 1), "c": round(self.product_c, 1)})
                self.m.notes.clear("COLD_SENSOR")
        elif beat is None or wall - beat["t"] > 120:
            self.m.notes.show("COLD_SENSOR")
            if beat and wall - beat["t"] > self.gap_max and self.block_all("COLD_UNKNOWN"):
                self.m.notes.show("COLD_UNKNOWN", minutes=round((wall - beat["t"]) / 60))
        t = self.product_c
        if t is not None and len(self.recent) >= 3:
            if self.too_warm:
                self.block_all("TOO_WARM")
                self.m.notes.show("TOO_WARM", temp=f"{t:.1f}", max=f"{self.max_c:.0f}")   # also when no cup is left that could be blocked
            elif t > self.max_c - self.warn_c:
                self.m.notes.show("GETTING_WARM", temp=f"{t:.1f}")
            elif t < self.max_c - self.warn_c - 0.2:
                self.m.notes.clear("GETTING_WARM")
        for code in ("TOO_WARM", "COLD_UNKNOWN", "CLOCK_WRONG"):
            if self.m.notes.shown(code) and not self.any_blocked(code) and not (code == "TOO_WARM" and self.too_warm):
                self.m.notes.clear(code)
        for half in ("left", "right"):
            if not any(self.places[n].lid == half and self.slot(n)["s"] == "ok"
                       and self.slot(n)["until"] < self.slot(n)["t"] + self.max_age - 1 for n in self.slots):
                self.m.notes.clear("LID_LONG_OPEN", half)
        old = [n for n in self.slots if self.slot(n)["s"] == "ok" and self.left(n) <= 90.0]
        for n in old:
            self.set_slot(n, "blocked", why="CUP_TOO_OLD")
        for n in self.slots:
            shut = self.store["lid:" + self.places[n].lid] is None
            if self.slot(n)["s"] == "ok" and self.open_s_left(n) < (self.counter["first_s"] if shut else 0.0):
                self.set_slot(n, "blocked", why="LID_TOO_OFTEN")
        for why in ("CUP_TOO_OLD", "LID_TOO_OFTEN"):
            out = [n for n in self.slots if self.slot(n).get("why") == why and self.slot(n)["s"] == "blocked"]
            if out:
                self.m.notes.show(why, slots=", ".join(out))
            else:
                self.m.notes.clear(why)
        soon = [n for n in self.slots if self.slot(n)["s"] == "ok" and self.soon(n)]
        if soon:
            soon.sort(key=self.life)
            self.m.notes.show("CUPS_SOON", slots=", ".join(f"{n} ({self.label(self.slot(n)['type'])})" for n in soon))
        else:
            self.m.notes.clear("CUPS_SOON")
        self._levels()

    def soon(self, slot: str) -> bool:
        """Staff should know early that this cup will be over soon."""
        return self.left(slot) < self.counter["soon_min"] * MINUTE or self.openings_left(slot) <= self.counter["soon_openings"]

    def any_blocked(self, why: str) -> bool:
        return any(self.slot(n)["s"] == "blocked" and self.slot(n).get("why") == why for n in self.slots)

    # --- sauces ---------------------------------------------------------------------------------------

    def liquid(self, name: str) -> dict:
        return self.store["liquid:" + name] or {"left": 0.0, "t": None}

    def refilled(self, name: str, grams: float | None = None) -> None:
        if name not in self.m.cfg.machine["pumps"]:
            raise CommandError("Unknown sauce.")
        full = self.m.cfg.machine["pumps"][name]["tank_g"]
        g = full if grams is None else float(grams)
        if not 0 < g <= full * 1.05:
            raise CommandError(f"The container holds {full} g.")
        self.store.put("liquid:" + name, {"left": round(g, 1), "t": round(self.clock.wall(), 1)})
        self.m.notes.clear("SAUCE_LOW", name)
        self.m.notes.clear("SAUCE_BLOCKED", name)

    def take(self, name: str, grams: float) -> None:
        q = self.liquid(name)
        self.store.put("liquid:" + name, {**q, "left": round(max(0.0, q["left"] - grams), 1)})

    def block_liquid(self, name: str, why: str) -> None:
        q = self.liquid(name)
        self.store.put("liquid:" + name, {**q, "why": why, **({"left": 0.0} if why == "SAUCE_EMPTY" else {})})

    def liquid_trouble(self, name: str, grams: float) -> str | None:
        q = self.liquid(name)
        if q.get("why"):
            return "SAUCE_BLOCKED"
        if q["left"] - grams < self.dose["reserve_g"].get(name, 0):
            return "SAUCE_LOW"
        if q["t"] is None or self.clock.wall() - q["t"] > self.dose["max_sauce_h"] * 3600:
            return "SAUCE_OLD"
        return None

    def _levels(self) -> None:
        io = self.m.io
        for name, limit in self.low_level.items():
            low = io.get(name + "_low")
            if low and not self.low_was.get(name) and io.since(name + "_low") > 2.0:
                self.low_was[name] = True
                if self.liquid(name)["left"] > limit:
                    self.store.put("liquid:" + name, {**self.liquid(name), "left": float(limit)})
            elif not low:
                self.low_was[name] = False
        need = {}
        for d in self.m.cfg.recipes["dishes"].values():
            for n, g in d["jug_g"].items():
                need[n] = max(need.get(n, 0), g)
        for name in self.m.cfg.liquids:
            why = self.liquid_trouble(name, need.get(name, 0))
            label = name.replace("_", " ")
            for code in ("SAUCE_BLOCKED", "SAUCE_LOW", "SAUCE_OLD"):
                if code != why:
                    self.m.notes.clear(code, name)
            if why:
                self.m.notes.show(why, name, label=label, left=round(self.liquid(name)["left"]),
                                  reason=self.m.notes.text(self.liquid(name).get("why") or "SAUCE_LOW",
                                                           {"label": label})["title"])

    # --- can a dish be made? --------------------------------------------------------------------------

    def plan(self, dish: str, taken=(), now: bool = False, loading: dict | None = None) -> tuple[dict, list[str]]:
        """Which cups a dish would use: ({part: slot}, [load types that are missing]). Every cup fetched before opens a lid and
        shortens the life of the cups under it: only cups are planned that will still be good when it is their turn. now: the dish
        begins while the cups in `taken` have not been fetched yet, their openings count as well. loading: {half: seconds} it will stay
        open for people before that."""
        d, missing = self.m.cfg.recipes["dishes"][dish], []
        parts = [p for p in PARTS if d.get(p)]
        half = {n: p.lid for n, p in self.places.items()}
        ahead = [h for h in self.m.lids.halves if self.store["lid:" + h] is not None]       # it will shut before our turn comes
        if now:
            ahead += [half[n] for n in taken if n in half and "type" in self.slot(n) for _ in range(self.opens(self.slot(n)["type"]))]
            home = (self.store["held"] or {}).get("home")
            if home in half and home not in taken:
                ahead.append(half[home])                          # the cup in the tool still has to go back
        choice = []
        for p in parts:
            free = self.cups(d[p], taken)
            under = [[n for n in free if half[n] == h] for h in self.m.lids.halves]        # the first and the last to run out
            choice.append(sorted({n for u in under for n in (*u[:1], *u[-1:])}, key=free.index))
            if not free:
                missing.append(d[p])
        if missing:
            return {p: c[0] for p, c in zip(parts, choice, strict=True) if c}, missing
        good = []
        for slots in product(*choice):
            before = list(ahead)
            for n in slots:
                if not self.usable(n, 0.0, before.count(half[n]) + self.margin_openings, True, (loading or {}).get(half[n], 0.0)):
                    break
                before += [half[n]] * self.opens(self.slot(n)["type"])
            else:
                if len(set(slots)) == len(slots):
                    good.append(slots)
        if good:
            best = min(good, key=lambda slots: (sum(self.life(n) for n in slots), slots))
            return dict(zip(parts, best, strict=True)), []
        shortest = min(range(len(parts)), key=lambda i: max(self.openings_left(n, True) for n in choice[i]))
        return {p: c[0] for i, (p, c) in enumerate(zip(parts, choice, strict=True)) if i != shortest}, [d[parts[shortest]]]

    def dry(self, dish: str) -> list[str]:
        """Sauces that are missing for a dish."""
        return [n for n, g in self.m.cfg.recipes["dishes"][dish]["jug_g"].items() if self.liquid_trouble(n, g)]

    def missing(self, dish: str, taken=(), now: bool = False) -> list[str]:
        """What a person has to bring before this dish can be made, in words; empty = nothing."""
        return ["Cup: " + self.label(t) for t in self.plan(dish, taken, now)[1]] \
            + ["Sauce: " + n.replace("_", " ") for n in self.dry(dish)]

    def side_to_load(self) -> str:
        return self._best_loading()[0]

    def requests(self) -> list[dict]:
        """Order-driven loading: exactly which cup to put into which slot, so that the waiting orders can go on after one loading."""
        m = self.m
        if m.mode == "loading" or m.opening or m.want == "loading":
            return self._requests(m.loading_side)[0]
        return self._best_loading()[1]

    def _queue(self) -> list[tuple]:
        """The next orders whose cups are not on their way yet: (order, dish)."""
        if self.no_new_cups:
            return []
        nxt = self.m.line.next
        return ([(nxt.r["order"], nxt.r["dish"])] if nxt and nxt.parked and not nxt.fault else []) \
            + [(o["id"], o["dish"]) for o in self.m.orders.waiting()][:self.counter["orders_ahead"]]

    def _best_loading(self) -> tuple[str, list[dict]]:
        """Which half to open, and the cups for it. The next order has to get everything it needs; then as few full cups as possible may
        be lost, because the lid stays open for people and that ends their life; then as many orders as possible."""
        found = []
        for i, h in enumerate(self.m.lids.halves):
            wish, short, orders = self._requests(h)
            new = {r["slot"] for r in wish}
            full = [n for n in self.slots if self.places[n].lid == h and self.slot(n)["s"] == "ok"]
            lost = sum(n in new or self.open_s_left(n) - self.counter["loading_s"] < self.counter["first_s"] for n in full)
            idle = sum(self.places[n].lid == h for n in self.slots) - len(full)
            found.append((short, lost, -orders, -idle, i, h, wish))
        return min(found)[5:]

    def _still_open_s(self, side: str) -> dict:
        """So long will this half still be open for the loading that comes or is under way."""
        return {side: max(0.0, self.counter["loading_s"] - self.m.lids.open_for(side))}

    def _requests(self, side: str) -> tuple[list[dict], int, int]:
        """(cups to put under this lid, openings that the next order lacks nevertheless, orders that can go on afterwards). Cups that will
        not last until it is their turn are left out: they would only be thrown away. So nothing is asked for beyond an order for
        which another loading will be necessary."""
        line = self.m.line
        dishes, taken, plans, loading = self.m.cfg.recipes["dishes"], set(line.reserved()), [], self._still_open_s(side)
        opened = dict.fromkeys(self.m.lids.halves, 0)                    # openings before it is an order's turn
        for n in taken:
            if self.slot(n)["s"] == "ok":
                opened[self.places[n].lid] += self.opens(self.slot(n)["type"])
        for order, dish in self._queue():                                # first what is there already, so that nothing of it is replaced
            slots = self.plan(dish, tuple(taken), bool(taken), loading)[0]
            taken.update(slots.values())
            plans.append((order, [(dishes[dish][p], slots.get(p)) for p in PARTS if dishes[dish].get(p)]))
        held = (self.store["held"] or {}).get("home")
        free = sorted((n for n in self.slots if self.places[n].lid == side and n not in taken and n != held),
                      key=lambda n: ({"empty": 0, "used": 1, "ok": 9}.get(self.slot(n)["s"], 2), self.life(n) if self.slot(n)["s"] == "ok" else 0, n))
        out, short, orders = [], 0, 0
        for i, (order, cups) in enumerate(plans):
            places, lack, opened_then = self._places_for(cups, opened, loading, free)
            if i and (lack or any(self.slot(n)["s"] == "ok" for n, _ in places)):
                break
            short, orders = short + lack, orders + (not lack)
            opened = opened_then
            for n, t in places:
                free.remove(n)
                out.append({"slot": n, "type": t, "label": self.label(t), "order": order})
        return out, short, orders

    def _places_for(self, cups: list, before: dict, loading: dict, free: list) -> tuple[list, int, dict]:
        """Places for the cups that a dish lacks: ([(slot, type)], missing openings, openings of each half afterwards). cups: [(type, slot
        or None)] in the order in which they are fetched; before: how often each half will have opened by then."""
        opened, places, lack, free = dict(before), [], 0, list(free)
        for t, n in cups:
            if n is not None:
                left = self._as_openings(self.open_s_left(n, True) - loading.get(self.places[n].lid, 0.0))
            else:
                n, left = next((x for x in free if self.fits(x, t)), None), self.allowed(t)
                if n is None:
                    lack += 100
                    continue
                free.remove(n)
                places.append((n, t))
            h = self.places[n].lid
            lack += max(0, opened[h] + 1 + self.margin_openings - left)
            opened[h] += self.opens(t)
        return places, lack, opened

    def allowed(self, type_: str) -> int:
        """How often its lid may open for a cup of this kind that is put in now, when this loading is over."""
        return self._as_openings(self.open_limit(type_, self.counter["ahead_s"], self.air_ahead) - self.counter["loading_s"])

    def proposals(self) -> list[dict]:
        """For the places that are still free then: the loads that are used most, in the same mixture under both lids, so that a dish
        finds all its cups in one half. But only cups that will probably be used before their life is over (`fill_chance`): every cup
        too many is food thrown away. A place without a proposal stays empty."""
        dishes, chance = self.m.cfg.recipes["dishes"], self.counter["fill_chance"]
        times = dict.fromkeys(dishes, 1)                         # every dish counts once, and once more for every order
        for o in self.m.orders.all():
            if o["dish"] in times:
                times[o["dish"]] += 1
        uses: dict = {}
        for d, n in times.items():
            for p in PARTS:
                if t := dishes[d].get(p):
                    uses[t] = uses.get(t, 0) + n
        all_ = sum(times.values())
        per_dish = sum(n * self.opens(t) for t, n in uses.items()) / all_ / len(self.m.lids.halves)       # openings of one half
        asked, _, orders = self._requests(self.m.loading_side if self.m.mode == "loading" else self.side_to_load())
        wish = {r["slot"]: r["type"] for r in asked}
        # The cups for these orders are there or asked for. What comes after them needs another loading: nothing is brought for it now.
        coming = [dishes[d][p] for _, d in self._queue()[:orders] for p in PARTS if dishes[d].get(p)]
        held = (self.store["held"] or {}).get("home")
        count: dict = {}
        for n in self.slots:
            if n in wish or self.slot(n)["s"] == "ok":
                k = self.places[n].lid, wish.get(n) or self.slot(n)["type"]
                count[k] = count.get(k, 0) + 1

        def likely(t: str) -> bool:
            """Will one more cup of this kind find its dish in time?"""
            if self.no_new_cups:
                return False
            during = min(self.allowed(t) / per_dish, self.max_age / self.counter["dish_every_s"])         # so many dishes are made while it lasts
            spare = sum(c for (_, x), c in count.items() if x == t) - coming.count(t)
            mean, p, sum_ = uses[t] / all_ * during, 1.0, 0.0                                              # Poisson: at least spare + 1 of them need it
            for k in range(spare + 1):
                p = p * mean / k if k else exp(-mean)
                sum_ += p
            return 1.0 - sum_ >= chance

        out = []
        for n in self.slots:
            if n in wish or n == held or self.slot(n)["s"] == "ok":
                continue
            types = [t for t in uses if self.fits(n, t) and likely(t)]
            if not types:
                continue
            h = self.places[n].lid
            t = max(types, key=lambda t: (uses[t] / (count.get((h, t), 0) + 1), t))
            count[h, t] = count.get((h, t), 0) + 1
            out.append({"slot": n, "type": t, "label": self.label(t)})
        return out
