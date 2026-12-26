"""The wash trough: under the funnel (wash) or parked beside it (park). Moved by a 24 V actuator with two relays."""

from .errors import StopFault
from .kernel import TICK, sleep

NAME = {"wash": "under the funnel", "park": "parked"}


class Trough:
    def __init__(self, m):
        self.m, self.io, self.clock = m, m.io, m.clock
        self.timeout = m.cfg.machine["trough"]["timeout_s"]
        self.moving = False

    @property
    def place(self) -> str | None:
        w, p = self.io.get("trough_at_wash"), self.io.get("trough_at_park")
        return "wash" if w and not p else "park" if p and not w else None

    def off(self) -> None:
        self.moving = False
        self.io.set("to_wash", False)
        self.io.set("to_park", False)

    async def move(self, to: str) -> None:
        """Locks the flap of the bowl window first, waits while it is open and carries on afterwards (rule 6)."""
        tries = 0
        while self.place != to:
            await self.m.flap.lock(drum=True)
            result = await self._run(to, self.timeout)
            if result == "timeout":
                tries += 1
                if self.io.get("trough_at_wash") and self.io.get("trough_at_park"):
                    raise StopFault("TROUGH_SWITCHES")
                if tries > 1:
                    raise StopFault("TROUGH_STUCK", to=NAME[to])
                self.m.log(f"trough does not arrive ({to}), second try")
                await self.m.flap.lock(drum=True)
                await self._run("park" if to == "wash" else "wash", 1.0)
                await sleep(self.clock, 0.5)

    async def _run(self, to: str, limit: float) -> str:
        self.m.guard.trough()
        end = self.clock.now() + limit
        try:
            self.moving = True
            self.io.set("to_park" if to == "wash" else "to_wash", False)
            self.io.set("to_" + to, True)
            while True:
                await TICK
                if not self.m.flap.locked:
                    return "flap"
                if self.place == to:
                    return "there"
                if self.clock.now() > end:
                    return "timeout"
        finally:
            self.off()
