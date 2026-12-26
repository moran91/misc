"""The clear flap in front of the bowl window, with a guard-locking switch (rule 6).

A spring locks it, the relay flap_unlock pulls the bolt back. The input flap_locked says "closed AND locked"; whenever it is
off, the hardware takes the drive power away from wheel and trough. So the program unlocks only while both stand still and
nothing is due, and whoever wants to move one of them calls lock() first.

flap_closed is a second contact of the same switch: without it nobody could tell an unlocked flap from an open one, and the
green light would stay on for a bowl that has been taken long ago."""

from .errors import CommandError, StopFault
from .kernel import TICK


class Flap:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.c = m.cfg.control["flap"]
        now = m.clock.now()
        self.opened = False                 # somebody has opened it since it was last locked
        self.opened_t = self.beep_t = now
        self.promised = False               # stopped: a person will throw away whatever stands behind it
        self.asked_t = self.busy_t = now    # when somebody last wanted it locked; when wheel or trough last moved
        self.off_t = now                    # when the unlock relay was last switched off
        self.odd_t: dict[str, float | None] = {}

    @property
    def locked(self) -> bool:
        """Wheel and trough have power, as far as anybody can tell. The input alone is not enough: its contact may stick."""
        return self.io.get("flap_locked") and not self.io.on("flap_unlock") and self.clock.now() - self.off_t > self.c["bolt_in_s"] \
            and self._fresh("flap_closed") is not False

    @property
    def state(self) -> str:
        """For the screen and the light."""
        if self.opened:
            return "open"
        return "unlocked" if self.io.on("flap_unlock") and not self.io.get("flap_locked") else "locked"

    def _fresh(self, name: str) -> bool | None:
        """The input, or None while its module does not answer."""
        module = self.io.in_wire[name][0]
        return self.io.val[name] if self.clock.now() - self.io.read_t[module] < 0.5 else None

    def _lasts(self, what: str, is_so: bool, seconds: float) -> bool:
        now = self.clock.now()
        if not is_so:
            self.odd_t[what] = None
            return False
        if self.odd_t.get(what) is None:
            self.odd_t[what] = now
        return now - self.odd_t[what] > seconds

    async def lock(self, drum: bool = False) -> None:
        """Before wheel or trough moves: bolt in, and wait until the switch confirms it. Waits as long as somebody has the
        flap open; the limits of the work behind it decide what is lost meanwhile.

        drum: also wait until the drum has finished a tilt. By plan it stands still when the trough goes, but after a wait for
        the window the two may meet; the guard would then refuse the move and stop the machine."""
        self.promised = False
        end = self.clock.now() + 20.0
        while True:
            now = self.asked_t = self.clock.now()
            if self.io.on("flap_unlock"):
                self._unlock(False)
            elif not self.locked:
                end = now + 20.0
            elif self.io.since("flap_locked") > self.c["clear_s"] and (not drum or self.m.guard.drum_shut() or now > end):
                return
            await TICK

    def _unlock(self, on: bool) -> None:
        if on != self.io.on("flap_unlock"):
            if not on:
                self.off_t = self.clock.now()
            self.io.set("flap_unlock", on)

    # --- every scan -----------------------------------------------------------------------------------

    def scan(self) -> StopFault | None:
        m, w, now = self.m, self.m.wheel, self.clock.now()
        if w.busy or m.trough.moving:
            self.busy_t = now
        closed = self._fresh("flap_closed")
        if closed is False:
            if not self.opened:
                self.opened, self.opened_t = True, now
            self._somebody_was_there()
        elif self.locked:
            self.opened = False
        self._unlock(self._may_unlock(now))
        self._remind(now)
        return self._broken(now, closed)

    def _somebody_was_there(self) -> None:
        w = self.m.wheel
        if w.shown is not None:
            w.doubt.add(w.shown)
        else:                                                    # opened while the wheel was turning: any dish may be gone
            w.doubt.update(i for i in range(w.n) if w.pocket(i)["s"] in ("dish", "waste"))

    def _may_unlock(self, now: float) -> bool:
        m, w, still = self.m, self.m.wheel, self.c["still_s"]
        if self.opened or m.mode in ("recovering", "manual") or min(now - self.asked_t, now - self.busy_t) < still:
            return False
        if m.mode == "stopped" and self.promised:
            return True
        if not m.wheel_lock.free() or w.shown is None:
            return False
        if m.mode == "ready" and (w.doubt or m.trough.place != "wash"):
            return False                                         # one of them moves at once
        p = w.pocket(w.shown)
        if m.window_state == "ready":
            return True
        if m.window_state == "do_not_serve":                     # only when staff have said that they throw it away
            return bool(p.get("confirmed"))
        # An empty place: open it for a new bowl, but not while a dish needs the weighed bowl at the pour point. Without
        # drive power the wheel forgets where it stands, and that bowl would have to be weighed again.
        return m.mode == "ready" and p["s"] in ("none", "double") and (m.line.dish is None or m.line.need_bowl)

    def _remind(self, now: float) -> None:
        n, needed = self.m.notes, now - self.asked_t < 1.0
        if self.opened and now - self.opened_t > (self.c["remind_needed_s"] if needed else self.c["remind_s"]):
            n.show("WINDOW_OPEN")
            if now - self.beep_t > 10.0:
                self.beep_t = now
                self.m.beep(2)
        else:
            n.clear("WINDOW_OPEN")

    def _broken(self, now: float, closed: bool | None) -> StopFault | None:
        locked = self._fresh("flap_locked")
        if self._lasts("lies", locked is True and closed is False, 1.0):
            return StopFault("FLAP_SWITCHES")
        if self._lasts("stuck", locked is True and closed is not False and self.io.on("flap_unlock"), self.c["bolt_s"]):
            return StopFault("FLAP_STUCK")
        if self._lasts("loose", locked is False and closed is True and not self.io.on("flap_unlock"), 2 * self.c["bolt_s"]):
            return StopFault("FLAP_NOT_LOCKED")
        return None

    # --- the button on the screen ---------------------------------------------------------------------

    def confirm_waste(self) -> str:
        w = self.m.wheel
        if self.m.mode == "stopped" and self.m.window_state != "ready":
            self.promised = True                                 # perhaps nobody knows what stands there: the wheel is stuck
            return "The window opens"
        if self.m.window_state != "do_not_serve":
            raise CommandError("There is no such bowl in the window.")
        p = w.pocket(w.shown)
        w.set_pocket(w.shown, "waste", **{k: v for k, v in p.items() if k not in ("s", "t")} | {"confirmed": True})
        self.m.log(f"staff will throw the bowl away ({p.get('why')})")
        return "The window opens"
