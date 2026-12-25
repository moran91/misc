"""One dish on its way through the machine: its state and its food-safety record."""

import time as _time

from .errors import StopFault

# The state machine. Every change goes through Dish.enter(), which refuses anything that is not listed here
# and writes the new stage to the journal before the first action of that stage.
NEXT = {
    "NEW":        ("FETCH_KIT",),
    "FETCH_KIT":  ("TIP_KIT", "DROPPED"),                       # DROPPED: nothing has touched the drum
    "TIP_KIT":    ("COOK", "MIX", "DISCARD", "DROPPED"),
    "COOK":       ("COOK", "TIP_FINISH", "MIX", "DISCARD"),
    "TIP_FINISH": ("TIP_FINISH", "MIX", "COOK", "DISCARD"),
    "MIX":        ("MIX", "HOLD", "POUR", "DISCARD"),
    "HOLD":       ("HOLD", "COOK", "MIX", "POUR", "DISCARD"),
    "POUR":       ("WASH", "HOLD", "DISCARD"),                  # HOLD: a hand came in before anything had run out
    "DISCARD":    ("DISCARD", "WASH"),
    "WASH":       ("WASH", "DONE"),
    "DONE":       (),
    "DROPPED":    (),
}
RESUMABLE = ("COOK", "TIP_FINISH", "MIX", "HOLD")
LABEL = {"FETCH_KIT": "fetching the cup", "TIP_KIT": "filling the drum", "COOK": "cooking",
         "TIP_FINISH": "adding the cheese", "MIX": "mixing", "HOLD": "keeping warm", "POUR": "filling the bowl",
         "DISCARD": "throwing the dish away", "WASH": "washing the drum", "NEW": "starting", "DONE": "done",
         "DROPPED": "put back"}


class Dish:
    def __init__(self, m, record: dict):
        self.m = m
        self.r = record
        self.waited = 0.0                       # seconds it has been kept warm so far, over all attempts to pour
        self.recipe = m.cfg.recipes["dishes"].get(record["dish"], {})

    @classmethod
    def new(cls, m, order: dict) -> "Dish":
        n = m.store.get("last_dish", 0) + 1
        m.store.put("last_dish", n)
        recipe = m.cfg.recipes["dishes"][order["dish"]]
        return cls(m, {"n": n, "order": order["id"], "ref": order.get("ref"), "dish": order["dish"],
                       "label": recipe["label"], "allergens": recipe.get("allergens", []),
                       "started": m.clock.wall(), "stage": "NEW"})

    @property
    def n(self) -> int:
        return self.r["n"]

    @property
    def stage(self) -> str:
        return self.r["stage"]

    @property
    def total_g(self) -> float:
        """What the recipe adds up to."""
        kits, fins = self.m.cfg.recipes["kits"], self.m.cfg.recipes["finishes"]
        r = self.recipe
        return kits[r["kit"]]["net_g"] + (fins[r["finish"]]["net_g"] if r.get("finish") else 0) \
            + sum((r.get("doses_g") or {}).values()) + sum((r.get("after_heat_g") or {}).values())

    def save(self) -> None:
        """Only the dish that owns the drum is kept in the journal; one that waits in the tool can start afresh."""
        if self.m.store["dish"] is None or self.m.store["dish"]["n"] == self.n:
            self.m.store.put("dish", self.r)

    def own_drum(self) -> None:
        self.m.store.put("dish", self.r)

    def enter(self, stage: str) -> None:
        if stage not in NEXT[self.stage]:
            raise StopFault("INTERLOCK", why=f"dish step {self.stage} -> {stage} is not allowed")
        self.r["stage"] = stage
        if self.m.on_stage:
            self.m.on_stage(self, stage)
        if self.m.store["dish"] and self.m.store["dish"]["n"] == self.n:
            self.m.store.put("dish", self.r)
        self.m.log(f"dish {self.n}: {LABEL[stage]}", quiet=True)

    def step(self, name: str):
        """Notes start and end of one piece of work, for the timeline."""
        return self.m.step(name, self.n)

    # --- the record (rule 10) -------------------------------------------------------------------------

    def close(self, washed: bool = True) -> None:
        """Write the food-safety record and forget the dish."""
        m, r = self.m, self.r
        if r.get("closed"):
            return
        r["closed"] = True
        now = m.clock.wall()
        r["ended"] = now
        r["washed"] = washed
        for k, v in (("result", "lost"), ("kit", None), ("temp_max_c", None)):
            r.setdefault(k, v)
        rec = {k: v for k, v in r.items() if k not in ("closed", "stage")}
        for k in ("started", "ended", "poured"):
            if rec.get(k):
                rec[k] = _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(rec[k]))
        rec["seconds"] = round(now - r["started"])
        m.records.append(_time.strftime("%Y-%m", _time.localtime(now)), rec)
        m.last_dishes = (m.last_dishes + [dict(r)])[-20:]
        if m.store["dish"] and m.store["dish"]["n"] == self.n:
            m.store.put("dish", None)
