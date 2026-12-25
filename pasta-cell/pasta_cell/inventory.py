"""Cups in the counter, sauces, and the temperature history of the counter (rule 8)."""

from .errors import CommandError

MINUTE = 60.0

# What a slot can hold (journal key "slot:A-K1", missing = empty):
#   ok       a full cup that may be used
#   used     an emptied cup, to be taken out
#   blocked  do not use, `why` says the reason (a code in messages.yaml)
#   gone     the machine expected a cup and did not find one


class Inventory:
    def __init__(self, m):
        self.m, self.store, self.clock = m, m.store, m.clock
        c = m.cfg
        self.max_age = c.machine["rack"]["max_age_min"] * MINUTE
        self.max_c = c.machine["rack"]["max_product_c"]
        ctl = c.control["counter"]
        self.margin_c, self.warn_c = ctl["margin_c"], ctl["warn_below_max_c"]
        self.margin_s = ctl["age_margin_s"]
        self.gap_max = c.control["waits"]["temp_gap_max_min"] * MINUTE
        self.dose = c.control["dose"]
        self.low_level = c.control["low_level_g"]
        self.kits, self.finishes = c.recipes["kits"], c.recipes["finishes"]
        self.slots = list(m.loader.geo.slots)
        self.recent: list[float] = []             # last product temperatures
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

    @staticmethod
    def group(slot: str) -> str:
        return "finish" if slot[2] == "F" else "kit"

    def label(self, type_: str) -> str:
        return (self.kits.get(type_) or self.finishes.get(type_) or {}).get("label", type_)

    def age(self, slot: str) -> float:
        """Seconds since loading."""
        return self.clock.wall() - self.slot(slot).get("t", 0.0)

    def usable(self, slot: str, spare: float = 0.0) -> bool:
        s = self.slot(slot)
        return s["s"] == "ok" and 0 <= self.age(slot) + spare < self.max_age - self.margin_s and not self.too_warm

    def cups(self, type_: str) -> list[str]:
        """Slots with a usable cup of this type, oldest first. Cups that have already been out of the cold for a
        while come last: they might not last until they are needed."""
        limit = self.m.cfg.control["loader"]["out_of_cold_max_s"] / 3
        return sorted((n for n in self.slots if self.slot(n).get("type") == type_ and self.usable(n)),
                      key=lambda n: (self.slot(n).get("out_s", 0) > limit, self.slot(n)["t"]))

    def load(self, slot: str, type_: str | None) -> None:
        """A person says what stands in a slot now."""
        if slot not in self.slots:
            raise CommandError(f"There is no place {slot}.")
        if type_ is None:
            self.set_slot(slot, "empty")
            return
        kinds = self.finishes if self.group(slot) == "finish" else self.kits
        if type_ not in kinds:
            raise CommandError("This kind of cup does not belong into this row.")
        if self.too_warm:
            raise CommandError("The counter is too warm. No cups can be loaded until it is cold again.")
        self.store.put("slot:" + slot, {"s": "ok", "type": type_, "t": round(self.clock.wall(), 1)})

    # --- temperature and time -------------------------------------------------------------------------

    @property
    def product_c(self) -> float | None:
        """Middle of the last readings of the product dummy."""
        v = sorted(self.recent)
        return v[len(v) // 2] if v else None

    @property
    def too_warm(self) -> bool:
        t = self.product_c
        return t is not None and t > self.max_c - self.margin_c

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
                n = self.block_all("TOO_WARM")
                if n or self.any_blocked("TOO_WARM"):
                    self.m.notes.show("TOO_WARM", temp=f"{t:.1f}", max=f"{self.max_c:.0f}")
            elif t > self.max_c - self.warn_c:
                self.m.notes.show("GETTING_WARM", temp=f"{t:.1f}")
            elif t < self.max_c - self.warn_c - 0.2:
                self.m.notes.clear("GETTING_WARM")
        for code in ("TOO_WARM", "COLD_UNKNOWN", "CLOCK_WRONG"):
            if self.m.notes.shown(code) and not self.any_blocked(code) and not (code == "TOO_WARM" and self.too_warm):
                self.m.notes.clear(code)
        old = [n for n in self.slots if self.slot(n)["s"] == "ok" and not self.usable(n) and not self.too_warm]
        for n in old:
            self.set_slot(n, "blocked", why="CUP_TOO_OLD")
        out = [n for n in self.slots if self.slot(n).get("why") == "CUP_TOO_OLD" and self.slot(n)["s"] == "blocked"]
        if out:
            self.m.notes.show("CUP_TOO_OLD", slots=", ".join(out))
        else:
            self.m.notes.clear("CUP_TOO_OLD")
        self._levels()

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
            for part in ("doses_g", "after_heat_g"):
                for n, g in (d.get(part) or {}).items():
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

    def missing(self, dish: str) -> list[str]:
        """What a person has to bring before this dish can be made; empty = nothing."""
        d = self.m.cfg.recipes["dishes"][dish]
        out = []
        if not self.cups(d["kit"]):
            out.append("Cup: " + self.label(d["kit"]))
        if d.get("finish") and not self.cups(d["finish"]):
            out.append("Cup: " + self.label(d["finish"]))
        for part in ("doses_g", "after_heat_g"):
            for n, g in (d.get(part) or {}).items():
                if self.liquid_trouble(n, g):
                    out.append("Sauce: " + n.replace("_", " "))
        return out
