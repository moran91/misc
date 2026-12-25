"""Simulated time that only moves when the program waits or uses a bus: as fast as the computer can,
and every run with the same seed is identical."""

from ..clock import Clock

WALL_START = 1_767_600_000.0        # an arbitrary Monday morning


class VirtualClock(Clock):
    def __init__(self, world=None, wall_start: float = WALL_START):
        self.t = 0.0
        self.world = world
        self.wall_start = wall_start
        self.wall_shift = 0.0        # fault injection: the controller's own clock is wrong

    def now(self) -> float:
        return self.t

    def wall(self) -> float:
        return self.wall_start + self.t + self.wall_shift

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            self.advance_to(self.t + seconds)

    def advance_to(self, t: float) -> None:
        if t > self.t:
            self.t = t
            if self.world is not None:
                self.world.advance_to(t)
