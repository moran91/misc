"""Modbus RTU master.

RTU replies carry no serial number, so the one thing a master must get right is never to take the late
answer to an old question for the answer to the new one. Measures against that:
  * whatever lies in the receive buffer before a request is thrown away,
  * after a missing or broken reply the line must be silent for `late_guard` before anything is sent,
  * after a retry that worked, the same silence is kept once more (two answers may be on their way),
  * the master remembers which answers are still owed. An answer can only be mistaken for another one of the same
    device, function and length; such a question waits until the owed answer has come or cannot come any more.

All times follow the baud rate: `timeout` is how long a device may think before it answers; the time the
bytes themselves need on the wire (1 ms each at 9600 baud) is added on top.
"""

import struct
import threading
from dataclasses import dataclass, field

_TABLE = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xA001 if _c & 1 else _c >> 1
    _TABLE.append(_c)


def crc16(data: bytes) -> bytes:
    """CRC-16/MODBUS, low byte first, as it goes over the wire."""
    c = 0xFFFF
    for b in data:
        c = (c >> 8) ^ _TABLE[(c ^ b) & 0xFF]
    return bytes((c & 0xFF, c >> 8))


class ModbusError(Exception):
    """Base class of everything that can go wrong in one request."""


class NoReply(ModbusError):
    pass


class CrcMismatch(ModbusError):
    pass


class BadReply(ModbusError):
    """A well-formed frame that cannot be the answer to this request."""


class DeviceException(ModbusError):
    """The device understood the frame and refused the request."""

    NAMES = {1: "function not supported", 2: "no such register", 3: "value not allowed", 4: "device failure",
             5: "accepted, still working", 6: "busy"}

    def __init__(self, code: int):
        self.code = code
        super().__init__(f"device answered: {self.NAMES.get(code, 'error')} ({code})")


@dataclass
class DeviceStats:
    ok: int = 0
    no_reply: int = 0
    crc: int = 0
    bad: int = 0
    refused: int = 0
    retried_ok: int = 0
    failed: int = 0            # requests that failed after all retries
    fails_in_a_row: int = 0
    last_ok: float | None = None
    failing_since: float | None = None

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("ok", "no_reply", "crc", "bad", "refused", "retried_ok", "failed")}


