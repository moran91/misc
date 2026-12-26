"""RS485 buses made of pseudo-terminals.

The controller opens the terminal with its normal serial code and sends real Modbus RTU frames through
the kernel. Two ways of keeping time:
  * LockstepPort: the simulated clock stands still until the controller waits, then jumps. For tests.
  * SimServer: the devices answer from their own thread or process in (scaled) real time.
"""

import os
import pty
import random
import select
import socket
import threading
import time
import tty

from ..bus import SerialPort


def _crc(data: bytes) -> bytes:
    """Own implementation, bit by bit, so that a mistake in the master's table could not hide."""
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ 0xA001 if c & 1 else c >> 1
    return bytes((c & 0xFF, c >> 8))


_crc_cache: dict[bytes, bytes] = {}


def crc(data: bytes) -> bytes:
    r = _crc_cache.get(data)
    if r is None:
        r = _crc(data)
        if len(_crc_cache) < 200000:
            _crc_cache[data] = r
    return r


class Noise:
    """What goes wrong on the wire. Probabilities per request; `addrs` limits it to some devices."""

    def __init__(self, lose=0.0, lose_request=0.0, late=0.0, garble=0.0, delay=(0.065, 0.25), addrs=None, until=None):
        self.lose, self.lose_request, self.late, self.garble = lose, lose_request, late, garble
        self.delay, self.addrs, self.until = delay, addrs, until


# PASTA_FAST=1: a socket pair instead of a pseudo-terminal. The telegrams and everything above them stay the same, only
# pyserial and the serial driver of the kernel are left out. On a busy computer that is several times faster; the test
# `test_fast_link_gives_the_same_result` proves that a whole dish runs identically on both.
FAST = os.environ.get("PASTA_FAST") == "1"


class _NoSerial:
    def close(self):
        pass


class SimBus:
    def __init__(self, name, clock, slaves, baud=115200, seed=0):
        self.name, self.clock, self.slaves = name, clock, slaves
        self.byte_time = 10.0 / baud
        self.fast = FAST
        if self.fast:
            a, b = socket.socketpair()
            self.master_fd, self.slave_fd = a.detach(), b.detach()
            self.path = "socket pair"
        else:
            self.master_fd, self.slave_fd = pty.openpty()
            tty.setraw(self.master_fd)
            tty.setraw(self.slave_fd)
            self.path = os.ttyname(self.slave_fd)
        os.set_blocking(self.master_fd, False)
        self.queue = []                     # (time, bytes) on their way to the controller
        self.noise: Noise | None = None
        self.cut = False                    # fault: cable broken
        self.rng = random.Random(seed)
        self.frames = 0
        self.on_frame = None

    def close(self):
        os.close(self.master_fd)
        os.close(self.slave_fd)

    def take(self, now: float) -> None:
        """Read what the controller has sent and work out the answer."""
        try:
            frame = os.read(self.master_fd, 1024)
        except BlockingIOError:
            return
        if not frame:
            return
        self.frames += 1
        t = now + len(frame) * self.byte_time
        self.clock.advance_to(t)
        if self.on_frame:
            self.on_frame(self, frame)
        if self.cut or len(frame) < 4 or crc(frame[:-2]) != frame[-2:]:
            return
        slave = self.slaves.get(frame[0])
        if slave is None:
            return
        n = self.noise
        if n and (n.until is not None and t > n.until):
            n = self.noise = None
        if n and n.addrs and frame[0] not in n.addrs:
            n = None
        r = self.rng.random
        if n and r() < n.lose_request:
            return
        reply = slave.answer(frame[:-2], t)
        if reply is None:
            return
        reply += crc(reply)
        t += slave.latency + len(reply) * self.byte_time
        if n:
            if r() < n.lose:
                return
            if r() < n.garble:
                b = bytearray(reply)
                for _ in range(self.rng.randint(1, 3)):
                    b[self.rng.randrange(len(b))] ^= 1 << self.rng.randrange(8)
                reply = bytes(b[:self.rng.randint(1, len(b))]) if r() < 0.3 else bytes(b)
            if r() < n.late:
                t += self.rng.uniform(*n.delay)
        part = 16 if len(reply) * self.byte_time > 0.02 else len(reply)          # at low speed one sees it trickle in
        for i in range(0, len(reply), part):
            self.queue.append((t - (len(reply) - min(i + part, len(reply))) * self.byte_time, reply[i:i + part]))
        self.queue.sort(key=lambda q: q[0])

    def deliver(self, until: float) -> bool:
        """Let the next answer arrive if it is due before `until`."""
        if not self.queue or self.queue[0][0] > until:
            return False
        t, data = self.queue.pop(0)
        self.clock.advance_to(t)
        os.write(self.master_fd, data)
        return True


class LockstepPort(SerialPort):
    """The controller's own serial port; only waiting is replaced by letting simulated time run."""

    def __init__(self, simbus: SimBus, baud: int, clock):
        self.fast_fd = os.dup(simbus.slave_fd) if simbus.fast else None
        super().__init__(simbus.path, baud, timer=clock)
        self.simbus = simbus
        self.unread = 0
        self.dead = False

    def _open(self):
        if self.fast_fd is None:
            return super()._open()
        self._ser, self._fd = _NoSerial(), self.fast_fd

    def close(self):
        super().close()
        if self.fast_fd is not None:
            os.close(self.fast_fd)
            self.fast_fd = None

    def write(self, data):
        if self.dead:
            return
        super().write(data)
        self.simbus.take(self.timer.now())

    def _wait(self, timeout):
        if self.dead:
            return False
        if select.select([self._fd], [], [], 0)[0]:
            return True
        end = self.timer.now() + timeout
        if self.simbus.deliver(end):
            return True
        self.timer.advance_to(end)
        return False


class SimServer(threading.Thread):
    """Answers on all buses in (scaled) real time and keeps the world moving."""

    def __init__(self, world, buses, clock, on_tick=None):
        super().__init__(daemon=True, name="simulated hardware")
        self.world, self.buses, self.clock, self.on_tick = world, buses, clock, on_tick
        self.lock = threading.RLock()
        self.stop_flag = False

    def run(self):
        by_fd = {b.master_fd: b for b in self.buses.values()}
        while not self.stop_flag:
            ready, _, _ = select.select(list(by_fd), [], [], 0.004)
            with self.lock:
                now = self.clock.now()
                self.world.advance_to(now)
                for fd in ready:
                    by_fd[fd].take_live()
                if self.on_tick:
                    self.on_tick()


class LiveClock:
    """Clock for SimBus in real time: nothing to advance, the server thread does it."""

    def __init__(self, clock):
        self.clock = clock

    def now(self):
        return self.clock.now()

    def advance_to(self, t):
        pass


def _take_live(self):
    self.take(self.clock.now())
    while self.queue:
        _, data = self.queue.pop(0)
        time.sleep(0.0005)
        os.write(self.master_fd, data)


SimBus.take_live = _take_live
