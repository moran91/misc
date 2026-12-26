"""The order queue. Orders survive a power cut."""

from .errors import CommandError

OPEN = ("waiting", "making")


class Orders:
    KEEP = 60

    def __init__(self, m):
        self.m, self.store, self.clock = m, m.store, m.clock
        self.max = m.cfg.control["order"]["max_queue"]
        self.max_tries = 1 + m.cfg.control["order"]["max_remakes"]
        self.max_passed = m.cfg.control["order"]["max_passed"]

    def get(self, id_) -> dict | None:
        return self.store[f"order:{id_}"]

    def _put(self, o: dict, **change) -> dict:
        o = {**o, **change}
        self.store.put(f"order:{o['id']}", o)
        return o

    def all(self) -> list[dict]:
        return sorted(self.store.group("order").values(), key=lambda o: o["id"])

    def add(self, dish: str, ref: str | None = None) -> dict:
        """The same `ref` twice gives the same order: a till may safely send again when it got no answer."""
        if dish not in self.m.cfg.recipes["dishes"]:
            raise CommandError("There is no such dish.")
        if ref is not None:
            ref = str(ref)[:60]
            for o in self.all():
                if o.get("ref") == ref:
                    if o["dish"] != dish:
                        raise CommandError("This order number was already used for another dish.")
                    return o
        if sum(o["s"] in OPEN for o in self.all()) >= self.max:
            raise CommandError("The queue is full.")
        n = self.store.get("last_order", 0) + 1
        o = {"id": n, "dish": dish, "ref": ref, "s": "waiting", "t": round(self.clock.wall(), 1), "tries": 0}
        self.store.update({"last_order": n, f"order:{n}": o})
        self._tidy()
        return o

    def cancel(self, id_) -> dict:
        o = self.get(id_)
        if not o:
            raise CommandError("There is no such order.")
        if not self.can_cancel(o):
            raise CommandError("This order can no longer be cancelled.")
        return self._put(o, s="cancelled")

    def can_cancel(self, o: dict) -> bool:
        """Also while its sauce waits in the jug for cups that are missing: the sauce is thrown away then."""
        nxt = self.store["next"] or {}
        return o["s"] == "waiting" or o["s"] == "making" and nxt.get("order") == o["id"] and bool(nxt.get("parked"))

    def set(self, id_, state: str, **more) -> None:
        o = self.get(id_)
        if o:
            self._put(o, s=state, **more)

    def lost(self, id_, why: str) -> bool:
        """The dish for this order failed. Make it again, or give up. Returns True when it will be made again."""
        o = self.get(id_)
        if not o or o["s"] not in OPEN:
            return False
        if why == "CUPS_LATE":                                   # not the fault of the machine; and no sauce any more before its cups are there
            self._put(o, s="waiting", why=why, late=True, tries=max(0, o["tries"] - 1))
            return True
        if o["tries"] >= self.max_tries:
            self._put(o, s="failed", why=why)
            return False
        self._put(o, s="waiting", why=why)
        return True

    def next(self, taken=(), now=False) -> dict | None:
        """The oldest waiting order for which everything is there. taken: slots that other dishes will use. now: it is to begin
        while these other dishes are still under way."""
        for o in self.all():
            if o["s"] == "waiting" and not self.m.inventory.missing(o["dish"], taken, now):
                return o
        return None

    def turn(self, taken=(), now=False, jug_fits=lambda dish: True) -> tuple[dict | None, bool]:
        """Whose turn is it, and are all its cups there? The oldest order comes first. When cups for it are missing, or a clean jug, one
        that has everything may go ahead of it, but not more than `max_passed` times. An order that lacks a sauce, or whose cups did
        not come while its sauce was waiting, holds up nobody."""
        first, inv = None, self.m.inventory
        for o in self.waiting():
            if inv.dry(o["dish"]):
                continue
            complete = not inv.plan(o["dish"], taken, now)[1]
            if complete and jug_fits(o["dish"]):
                return o, True
            if o.get("late") and not complete:
                continue
            first = first or (o, complete)
            if o.get("passed", 0) >= self.max_passed:
                break
        return first or (None, False)

    def goes_ahead(self, order: dict) -> None:
        """This order is begun now: note it for all older ones that would have been first."""
        for o in self.waiting():
            if o["id"] < order["id"] and not o.get("late") and not self.m.inventory.dry(o["dish"]):
                self._put(o, passed=o.get("passed", 0) + 1)

    def waiting(self) -> list[dict]:
        return [o for o in self.all() if o["s"] == "waiting"]

    def _tidy(self) -> None:
        done = [o for o in self.all() if o["s"] not in OPEN and o["s"] != "ready"]
        if len(done) > self.KEEP:
            self.store.update({f"order:{o['id']}": None for o in done[:-self.KEEP]})
