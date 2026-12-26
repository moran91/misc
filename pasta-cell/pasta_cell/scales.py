"""Weighing: wait until a scale has settled and return the mean of a few readings."""

from .errors import StopFault
from .kernel import TICK

LABEL = {"wrist": "loader scale", "bowl": "bowl scale", "jug": "jug scale"}


class Scales:
    N = 4

    FLAT_G = {"wrist": 0.3, "bowl": 0.3, "jug": 0.05}        # a live scale moves by more than this while something moves on it

    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.before = dict.fromkeys(LABEL)         # end of the last weighing

    def _dead(self, name: str, moved_t: float) -> bool:
        """Something has moved since the last weighing, but the reading has not changed at all?"""
        t0, self.before[name] = self.before[name], self.clock.now()
        if t0 is None or moved_t < t0 + 1.0:
            return False
        v = [w.grams for t, w in self.io.sensors[name].history if t > t0]
        return len(v) >= 8 and max(v) - min(v) < self.FLAT_G[name]

    async def steady(self, name: str, since: float = -1e9, spread: float = 2.0, timeout: float = 8.0) -> float:
        """since: moment at which the thing on the scale stopped moving."""
        s = self.io.sensors[name]
        seen = s.t
        vals: list[float] = []
        end = self.clock.now() + timeout
        while True:
            s.hurry(0.5)
            await TICK
            if s.t > seen:
                seen = s.t
                w = s.value
                if not w.ok:
                    raise StopFault("SCALE_BROKEN", scale=LABEL[name])
                if seen - since < 0.35 or not w.stable:
                    vals.clear()
                else:
                    vals = (vals + [w.grams])[-self.N:]
                    if len(vals) == self.N and max(vals) - min(vals) <= spread:
                        if self._dead(name, {"wrist": self.m.loader, "bowl": self.m.wheel, "jug": self.m.jug}[name].moved_t):
                            raise StopFault("SCALE_BROKEN", scale=LABEL[name])
                        return sum(vals) / self.N
            if self.clock.now() > end:
                raise StopFault("SCALE_RESTLESS", scale=LABEL[name])
