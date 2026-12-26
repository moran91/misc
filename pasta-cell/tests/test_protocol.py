"""The Modbus RTU master against slaves on a pseudo-terminal."""

import threading

import pytest
from conftest import MemorySlave

from pasta_cell.bus import BadReply, CrcMismatch, DeviceException, NoReply, crc16
from pasta_cell.sim import ptybus
from pasta_cell.sim.ptybus import Noise


def test_crc_known_values():
    # Textbook examples of the Modbus documentation.
    assert crc16(bytes.fromhex("01030000000A")) == bytes.fromhex("C5CD")
    assert crc16(bytes.fromhex("0207")) == bytes.fromhex("4112")
    for n in range(64):
        data = bytes((i * 37 + n) & 0xFF for i in range(n))
        assert crc16(data) == ptybus.crc(data)              # the emulators use an independent implementation


def test_all_function_codes(wire):
    s = MemorySlave(7)
    s.inputs[3:6] = [True, False, True]
    s.input_regs[10:12] = [0x1234, 0xFFFF]
    m = wire(s).master
    m.write_coil(7, 5, True)
    m.write_coils(7, 8, [True, False, True, True, False, False, False, True, True])
    assert m.read_coils(7, 5, 12) == [True, False, False, True, False, True, True, False, False, False, True, True]
    assert m.read_discrete_inputs(7, 3, 3) == [True, False, True]
    m.write_register(7, 0, 0xBEEF)
    m.write_registers(7, 1, [1, 2, 0x10003])
    assert m.read_holding(7, 0, 4) == [0xBEEF, 1, 2, 3]
    assert m.read_input(7, 10, 2) == [0x1234, 0xFFFF]
    assert {f[1] for f in s.seen} == {1, 2, 3, 4, 5, 6, 15, 16}
    assert m.stat(7).failed == 0


def test_request_bytes_on_the_wire(wire):
    frames = []
    w = wire(MemorySlave(1))
    w.bus.on_frame = lambda bus, f: frames.append(f)
    w.master.read_holding(1, 0, 10)
    w.master.write_coil(1, 2, True)
    assert frames == [bytes.fromhex("01030000000AC5CD"), bytes.fromhex("01050002FF002DFA")]


def test_device_refuses(wire):
    m = wire().master
    with pytest.raises(DeviceException) as e:
        m.read_holding(1, 190, 20)
    assert e.value.code == 2 and "no such register" in str(e.value)
    s = m.stat(1)
    assert (s.refused, s.failed, s.fails_in_a_row) == (1, 0, 0)       # it is alive and understood us


def test_nobody_answers(wire):
    w = wire(MemorySlave(1))
    t = w.clock.now()
    with pytest.raises(NoReply):
        w.master.read_holding(9, 0, 1)
    assert w.master.stat(9).no_reply == 3 and w.master.stat(9).failed == 1
    assert 0.18 < w.clock.now() - t < 0.45                          # three tries of 60 ms, no endless waiting
    assert w.master.read_holding(1, 0, 1) == [0]                    # the neighbour is not affected


@pytest.mark.parametrize("kind", ["lose", "lose_request", "garble", "late"])
def test_retry_gets_through(wire, kind):
    """Every third or so frame is damaged: all values must still be right, none may be mixed up."""
    s = MemorySlave(1)
    s.holding[:] = [i * 7 + 1 for i in range(200)]
    w = wire(s)
    w.master.retries = 12
    w.bus.noise = Noise(**{kind: 0.35})
    for i in range(400):
        a = i * 13 % 197
        assert w.master.read_holding(1, a, 2) == [a * 7 + 1, a * 7 + 8]
    st = w.master.stat(1)
    assert st.retried_ok > 40 and st.failed == 0


