"""The small scheduler everything else is built on."""

import pytest

from pasta_cell.kernel import TICK, first, gather, sleep, until
from pasta_cell.sim.clock import VirtualClock


def run(coro, clock, dt=0.1, limit=10000):
    """Drive a coroutine like Machine.scan does."""
    for _ in range(limit):
        try:
            coro.send(None)
        except StopIteration as e:
            return e.value
        clock.sleep(dt)
    raise AssertionError("does not end")


def test_side_by_side():
    clock, log = VirtualClock(), []

    async def work(name, seconds):
        await sleep(clock, seconds)
        log.append((name, round(clock.now(), 1)))
        return name
    assert run(gather(work("a", 2), work("b", 1), work("c", 3)), clock) == ["a", "b", "c"]
    assert [n for n, _ in log] == ["b", "a", "c"] and clock.now() < 3.3


def test_failure_cancels_the_others_and_their_cleanup_runs():
    clock, log = VirtualClock(), []

    async def endless(name):
        try:
            while True:
                await TICK
        finally:
            log.append(name)

    async def fails():
        await sleep(clock, 0.5)
        raise RuntimeError("x")
    with pytest.raises(RuntimeError):
        run(gather(endless("a"), fails(), endless("b")), clock)
    assert sorted(log) == ["a", "b"]


def test_first_wins_and_the_rest_is_cancelled():
    clock, log = VirtualClock(), []

    async def slow():
        try:
            await sleep(clock, 100)
        finally:
            log.append("cancelled")
    assert run(first(slow(), sleep(clock, 1)), clock) == (1, None)
    assert log == ["cancelled"]


def test_error_thrown_in_from_outside_reaches_every_level():
    """That is how the supervisor stops whatever is going on."""
    clock, log = VirtualClock(), []

    async def leaf(n):
        try:
            await sleep(clock, 100)
        finally:
            log.append(n)
    c = gather(leaf(1), gather(leaf(2), leaf(3)))
    c.send(None)
    with pytest.raises(KeyError):
        c.throw(KeyError("stop"))
    assert sorted(log) == [1, 2, 3]


def test_until_has_a_limit():
    clock = VirtualClock()
    assert run(until(clock, lambda: clock.now() > 1, 5), clock) is True
    t = clock.now()
    assert run(until(clock, lambda: False, 5), clock) is False
    assert 5 <= clock.now() - t < 5.3
