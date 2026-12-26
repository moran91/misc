"""The stack of used baskets in the wet bay (place E).

No sensor sees it: the machine counts what it puts there, keeps the count in the journal (key "used") and has to believe
the person who says that the stack has been taken out. So the loader goes down slowly there, and when it meets something
the count is not trusted any more.
"""

from .errors import StopFault


class UsedBaskets:
    def __init__(self, m):
        self.m = m
        self.c = m.cfg.machine["used_baskets"]
        self.max = self.c["max"]

    @property
    def d(self) -> dict:
        return self.m.store["used"] or {"n": 0, "steps": 0}

    @property
    def n(self) -> int:
        return self.d["n"]

    @property
    def steps(self) -> int:
        """Height of the stack in steps of one empty basket."""
        return self.max if self.d.get("blocked") else self.d["steps"]

    @property
    def z(self) -> float:
        """Tool height for the next basket."""
        return float(self.c["first_z"] + self.steps * self.c["step_mm"])

    def room(self, more: int = 1) -> bool:
        return self.steps + more <= self.max

    def with_one_more(self, full: bool) -> dict:
        """The journal entry when another basket stands there. full: with its pasta in it, so the next one stands higher."""
        d = self.d
        return {**d, "n": d["n"] + 1, "steps": d["steps"] + (self.c["full_counts"] if full else 1),
                "food": d.get("food", 0) + bool(full)}

    def blocked(self) -> StopFault:
        """The loader has met something where nothing should be."""
        self.m.store.put("used", {**self.d, "blocked": True})
        return StopFault("USED_BASKETS_BLOCKED", n=self.n)

    def taken_out(self) -> None:
        self.m.store.put("used", None)
        for code in ("USED_BASKETS_SOON", "USED_BASKETS_FULL", "HOT_BASKET"):
            self.m.notes.clear(code)

    def trouble(self, needed: int) -> tuple[str, dict] | None:
        """needed: places for the baskets that are under way and for one more dish."""
        info = {"n": self.n, "max": self.max}
        if not self.room(needed):
            return "USED_BASKETS_FULL", info
        if self.steps >= self.c["ask_at"]:
            return "USED_BASKETS_SOON", {**info, "left": self.max - self.steps}
        return None
