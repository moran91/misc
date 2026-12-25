"""Time source.

Every wait and every time stamp in the program goes through a Clock object, never through the `time`
module directly. That is what lets the very same program run on the machine (RealClock), in the
clickable simulation (ScaledClock) and in the tests (VirtualClock in pasta_cell.sim).
"""

import time


class Clock:
    def now(self) -> float:
        """Seconds since some fixed moment; never jumps. Use for every duration."""
        raise NotImplementedError

    def wall(self) -> float:
        """Unix time. Use only for records and for the age of cups (must survive a restart)."""
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:
        raise NotImplementedError


class RealClock(Clock):
    def now(self) -> float:
        return time.monotonic()

    def wall(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


class ScaledClock(Clock):
    """Runs `scale` times faster than real time.

    Two processes (controller and simulator) that are started with the same `epoch` agree on the time.
    `epoch` is (monotonic, wall) of the moment at which simulated time 0 was.
    """

    def __init__(self, scale: float = 1.0, epoch: tuple[float, float] | None = None):
        self.scale = float(scale)
        self.epoch = epoch or (time.monotonic(), time.time())

    def now(self) -> float:
        return (time.monotonic() - self.epoch[0]) * self.scale

    def wall(self) -> float:
        return self.epoch[1] + self.now()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds / self.scale)
