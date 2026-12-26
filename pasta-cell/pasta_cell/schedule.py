"""When should the loader do what? Pure calculation on forecasts, without hardware.

There is one loader, one jug, one drum and a few places in the water bath. The drum works on one dish while the next
one is prepared. Every dish needs the loader three times:
    dip     basket from the rack into the bath         at a moment this file chooses
    fill    extras and jug into the washed drum        when the drum is free
    serve   basket out of the bath, into the drum, then the finish cup       when the sauce is hot
The dip has to end when the sauce is hot: later costs time, much earlier spoils the pasta (rule 13).
"""


from .thermal import CP_FOOD, HeatModel


def best_start(now: float, earliest: float, due: float, seconds: float, busy) -> float:
    """When to begin a trip of `seconds` that should begin at `due` and must not begin before `earliest`.
    busy: [(from, to)] when the loader is needed elsewhere. Rather a little early than late: early costs nothing but
    a longer bath, late lets the drum wait."""
    t = due
    for s, e in sorted(busy, reverse=True):
        if t < e and t + seconds > s:
            t = s - seconds
    if t >= max(earliest, now):
        return t
    t = max(due, now)
    for s, e in sorted(busy):
        if t < e and t + seconds > s:
            t = e
    return t


def dip_window(need: float, way: float, trip: float, dip_s: float, dip_max_s: float, spare: float, reserve: float):
    """(earliest, due) start of the trip into the bath, for a basket that should be at the drum at `need`.
    way: seconds from lifting the basket to the drum; trip: from the rack into the water; spare: seconds the dip should
    be finished before it is needed; reserve: of the time between dip_s and dip_max_s that must remain for delays."""
    lift = need - way
    due = lift - dip_s - spare - trip
    slack = max(0.0, dip_max_s - dip_s - spare)
    earliest = due - max(0.0, slack - min(reserve, slack / 2))
    return earliest, due


