"""The real machine: the same tags as the simulator, carried over RS485 (Modbus RTU).

Which device and register each tag lives on is in wiring.toml. The register numbers there must be
checked against each device's own manual; `checked = true` is a promise that someone did, and the
machine refuses to start until every device has it.
"""
from __future__ import annotations

import struct
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


class BusError(Exception):
    pass


def crc(data: bytes) -> bytes:
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return struct.pack("<H", c)


class Rtu:
    """One RS485 line. `port` needs write(bytes) and read(n) -> up to n bytes, with a short timeout."""

    def __init__(self, port, tries=3):
        self.port, self.tries = port, tries

    def ask(self, unit, pdu: bytes, reply_len: int) -> bytes:
        """reply_len: length of the reply PDU, without unit and CRC."""
        frame = bytes([unit]) + pdu
        frame += crc(frame)
        why = ""
        for _ in range(self.tries):
            if hasattr(self.port, "reset_input_buffer"):
                self.port.reset_input_buffer()
            self.port.write(frame)
            head = self.port.read(3)                    # unit, function, first byte
            if len(head) < 3:
                why = "no answer"
                continue
            if head[1] & 0x80:                          # the device refused: unit fn code crc crc
                raise BusError(f"device {unit} refused function {pdu[0]} (code {head[2]})")
            rest = self.port.read(reply_len + 3 - 3)
            r = head + rest
            if len(r) != reply_len + 3 or crc(r[:-2]) != r[-2:]:
                why = "damaged answer"
                continue
            if r[0] != unit or r[1] != pdu[0]:
                why = "answer from the wrong device"
                continue
            return r[1:-2]
        raise BusError(f"device {unit}: {why}")

    def read_bits(self, unit, fn, addr, n=1):
        r = self.ask(unit, struct.pack(">BHH", fn, addr, n), 2 + (n + 7) // 8)
        return [bool(r[2 + i // 8] >> (i % 8) & 1) for i in range(n)]

    def read_regs(self, unit, fn, addr, n=1):
        return self.ask(unit, struct.pack(">BHH", fn, addr, n), 2 + 2 * n)[2:]

    def write_bit(self, unit, addr, on):
        self.ask(unit, struct.pack(">BHH", 5, addr, 0xFF00 if on else 0), 5)

    def write_regs(self, unit, addr, data: bytes):
        n = len(data) // 2
        self.ask(unit, struct.pack(">BHHB", 16, addr, n, len(data)) + data, 5)


TYPES = {"int16": ">h", "uint16": ">H", "int32": ">i", "uint32": ">I", "float32": ">f"}


class ModbusHal:
    """get/set by tag. Any bus failure reads as safety.ok = False, which stops the whole machine."""

    def __init__(self, wiring: dict, open_port, allow_unchecked=False):
        self.devices, self.tags = wiring["device"], wiring["tag"]
        unchecked = [n for n, d in self.devices.items() if not d.get("checked")]
        if unchecked and not allow_unchecked:
            raise SystemExit("Check these devices' registers against their manuals, then set checked = true in "
                             "wiring.toml: " + ", ".join(unchecked))
        self.bus = {name: Rtu(open_port(name, b)) for name, b in wiring["bus"].items()}
        self.values, self.down, self.beat = {}, "", False
        self.sent = {}                                   # last command per tag, so nothing is sent twice
        self.on_bus = {b: [(tag, t) for tag, t in self.tags.items()
                           if "read" in t and self.devices[t["device"]]["bus"] == b] for b in self.bus}
        self.pool = ThreadPoolExecutor(len(self.bus))

    def poll(self):
        """Reads every input once. Call it before each controller tick."""
        try:
            for part in self.pool.map(self._read_bus, self.bus):       # the lines are read side by side
                self.values.update(part)
            self.beat = not self.beat                    # keeps the watchdog relay from dropping out
            self.set("heartbeat", self.beat, force=True)
            self.down = ""
            if not self.values.get("safety.ok"):
                self.sent.clear()                        # the drives lost power and forgot their commands
        except BusError as e:
            self.down = str(e)
            self.sent.clear()                            # after a break, send every command afresh

    def _read_bus(self, bus):
        return {tag: self._read(t) for tag, t in self.on_bus[bus]}

    def _place(self, t):
        d = self.devices[t["device"]]
        return self.bus[d["bus"]], d["unit"]

    def _read(self, t):
        bus, unit = self._place(t)
        r = t["read"]
        if r["as"] == "bit":
            v = bus.read_bits(unit, r.get("fn", 2), r["addr"])[0]
            return v != r.get("invert", False)
        fmt = TYPES[r["as"]]
        v = struct.unpack(fmt, bus.read_regs(unit, r.get("fn", 3), r["addr"], struct.calcsize(fmt) // 2))[0]
        if "mask" in r:                                  # one bit out of a status word
            return bool(v & r["mask"])
        return v / r.get("per_unit", 1) + r.get("offset", 0)

    def get(self, tag):
        if tag == "safety.ok":
            return not self.down and self.values.get(tag, False)
        return self.values[tag]

    def set(self, tag, value, force=False):
        t = self.tags[tag]
        if not force and (self.down or self.sent.get(tag) == value):
            return
        bus, unit = self._place(t)
        w = t["write"]
        if "value" in w:                                 # a command word: send it once, each time it is asked for
            for other in [x for x in self.sent if self.tags[x]["device"] == t["device"]]:
                del self.sent[other]                     # e.g. after homing, the same target must be sent again
        self.sent[tag] = value
        if "value" in w and not value:
            return
        try:
            if w["as"] == "bit":
                bus.write_bit(unit, w["addr"], bool(value))
                return
            raw = w["value"] if "value" in w else (float(value) - w.get("offset", 0)) * w.get("per_unit", 1)
            raw = raw if w["as"] == "float32" else round(raw)
            bus.write_regs(unit, w["addr"], struct.pack(TYPES[w["as"]], raw))
            if "go" in w:                                # some drives need "start moving now" as well
                bus.write_regs(unit, w["go"]["addr"], struct.pack(">H", w["go"]["value"]))
        except BusError as e:
            self.sent.clear()
            if force:
                raise
            self.down = str(e)


def load_wiring(path: Path):
    return tomllib.loads(path.read_text("utf8"))


def serial_port(name, b):
    import serial                                        # pip install pyserial, on the machine only
    return serial.Serial(b["port"], b["baud"], timeout=0.05)


class Watchful:
    """Runs a controller against the wall clock and keeps the loop time honest."""

    def __init__(self, hal, ctl, period=0.1):
        self.hal, self.ctl, self.period, self.late = hal, ctl, period, 0

    def step(self):
        t0 = time.monotonic()
        self.hal.poll()
        self.ctl.tick()
        spare = self.period - (time.monotonic() - t0)
        if spare > 0:
            time.sleep(spare)
        else:
            self.late += 1
