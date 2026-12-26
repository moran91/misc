"""What is in the drum, as far as the machine can know it. Written to the journal BEFORE it changes (rule 9)."""


class Content:
    """state:  clean    washed, may take food
               food     a dish or part of one; `parts` says what went in
               water    a little water for the check of the infrared sensors (see lens.py)
               dirty    poured out, not washed yet
               unknown  only a person can tell

    `pending` names an action that has begun but not been confirmed. If the program finds one after a restart it
    knows that the amounts are uncertain, and which action to look into.
    """

    def __init__(self, store, clock):
        self.store, self.clock = store, clock

    @property
    def _d(self) -> dict:
        return self.store["drum"] or {"state": "unknown"}

    @property
    def state(self) -> str:
        return self._d["state"]

    @property
    def parts(self) -> dict:
        return self._d.get("in") or {}

    @property
    def grams(self) -> float:
        return sum(self.parts.values())

    @property
    def pending(self) -> dict | None:
        return self._d.get("pending")

    @property
    def dish(self):
        return self._d.get("dish")

    @property
    def certain(self) -> bool:
        return self.pending is None and self.state != "unknown"

    @property
    def since(self) -> float:
        return self._d.get("t", 0.0)

    def _put(self, **change) -> None:
        self.store.put("drum", {**self._d, **change, "t": round(self.clock.wall(), 1)})

    def begin(self, what: str, **info) -> None:
        """About to do `what`: extras, jug, basket, finish, pour, wash, or `unknown`."""
        change = {"pending": {"what": what, **info}}
        if what == "pour":
            change["pending"]["before"] = self.pending
        if what != "wash":
            change["state"] = "food"
        self._put(**change)

    def start_dish(self, dish) -> None:
        self._put(dish=dish, **{"in": {}})

    def add(self, parts: dict) -> None:
        now = dict(self.parts)
        for k, g in parts.items():
            now[k] = round(now.get(k, 0.0) + g, 1)
        self._put(state="food", pending=None, **{"in": now})

    def nothing_added(self) -> None:
        """The action that had begun did not bring anything into the drum."""
        self._put(state="food" if self.parts else "clean", pending=None)

    def not_poured(self) -> None:
        """Pouring was called off before anything ran out: everything is as it was."""
        self._put(pending=(self.pending or {}).get("before"))

    def poured(self) -> None:
        self._put(state="dirty", pending=None)

    def set_water(self, grams: float) -> None:
        self._put(state="water", pending=None, dish=None, **{"in": {"water": round(grams, 1)}})

    @property
    def heatable(self) -> bool:
        return self.state in ("food", "water")

    def set_dirty(self) -> None:
        self._put(state="dirty", pending=None)

    def set_clean(self) -> None:
        self.store.put("drum", {"state": "clean", "dish": None, "in": {}, "pending": None,
                                "t": round(self.clock.wall(), 1)})

    def set_unknown(self) -> None:
        self._put(state="unknown", pending=None)
