"""Shared pieces for the tests. Everything here talks real Modbus RTU frames over pseudo-terminals."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pasta_cell.bus import ModbusMaster                                  # noqa: E402
from pasta_cell.sim.clock import VirtualClock                            # noqa: E402
from pasta_cell.sim.emulators import Illegal, Slave                      # noqa: E402
from pasta_cell.sim.ptybus import LockstepPort, SimBus                   # noqa: E402


class _World:
    """Just enough of a world for a slave that is only memory."""

    mains = True


class MemorySlave(Slave):
    """Plain memory: 200 bits of each kind and 200 registers of each kind."""

    def __init__(self, addr=1):
        super().__init__(_World(), addr)
        self.coils, self.inputs = [False] * 200, [False] * 200
        self.holding, self.input_regs = [0] * 200, [0] * 200
        self.seen = []

    def answer(self, frame, t):
        self.seen.append(bytes(frame))
        return super().answer(frame, t)

    def read_bits(self, fc, start, n, t):
        if start + n > 200:
            raise Illegal(2)
        return (self.coils if fc == 1 else self.inputs)[start:start + n]

    def read_regs(self, fc, start, n, t):
        if start + n > 200:
            raise Illegal(2)
        return (self.holding if fc == 3 else self.input_regs)[start:start + n]

    def write_bit(self, reg, val, t):
        if val not in (0, 0xFF00):
            raise Illegal(3)
        self.coils[reg] = val == 0xFF00

    def write_bits(self, start, bits, t):
        self.coils[start:start + len(bits)] = bits

    def write_regs(self, start, vals, t):
        if start + len(vals) > 200:
            raise Illegal(2)
        self.holding[start:start + len(vals)] = vals


class Wire:
    """One bus with a master on one end and slaves on the other."""

    def __init__(self, slaves, baud=115200, timeout=0.06, clock=None):
        self.clock = clock or VirtualClock()
        self.bus = SimBus("test", self.clock, {s.addr: s for s in slaves}, baud)
        self.port = LockstepPort(self.bus, baud, self.clock)
        self.master = ModbusMaster(self.port, "test", timeout=timeout)

    def close(self):
        self.port.close()
        self.bus.close()


@pytest.fixture
def wire():
    made = []

    def make(*slaves, **kw):
        w = Wire(slaves or (MemorySlave(1),), **kw)
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()
