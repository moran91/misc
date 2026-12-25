"""A very small cooperative scheduler, built like the scan cycle of a PLC.

There is exactly one control thread. Every scan it
    1. reads the inputs,
    2. runs the supervisor (interlocks and safety),
    3. lets the running activity continue until its next `await`,
    4. repeats outputs that have to be repeated.
Activities are plain coroutines. They run side by side with `gather`, but never at the same instant,
so there are no locks and every run in the simulation is exactly repeatable.
"""


class _Tick:
    """`await TICK` gives control back until the next scan."""

    def __await__(self):
        yield


TICK = _Tick()


async def sleep(clock, seconds: float):
    end = clock.now() + seconds
    while clock.now() < end:
        await TICK


async def until(clock, condition, timeout: float) -> bool:
    """Wait for condition(). Returns False when the time is over. There is no wait without a limit."""
    end = clock.now() + timeout
    while True:
        if condition():
            return True
        if clock.now() >= end:
            return False
        await TICK


def _close(coros):
    for c in coros:
        try:
            c.close()
        except RuntimeError:
            pass


async def gather(*coros):
    """Run activities side by side and return their results in order.

    If one of them fails the others are cancelled at their current `await` (their `finally` blocks run),
    then the error goes on to the caller.
    """
    results = [None] * len(coros)
    live = dict(enumerate(coros))
    try:
        while live:
            for i, c in list(live.items()):
                try:
                    c.send(None)
                except StopIteration as stop:
                    results[i] = stop.value
                    del live[i]
                except BaseException:
                    del live[i]
                    raise
            if live:
                await TICK
    except BaseException:
        _close(live.values())
        raise
    return results


async def first(*coros):
    """Run activities side by side until one of them returns; cancel the rest. Returns (index, result)."""
    live = list(coros)
    try:
        while True:
            for i, c in enumerate(coros):
                try:
                    c.send(None)
                except StopIteration as stop:
                    live.remove(c)
                    return i, stop.value
                except BaseException:
                    live.remove(c)
                    raise
            await TICK
    finally:
        _close(live)
