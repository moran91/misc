"""The two motor-driven half lids over the cup rack (rule 12), and the clock of rule 8 for open lids.

What the rest of the program does is say what it wants: `ask("left", "open")`. The motors are run from `watch()`, once per
scan, and only while the loader is high enough or beside that half; so a lid can open or close while other work goes on.
"""

from .errors import StopFault
from .kernel import TICK

NAME = {"left": "left", "right": "right", "open": "open", "closed": "close"}


class Lids:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        c = m.cfg.machine["lids"]
        self.halves = [n for n, v in c.items() if isinstance(v, dict)]
        self.safe_z, self.timeout, self.max_open = c["safe_z"], c["move_timeout_s"], \
            c["max_open_s"] - 2.0                     # the switches see the beginning and the end of the opening a little late
        self.switch_s = m.cfg.control["lids"]["switch_s"]
        self.want = dict.fromkeys(self.halves, "closed")
        self.run_s = dict.fromkeys(self.halves, 0.0)           # how long the motor has been running for this move
        self.tries = dict.fromkeys(self.halves, 0)
        self.pause = dict.fromkeys(self.halves, -1e9)          # no motor before this time
        self.both_t = dict.fromkeys(self.halves, None)
        self.t = m.clock.now()

    def half_of(self, slot: str) -> str:
        return self.m.loader.geo.places[slot].lid

    def is_open(self, half: str) -> bool:
        """Confirmed: one switch says open, the other one does not say closed."""
        return self.io.get(f"lid_{half}_is_open") and not self.io.get(f"lid_{half}_is_closed")

    def is_closed(self, half: str) -> bool:
        return self.io.get(f"lid_{half}_is_closed") and not self.io.get(f"lid_{half}_is_open")

    def contradicts(self, half: str) -> bool:
        """Open and closed at the same time: one of the two switches lies."""
        return self.io.get(f"lid_{half}_is_open") and self.io.get(f"lid_{half}_is_closed")

    def ask(self, half: str, state: str) -> None:
        if self.want[half] != state:
            self.want[half] = state
            self._relays(half, None)
            self.run_s[half], self.tries[half], self.pause[half] = 0.0, 0, self.clock.now() + 0.15

    def close_all(self) -> None:
        for h in self.halves:
            self.ask(h, "closed")

    async def opened(self, half: str) -> None:
        """Wait until the loader may go down. `watch` reports a lid that does not move."""
        self.ask(half, "open")
        while not self.is_open(half):
            await TICK

    async def all_closed(self) -> None:
        self.close_all()
        while not all(self.is_closed(h) for h in self.halves):
            await TICK

    def may_move(self, half: str) -> bool:
        """Rule 12: the tool is above safe_z and stays there, or it is beside this half and stays there."""
        lo = self.m.loader
        z, x = lo.z, lo.x
        if z.known and z.fresh and z.pos is not None and z.world > self.safe_z + 2:
            if not (z.busy and z.target is not None and z.target + z.world_offset < self.safe_z + 2):
                return True
        if not (x.known and x.fresh and x.pos is not None):
            return False
        there = x.target + x.world_offset if x.busy and x.target is not None else x.world
        return lo.geo.clear_of(half, x.world) and lo.geo.clear_of(half, there)

    def _relays(self, half: str, way: str | None) -> None:
        self.io.set(f"lid_{half}_open", way == "open")
        self.io.set(f"lid_{half}_close", way == "closed")

    def off(self) -> None:
        for h in self.halves:
            self._relays(h, None)
            self.run_s[h], self.tries[h] = 0.0, 0

    def watch(self) -> StopFault | None:
        """Every scan: switches plausible? lids where they should be? open for too long?"""
        now = self.clock.now()
        dt, self.t = now - self.t, now
        fault = None
        for h in self.halves:
            self._open_clock(h)
            if self.contradicts(h):
                self.both_t[h] = self.both_t[h] or now
                self._relays(h, None)
                if now - self.both_t[h] > self.switch_s:
                    fault = StopFault("LID_SWITCHES", side=NAME[h])
                continue
            self.both_t[h] = None
            if not self.m.power.motors:
                self._relays(h, None)
                continue
            there = self.is_open(h) if self.want[h] == "open" else self.is_closed(h)
            if there or now < self.pause[h] or not self.may_move(h):
                self._relays(h, None)
                if there:
                    self.run_s[h], self.tries[h] = 0.0, 0
                continue
            self._relays(h, self.want[h])
            self.run_s[h] += dt
            if self.run_s[h] > self.timeout:
                self._relays(h, None)
                self.run_s[h], self.tries[h], self.pause[h] = 0.0, self.tries[h] + 1, now + 0.6
                if self.tries[h] > 1:
                    fault = StopFault("LID_STUCK", side=NAME[h], to=NAME[self.want[h]])
                else:
                    self.m.log(f"{h} lid does not {NAME[self.want[h]]}, second try")
        return fault

    # --- rule 8: a lid that is open for more than max_open_s ----------------------------------------------

    def _open_clock(self, half: str) -> None:
        """The time runs by wall clock and through a restart. Not closed for certain = open."""
        store, wall = self.m.store, self.clock.wall()
        since = store["lid:" + half]
        if self.is_closed(half):
            if since is not None:
                store.update({"lid:" + half: None, "opened:" + half: round(self.open_total(half) + 0.5, 1)})     # half a second between the switch and the look at it
            return
        if since is None:
            store.put("lid:" + half, round(wall, 1))
        elif wall - since > self.max_open:
            self.m.inventory.stood_open(half, since + self.max_open)

    def open_total(self, half: str) -> float:
        """Seconds this half has been open altogether since the machine was built, up to now."""
        return self.m.store.get("opened:" + half, 0.0) + max(0.0, self.open_for(half))

    def open_for(self, half: str) -> float:
        since = self.m.store["lid:" + half]
        return 0.0 if since is None else self.clock.wall() - since