@dataclass
class ModbusMaster:
    port: object
    name: str = "bus"
    timeout: float = 0.06
    retries: int = 2
    late_guard: float = 0.03
    late_max: float = 0.5               # no device answers later than this
    stats: dict = field(default_factory=dict)

    def __post_init__(self):
        self.lock = threading.RLock()
        self.byte_time = getattr(self.port, "byte_time", 0.0)
        # Silence that separates two frames: 3.5 characters, but never less than 1.75 ms.
        self.gap = max(0.00175, 3.5 * self.byte_time) + 0.00025
        self.late_guard = max(self.late_guard, 4 * self.byte_time + 0.01)
        self.requests = 0
        self.bytes_on_wire = 0
        self._needs_silence = False
        self._owed: dict = {}               # (address, function, length) -> (question, sent at): never answered

    # --- function codes -----------------------------------------------------------------------------

    def read_coils(self, addr: int, start: int, count: int, retries=None) -> list[bool]:
        return self._read_bits(1, addr, start, count, retries)

    def read_discrete_inputs(self, addr: int, start: int, count: int, retries=None) -> list[bool]:
        return self._read_bits(2, addr, start, count, retries)

    def read_holding(self, addr: int, start: int, count: int = 1, retries=None) -> list[int]:
        return self._read_regs(3, addr, start, count, retries)

    def read_input(self, addr: int, start: int, count: int = 1, retries=None) -> list[int]:
        return self._read_regs(4, addr, start, count, retries)

    def write_coil(self, addr: int, reg: int, value, retries=None) -> None:
        """value may be a bool or, for modules with timed relays, a raw 16 bit word."""
        word = (0xFF00 if value else 0x0000) if isinstance(value, bool) else value & 0xFFFF
        pdu = struct.pack(">BHH", 5, reg, word)
        self._request(addr, pdu, 8, lambda r: r[1:6] == pdu, retries)

    def write_register(self, addr: int, reg: int, value: int, retries=None) -> None:
        pdu = struct.pack(">BHH", 6, reg, value & 0xFFFF)
        self._request(addr, pdu, 8, lambda r: r[1:6] == pdu, retries)

    def write_coils(self, addr: int, start: int, values: list[bool], retries=None) -> None:
        n = len(values)
        data = bytearray((n + 7) // 8)
        for i, v in enumerate(values):
            if v:
                data[i // 8] |= 1 << (i % 8)
        head = struct.pack(">BHH", 15, start, n)
        self._request(addr, head + bytes((len(data),)) + bytes(data), 8, lambda r: r[1:6] == head, retries)

    def write_registers(self, addr: int, start: int, values: list[int], retries=None) -> None:
        n = len(values)
        if not 1 <= n <= 123:
            raise ValueError("1 to 123 registers per request")
        head = struct.pack(">BHH", 16, start, n)
        body = struct.pack(f">{n}H", *(v & 0xFFFF for v in values))
        self._request(addr, head + bytes((2 * n,)) + body, 8, lambda r: r[1:6] == head, retries)

    # --- machinery ----------------------------------------------------------------------------------

    def _read_bits(self, fc, addr, start, count, retries):
        if not 1 <= count <= 2000:
            raise ValueError("1 to 2000 bits per request")
        nbytes = (count + 7) // 8
        r = self._request(addr, struct.pack(">BHH", fc, start, count), 5 + nbytes, lambda r: r[2] == nbytes, retries)
        return [bool(r[3 + i // 8] >> (i % 8) & 1) for i in range(count)]

    def _read_regs(self, fc, addr, start, count, retries):
        if not 1 <= count <= 125:
            raise ValueError("1 to 125 registers per request")
        r = self._request(addr, struct.pack(">BHH", fc, start, count), 5 + 2 * count,
                          lambda r: r[2] == 2 * count, retries)
        return list(struct.unpack(f">{count}H", r[3:3 + 2 * count]))

    def stat(self, addr: int) -> DeviceStats:
        s = self.stats.get(addr)
        if s is None:
            s = self.stats[addr] = DeviceStats()
        return s

    def _request(self, addr, pdu, reply_len, fits, retries):
        if not 1 <= addr <= 247:
            raise ValueError("device address must be 1 to 247")
        frame = bytes((addr,)) + pdu
        frame += crc16(frame)
        looks = (addr, pdu[0], reply_len)
        s = self.stat(addr)
        tries = 1 + (self.retries if retries is None else retries)
        with self.lock:
            owed = self._owed.get(looks)
            if owed and owed[0] != pdu:
                self._let_pass(owed[1] + self.late_max)
                del self._owed[looks]
            for attempt in range(tries):
                sent = self.port.timer.now()
                try:
                    try:
                        reply = self._once(frame, reply_len, fits)
                    except (OSError, ValueError, TypeError) as e:           # pyserial wraps some errors differently
                        self.port.lost()
                        raise NoReply(f"serial port: {e}") from e
                except DeviceException as e:
                    s.refused += 1
                    s.fails_in_a_row, s.failing_since, s.last_ok = 0, None, self.port.timer.now()
                    if e.code in (5, 6) and attempt < tries - 1:
                        self.port.pause(0.02)
                        continue
                    raise
                except ModbusError as e:
                    self._needs_silence = True
                    if not isinstance(e, CrcMismatch):
                        self._owed[looks] = (pdu, sent)
                    if isinstance(e, NoReply):
                        s.no_reply += 1
                    elif isinstance(e, CrcMismatch):
                        s.crc += 1
                    else:
                        s.bad += 1
                    if s.failing_since is None:
                        s.failing_since = self.port.timer.now()
                    s.fails_in_a_row += 1
                    if attempt == tries - 1:
                        s.failed += 1
                        raise
                    continue
                s.ok += 1
                if attempt:
                    s.retried_ok += 1
                    self._needs_silence = True
                s.fails_in_a_row, s.failing_since, s.last_ok = 0, None, self.port.timer.now()
                return reply

    def _once(self, frame, reply_len, fits):
        self._silence()
        self.requests += 1
        self.bytes_on_wire += len(frame) + reply_len
        self.port.write(frame)
        # An exception reply is exactly 5 bytes, all others are longer.
        head = self.port.read(5, self.timeout + (len(frame) + 5) * self.byte_time)
        if len(head) < 5:
            raise NoReply("no reply" if not head else f"reply broke off after {len(head)} bytes")
        want = 5 if head[1] & 0x80 else reply_len
        reply = head + self.port.read(want - 5, 0.02 + (want - 5) * self.byte_time) if want > 5 else head
        if len(reply) < want:
            raise NoReply(f"reply broke off after {len(reply)} bytes")
        if crc16(reply[:-2]) != reply[-2:]:
            raise CrcMismatch("checksum wrong")
        if reply[0] != frame[0]:
            raise BadReply(f"answer from device {reply[0]}, asked {frame[0]}")
        if reply[1] & 0x7F != frame[1]:
            raise BadReply(f"answer to function {reply[1]}, asked {frame[1]}")
        if reply[1] & 0x80:
            raise DeviceException(reply[2])
        if not fits(reply):
            raise BadReply("answer does not fit the question")
        return reply

    def _let_pass(self, until: float) -> None:
        while (now := self.port.timer.now()) < until:
            if not self.port.read(256, until - now) and self.port.timer.now() == now:
                return                                       # the port is gone: nothing can come any more

    def _silence(self):
        """Throw away stray bytes; after trouble wait until the line has been quiet for a while."""
        if self._needs_silence:
            self._needs_silence = False
            for _ in range(20):                      # never wait for ever on a babbling device
                if not self.port.read(256, self.late_guard):
                    break
        else:
            self.port.pause(self.gap)
            self.port.read(256, 0.0)