def test_late_answer_is_never_taken_for_the_next_one(wire):
    """The answer to question 1 arrives while question 2 (same length!) is waiting for its own."""
    s = MemorySlave(1)
    s.holding[0:2] = [111, 222]
    w = wire(s)
    for delay in [0.05 + 0.002 * i for i in range(80)]:
        w.bus.noise = Noise(late=1.0, delay=(delay, delay))
        try:
            assert w.master.read_holding(1, 0, 1, retries=0) == [111]
        except (NoReply, BadReply, CrcMismatch):
            pass
        w.bus.noise = None
        assert w.master.read_holding(1, 1, 1, retries=2) == [222], f"answer {delay * 1000:.0f} ms late"


def test_babbling_device_does_not_hang_the_bus(wire):
    w = wire()
    w.bus.queue += [(0.01 * i, b"\x55" * 20) for i in range(1, 400)]
    t = w.clock.now()
    try:
        assert w.master.read_holding(1, 0, 1) == [0]
    except (NoReply, CrcMismatch, BadReply):
        pass
    assert w.clock.now() - t < 3.0


def test_answer_of_another_device(wire):
    class Impostor(MemorySlave):
        def answer(self, frame, t):
            r = super().answer(frame, t)
            return bytes((99,)) + r[1:]
    with pytest.raises(BadReply):
        wire(Impostor(1)).master.read_holding(1, 0, 1)


def test_impossible_requests_are_refused_before_sending(wire):
    w = wire()
    for f in (lambda m: m.read_holding(0, 0, 1), lambda m: m.read_holding(248, 0, 1), lambda m: m.read_holding(1, 0, 126),
              lambda m: m.read_coils(1, 0, 0), lambda m: m.write_registers(1, 0, [])):
        with pytest.raises(ValueError):
            f(w.master)
    assert w.bus.frames == 0


@pytest.fixture(autouse=True)
def real_terminals(monkeypatch):
    """These tests are about the serial line itself: always over pseudo-terminals, whatever PASTA_FAST says."""
    monkeypatch.setattr(ptybus, "FAST", False)


def test_adapter_pulled_out_and_back(wire, monkeypatch):
    s = MemorySlave(1)
    s.holding[0] = 5
    w = wire(s)
    assert w.master.read_holding(1, 0) == [5]
    good = w.port.device
    w.port.lost()
    w.port.device = "/dev/no-such-port"
    for _ in range(5):
        with pytest.raises(NoReply):
            w.master.read_holding(1, 0)
        w.clock.sleep(0.5)
    w.port.device = good
    w.clock.sleep(1.1)
    assert w.master.read_holding(1, 0) == [5]


def test_two_threads_share_one_bus():
    """The per-bus lock: questions of two threads must not be mixed. In real time, with a thread as device."""
    from pasta_cell.bus import ModbusMaster, SerialPort
    from pasta_cell.clock import RealClock
    from pasta_cell.sim.ptybus import LiveClock, SimBus, SimServer

    class Still:
        def advance_to(self, t):
            pass
    s = MemorySlave(1)
    s.holding[:] = list(range(200))
    bus = SimBus("b", LiveClock(RealClock()), {1: s})
    server = SimServer(Still(), {"b": bus}, RealClock())
    server.start()
    port = SerialPort(bus.path, 115200)
    m = ModbusMaster(port, timeout=1.0)
    wrong = []

    def ask(k):
        for i in range(60):
            a = (i * k) % 199
            if m.read_holding(1, a, 1) != [a]:
                wrong.append(a)
    threads = [threading.Thread(target=ask, args=(k,)) for k in (3, 7, 11)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    server.stop_flag = True
    server.join(2)
    port.close()
    assert not wrong and m.stat(1).ok == 180


def test_times_follow_the_baud_rate(wire):
    """At 9600 baud a byte takes 1 ms: the same requests must work, only slower."""
    used = {}
    for baud in (115200, 9600):
        s = MemorySlave(1)
        s.holding[:] = list(range(200))
        w = wire(s, baud=baud)
        t = w.clock.now()
        for i in range(20):
            assert w.master.read_holding(1, i, 60) == list(range(i, i + 60))
        used[baud] = (w.clock.now() - t) / 20
        assert w.master.stat(1).failed == 0 and w.master.stat(1).retried_ok == 0
    assert used[9600] > (8 + 125) * 10 / 9600 > used[115200]