class Forecast:
    """When will the sauce be hot, when will the drum be free? Worked out from the stage of the dish, the heat model and
    how long every piece of work usually takes on this machine (learned, journal "took:*")."""

    def __init__(self, line):
        self.line, self.m = line, line.m
        self.start = line.m.cfg.control["typical_s"]
        self._cache: dict = {}

    def typical(self, name: str) -> float:
        return self.m.store.get("took:" + name, self.start[name])

    def learn(self, name: str, seconds: float) -> None:
        if name in self.start:
            old = self.typical(name)
            self.m.store.put("took:" + name, round(old + 0.3 * (min(seconds, 2.0 * old) - old), 1))

    def heat_s(self, d) -> float:
        """Heating time of a sauce that is not in the drum yet."""
        key = ("heat", d.n)
        if key not in self._cache:
            twin = HeatModel(self.m.cooking.c, 55.0)
            for t in d.cups:
                if t == "extras":
                    twin.add(self.m.inventory.loads[d.recipe["extras"]]["net_g"], CP_FOOD, 6.0)
            twin.add(sum(d.recipe["jug_g"].values()), CP_FOOD, 12.0)
            watt = self.line.share(d) * self.m.cfg.control["cook_head"]["power_max_w"]
            self._cache[key] = twin.seconds_to(self.line.goal(d), watt) * 1.1 + 6.0 + d.recipe["cook"]["sauce_hold_s"]
        return self._cache[key]

    def fill_s(self, d) -> float:
        """From the washed drum until the sauce is in."""
        return (self.typical("extras") if d.recipe.get("extras") else 0.0) + self.typical("jug")

    def _model_left(self, d) -> float:
        """The heat model costs time to calculate: once per second is enough."""
        now = self.m.clock.now()
        t, left = self._cache.get("left", (-9.0, 0.0))
        if now - t > 1.0 or t < self.line.stage_t:
            t, left = now, self.m.cooking.seconds_left(self.line.goal(d), d.recipe["cook"]["sauce_hold_s"], self.line.share(d))
            self._cache["left"] = (t, left)
        return t + left - now

    def hot_at(self, d) -> float:
        """When the sauce of this dish will be hot enough and long enough hot; far away when nobody can say."""
        line, now = self.line, self.m.clock.now()
        if d is line.dish:
            if d.stage in ("COOK", "SERVE"):
                if line.sauce_hot:
                    return now
                if self.m.cooking.model.cap == 0:
                    return max(now, line.stage_t + 5.0) + self.heat_s(d)
                return now + max(1.0, self._model_left(d))
            return max(now + 5.0, line.stage_t + self.fill_s(d)) + 5.0 + self.heat_s(d)
        free = self.drum_free_at()
        if free is None or d.fault or d.parked:
            return now + 1e6
        ready = now if line.is_prepared(d) else now + 5.0 + self.m.jug.seconds_left(d)
        return max(free, ready) + self.fill_s(d) + 5.0 + self.heat_s(d)

    def drum_free_at(self) -> float | None:
        """When the washed drum stands ready for the next dish. None = it cannot be said."""
        line, now, m = self.line, self.m.clock.now(), self.m
        if m.wheel.waiting and now - m.wheel.window_since > line.c["waits"]["window_grace_s"]:
            return None                                              # nobody takes the bowl: do not begin anything
        d = line.dish
        if d is None:
            return now if m.wheel.bowls or m.wheel.bowl_ready else None
        t = self.typical
        serve, mix, pour, wash = t("serve"), d.recipe.get("cook", {}).get("mix_s", 35) + 8.0, t("pour"), t("wash") + 5.0
        since = line.stage_t
        if d.stage in ("FILL", "COOK"):
            return self.hot_at(d) + serve + mix + pour + wash
        if d.stage == "SERVE":
            return max(now + 2.0, since + serve) + mix + pour + wash
        if d.stage == "MIX":
            return max(now + 2.0, since + mix) + pour + wash
        if d.stage == "HOLD":
            return now + pour + wash if d.waited < 15.0 else None
        if d.stage in ("POUR", "DISCARD"):
            return max(now + 2.0, since + pour) + wash
        return max(now + 1.0, since + wash)

    def busy(self) -> list[tuple]:
        """When the drum side needs the loader."""
        line, now, out = self.line, self.m.clock.now(), []
        if line.dish and line.dish.stage in ("FILL", "COOK"):
            hot = self.hot_at(line.dish)
            out.append((hot - self.typical("lift") - 2.0, hot + self.typical("serve") + 8.0))
        elif line.dish and line.dish.stage in ("SERVE", "MIX"):
            end = line.stage_t + (self.typical("serve") + 8.0 if line.dish.stage == "SERVE" else 8.0)
            out.append((now, max(now, end)))
        nxt, free = line.next, self.drum_free_at()
        if nxt and free is not None and line.is_prepared(nxt) and not nxt.parked:
            out.append((max(now, free - 14.0), max(now, free) + self.fill_s(nxt) + 6.0))
        bath = self.m.bath
        for p, b in bath.baskets():
            end = now + bath.left(p)
            out.append((end - bath.c["lift_early_s"] - 6.0, end + 10.0))
        return out

    def dip_first(self, d) -> bool:
        """Sauce weighed, drum free, but the basket is not in the water yet (its cup has only just been loaded). Pasta that needs longer
        than the sauce goes first, then the loader fills the drum."""
        line, m = self.line, self.m
        return line.dish is None and d is line.next and line.is_prepared(d) and m.content.state == "clean" and line.wants_basket(d) \
            and m.bath.ready and m.bath.free_place() is not None and not m.store["held"] and self.drum_free_at() is not None \
            and self.heat_s(d) < m.inventory.loads[d.recipe["basket"]]["dip_s"]

    def time_to_dip(self, d) -> bool:
        """Should the basket of this dish go into the water now?"""
        bath = self.m.bath
        if not bath.ready or bath.free_place() is None:
            return False
        if self.dip_first(d):
            return True
        now, need = self.m.clock.now(), self.hot_at(d)
        if self.line.cheese_first(d):
            need += self.typical("serve") * 0.6                      # the cheese goes in before the pasta
        if need > now + 3600.0:
            return False
        load = self.m.inventory.loads[d.recipe["basket"]]
        trip = self.typical("dip")
        earliest, due = dip_window(need, self.typical("lift"), trip, load["dip_s"], load["dip_max_s"], bath.c["spare_s"],
                                   bath.c["reserve_s"])
        if d is self.line.dish and self.line.sauce_hot:
            return True
        return now >= best_start(now, earliest, due, trip, self.busy())
