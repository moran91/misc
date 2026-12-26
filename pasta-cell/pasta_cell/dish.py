"""One dish on its way through the machine: its state and its food-safety record."""

import time as _time

from .errors import StopFault

# The state machine. Every change goes through Dish.enter(), which refuses anything that is not listed here
# and writes the new stage to the journal before the first action of that stage.
NEXT = {
    "NEW":     ("PREPARE",),
    "PREPARE": ("FILL", "DROPPED"),                       # jug and basket; nothing has touched the drum
    "FILL":    ("FILL", "COOK", "DISCARD", "DROPPED"),    # extras and sauce into the drum
    "COOK":    ("COOK", "SERVE", "DISCARD"),
    "SERVE":   ("SERVE", "COOK", "MIX", "DISCARD"),       # pasta and cheese into the drum
    "MIX":     ("MIX", "HOLD", "POUR", "SERVE", "DISCARD"),
    "HOLD":    ("HOLD", "MIX", "POUR", "SERVE", "DISCARD"),
    "POUR":    ("WASH", "HOLD", "DISCARD"),               # HOLD: the window was opened before anything had run out
    "DISCARD": ("DISCARD", "WASH"),
    "WASH":    ("WASH", "DONE"),
    "DONE":    (),
    "DROPPED": (),
}
RESUMABLE = ("FILL", "COOK", "SERVE", "MIX", "HOLD")
LABEL = {"NEW": "starting", "PREPARE": "weighing the sauce, heating the pasta", "FILL": "filling the drum",
         "COOK": "heating the sauce", "SERVE": "adding pasta and cheese", "MIX": "mixing", "HOLD": "keeping warm",
         "POUR": "filling the bowl", "DISCARD": "throwing the dish away", "WASH": "washing the drum", "DONE": "done",
         "DROPPED": "put back"}
PARTS = ("extras", "jug", "basket", "finish")             # in the order in which they go into the drum


class Dish:
    def __init__(self, m, record: dict):
        self.m = m
        self.r = record
        self.waited = 0.0                       # seconds it has been kept warm so far, over all attempts to pour
        self.recipe = m.cfg.recipes["dishes"].get(record["dish"], {})
        self.fault = None                       # DishFault found while preparing; the sauce has to be thrown away
        self.serving = False                    # the loader is on its way to the basket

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
    def parked(self) -> bool:
        """Only its sauce is weighed so far: its cups are still missing, or the counter is to be loaded first."""
        return bool(self.r.get("parked"))

    @property
    def cups(self) -> dict:
        """part -> load type of everything that comes out of the rack."""
        return {p: self.recipe[p] for p in ("extras", "basket", "finish") if self.recipe.get(p)}

    # The journal knows two dishes: "dish" owns the drum, "next" is being prepared.
    def save(self) -> None:
        for key in ("dish", "next"):
            d = self.m.store[key]
            if d is not None and d["n"] == self.n:
                self.m.store.put(key, self.r)

    def prepare(self) -> None:
        self.m.store.put("next", self.r)

    def own_drum(self) -> None:
        nxt = self.m.store["next"]
        change = {"dish": self.r}
        if nxt is not None and nxt["n"] == self.n:
            change["next"] = None
        self.m.store.update(change)

    def forget(self) -> None:
        for key in ("dish", "next"):
            d = self.m.store[key]
            if d is not None and d["n"] == self.n:
                self.m.store.put(key, None)

    def enter(self, stage: str) -> None:
        if stage not in NEXT[self.stage]:
            raise StopFault("INTERLOCK", why=f"dish step {self.stage} -> {stage} is not allowed")
        self.r["stage"] = stage
        if self.m.on_stage:
            self.m.on_stage(self, stage)
        self.save()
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
        for k, v in (("result", "lost"), ("basket", None), ("jug", None), ("temp_max_c", None)):
            r.setdefault(k, v)
        rec = {k: v for k, v in r.items() if k not in ("closed", "stage", "slots", "parked")}
        for k in ("started", "ended", "poured"):
            if rec.get(k):
                rec[k] = _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(rec[k]))
        rec["seconds"] = round(now - r["started"])
        m.records.append(_time.strftime("%Y-%m", _time.localtime(now)), rec)
        m.last_dishes = (m.last_dishes + [dict(r)])[-20:]
        self.forget()
