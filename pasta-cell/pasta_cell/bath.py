"""The hot-water bath with its basket places.

The bath's own thermostat keeps the temperature; this program only allows the heat (never without enough water, rule 4),
adds a little fresh water after every basket and keeps the time of every basket: `hot_s` counts only while the
thermometer shows more than min_c (rule 3), the time since the basket went in counts always (rule 13).
"""

from .errors import StopFault


class Bath:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.b, self.c = m.cfg.machine["bath"], m.cfg.control["bath"]
        self.places = list(self.b["places"])
        self.count_c = self.b["min_c"] + self.c["margin_c"]
        self.t = m.clock.now()
        self.saved = {}                           # place -> last time its basket was written to the journal
        self.owed_ml = 0.0                        # fresh water still to be added
        self.valve_t = None                       # since when the valve is open
        self.valve_for = None                     # refill, level
        self.valve_ml = 0.0
        self.no_water = False
        self.enabled = True                       # the cleaning page can switch the bath off
        self.mark, self.rising = (-1e9, 1e9), False       # (time, temperature) two minutes ago
        self.heating_t = None                     # since when it has been heating without getting warm enough
        self.seen: dict = {}                      # place -> (lowest, highest) reading while its basket is in

    # --- water ----------------------------------------------------------------------------------------

    @property
    def temp(self) -> float | None:
        s = self.io.sensors["temps"]
        v = s.value[3] if s.value and len(s.value) > 3 and s.age < 6.0 else None
        return v if v is not None and 0.0 < v < 106.0 else None

    @property
    def level_ok(self) -> bool:
        return self.io.get("bath_level")

    @property
    def too_high(self) -> bool:
        """The overflow is blocked: no fresh water, no further basket. The heat may go on."""
        return self.io.get("bath_high")

    @property
    def ready(self) -> bool:
        """Warm enough for another cold basket."""
        t = self.temp
        return t is not None and t >= self.c["start_c"] and self.level_ok and not self.too_high

    @property
    def counts(self) -> bool:
        t = self.temp
        return t is not None and t >= self.count_c and self.level_ok

    # --- baskets (journal key "bath:B1") --------------------------------------------------------------

    def basket(self, place: str) -> dict | None:
        return self.m.store["bath:" + place]

    def baskets(self) -> list[tuple[str, dict]]:
        return [(p, b) for p in self.places if (b := self.basket(p))]

    def free_place(self) -> str | None:
        return next((p for p in self.places if not self.basket(p)), None)

    def place_of(self, dish_n) -> str | None:
        return next((p for p, b in self.baskets() if b["dish"] == dish_n and not b.get("bad")), None)

    def put(self, place: str, **info) -> None:
        t = self.temp
        self.seen[place] = [t, t] if t is not None else None
        self.m.store.update({"bath:" + place: {**info, "t_in": round(self.clock.wall(), 1), "hot_s": 0.0, "min_c": t, "max_c": t,
                                               "lifts": 0, "lift_t": round(self.clock.wall(), 1)},
                             "slot:" + info["slot"]: None})                # wet baskets never go back into the rack
        self.saved[place] = self.clock.now()

    def lost(self, place: str) -> StopFault:
        """The tool did not get hold of the basket. Whether it still stands there only a person can see (see recovery)."""
        self.m.store.put("bath:" + place, {**self.basket(place), "lost": True})
        return StopFault("BASKET_LOST", place=place)

    def leaving(self, place: str) -> None:
        """The basket is being lifted out: its time ends now."""
        self.m.store.put("bath:" + place, {**self.basket(place), "t_out": round(self.clock.wall(), 1)})

    def taken(self, place: str) -> dict:
        """The basket hangs in the tool. Returns what is known about its bath."""
        b = self.basket(place)
        self.m.store.put("bath:" + place, None)
        self.seen.pop(place, None)
        self.owed_ml += self.b["refill_ml_per_basket"]
        return {**b, "in_s": round(b.get("t_out", self.clock.wall()) - b["t_in"], 1)}

    def load_of(self, place: str) -> dict:
        return self.m.inventory.loads[self.basket(place)["type"]]

    def left(self, place: str) -> float:
        """Seconds until the basket has to be out (rule 13)."""
        b = self.basket(place)
        return b["t_in"] + self.load_of(place)["dip_max_s"] - self.clock.wall()

    def ready_in(self, place: str) -> float:
        """Seconds until the basket has had its full time, if the water stays hot, and has been lifted often enough."""
        rest = max(0.0, self.load_of(place)["dip_s"] + 1.0 - self.basket(place)["hot_s"])
        if not self.lifts_missing(place):
            return rest
        return max(rest, max(self.lift_due(place), 0.0) + (self.lifts_missing(place) - 1) * self.c["stroke_gap_s"] + 15.0)

    # The basket is lifted and lowered some times, so that hot water gets between the pasta and pasta that swims is turned.

    def lifts_needed(self, type_: str) -> int:
        return self.m.inventory.loads[type_].get("strokes", 0)

    def lifts_missing(self, place: str) -> int:
        b = self.basket(place)
        return max(0, self.lifts_needed(b["type"]) - b.get("lifts", 0))

    def lift_due(self, place: str) -> float:
        """Seconds until the next lift should be done; negative when it is late."""
        b = self.basket(place)
        every = min(self.b["strokes"]["every_s"], self.load_of(place)["dip_s"] / (self.lifts_needed(b["type"]) + 1))
        planned = b["t_in"] + (b.get("lifts", 0) + 1) * every
        return max(planned, b.get("lift_t", b["t_in"]) + self.c["stroke_gap_s"]) - self.clock.wall()

    def lifted(self, place: str) -> None:
        b = self.basket(place)
        self.m.store.put("bath:" + place, {**b, "lifts": b.get("lifts", 0) + 1, "lift_t": round(self.clock.wall(), 1)})

    def thermometer_alive(self, place: str) -> bool:
        """A cold basket cools the water a little, so the reading must have moved."""
        s = self.seen.get(place)
        return s is None or s[1] - s[0] >= self.c["must_move_c"]

    # --- every scan -----------------------------------------------------------------------------------

    def watch(self) -> StopFault | None:
        now = self.clock.now()
        dt, self.t = min(now - self.t, 5.0), now
        t, hot = self.temp, self.counts
        for p, b in self.baskets():
            b = dict(b)
            if t is not None:
                s = self.seen.get(p)
                self.seen[p] = [min(s[0], t), max(s[1], t)] if s else [t, t]
            if hot and "t_out" not in b:
                b["hot_s"] = round(b["hot_s"] + dt, 2)
            if t is not None:
                b["min_c"] = t if b.get("min_c") is None else min(b["min_c"], t)
                b["max_c"] = t if b.get("max_c") is None else max(b["max_c"], t)
            if now - self.saved.get(p, -1e9) > 5.0 or b["hot_s"] >= self.load_of(p)["dip_s"] > self.basket(p)["hot_s"]:
                self.saved[p] = now
                self.m.store.put("bath:" + p, b)
            else:
                self.m.store.data["bath:" + p] = b                 # in memory now, on the disk every 5 seconds
        if self.baskets():
            self.io.sensors["temps"].hurry(0.4)
        self._valve(now, dt)
        on = self.m.power.motors and self.enabled and self.level_ok
        self.io.set("bath_heat", on)
        if on and t is not None and t < self.c["start_c"]:
            self.heating_t = self.heating_t or now
            if self.temp is not None and now - self.mark[0] > 120.0:       # does it get warmer at all?
                self.rising, self.mark = self.temp - self.mark[1] >= 3.0, (now, self.temp)
        else:
            self.heating_t = None
        return None

    def _valve(self, now: float, dt: float) -> None:
        """Fresh water: a fixed time per basket, or up to the level switch when there is too little."""
        if not self.m.power.motors or self.m.mode not in ("ready", "recovering", "cleaning"):
            self.valve_t = None
            self.io.set("bath_water", False)
            return
        if self.too_high:
            if self.valve_for == "refill":
                self.owed_ml = 0.0                                    # there is water enough
            self.valve_t = None
            self.io.set("bath_water", False)
            return
        rate = self.c["refill_l_min"] * 1000.0 / 60.0
        if self.valve_t is None:
            stale = now - self.io.read_t["relay_c"] > 0.6
            if not self.level_ok and not self.no_water and not stale and self.io.since("bath_level") > 1.0:
                self.valve_t, self.valve_for = now, "level"
            elif self.owed_ml > 20 and self.level_ok and (self.temp or 0) >= self.c["start_c"] and not self.baskets():
                self.valve_t, self.valve_for, self.valve_ml = now, "refill", 0.0
            else:
                return
            self.io.set("bath_water", True)
            return
        if self.valve_for == "level":
            done = self.level_ok and self.io.since("bath_level") > 8.0           # a little above the switch
            if now - self.valve_t > self.c["level_max_s"]:
                self.no_water, done = True, True
        else:
            self.valve_ml += rate * dt
            done = self.valve_ml >= min(self.owed_ml, 600.0) or not self.level_ok
        if done:
            if self.valve_for == "refill":
                self.owed_ml = 0.0
            self.valve_t = None
        self.io.set("bath_water", not done)

    def off(self) -> None:
        self.valve_t = None
        self.no_water, self.enabled = False, True                     # after Start it is tried again
        self.io.set("bath_heat", False)
        self.io.set("bath_water", False)

    def trouble(self) -> tuple[str, dict] | None:
        """What the person should know while dishes wait for the bath."""
        if self.too_high:
            return "BATH_HIGH", {}
        if self.no_water or not self.level_ok:
            return ("BATH_NO_WATER", {}) if self.no_water else ("BATH_FILLING", {})
        if self.temp is None:
            return "BATH_SENSOR", {}
        if self.heating_t is not None:
            if self.clock.now() - self.heating_t > self.c["warm_up_max_min"] * 60 and not self.rising:
                return "BATH_COLD", {"temp": round(self.temp), "set": self.b["set_c"]}
            if not self.ready and self.temp < self.b["min_c"] - 1:
                return "BATH_WARMING", {"temp": round(self.temp), "minutes": max(1, round((self.c["start_c"] - self.temp) / 5.0))}
        return None
