"""Register maps: what a purchased part looks like on the bus is data, not code."""

from dataclasses import dataclass
from pathlib import Path

import yaml

KINDS = {
    "stepper": ("pulses_per_rev", "enable", "status", "command", "alarm", "trigger", "home_mode", "home_fast",
                "home_slow", "path0_mode", "position"),
    "gripper": ("init", "force", "position", "init_state", "grip_state", "position_now"),
    "relay": (), "analog": (), "temperatures": (), "counter": (),
    "weight": ("weight", "status"),
    "reading": ("value", "status"),
}


class MapError(ValueError):
    pass


@dataclass(frozen=True)
class Reg:
    addr: int
    type: str = "u16"
    scale: float = 1.0
    order: str = "hi_lo"

    @property
    def words(self) -> int:
        return 2 if self.type in ("s32", "u32") else 1

    def decode(self, words: list[int]) -> float:
        if self.words == 2:
            hi, lo = words if self.order == "hi_lo" else (words[1], words[0])
            raw = hi << 16 | lo
            if self.type == "s32" and raw & 0x80000000:
                raw -= 1 << 32
        else:
            raw = words[0]
            if self.type == "s16" and raw & 0x8000:
                raw -= 1 << 16
        return raw if self.scale == 1.0 else raw * self.scale

    def encode(self, value: float) -> list[int]:
        raw = round(value / self.scale)
        lo, hi = {"u16": (0, 0xFFFF), "s16": (-0x8000, 0x7FFF), "u32": (0, 0xFFFFFFFF),
                  "s32": (-(1 << 31), (1 << 31) - 1)}[self.type]
        if not lo <= raw <= hi:
            raise MapError(f"value {value} does not fit into a {self.type} register")
        if self.words == 1:
            return [raw & 0xFFFF]
        pair = [raw >> 16 & 0xFFFF, raw & 0xFFFF]
        return pair if self.order == "hi_lo" else pair[::-1]


class RegMap:
    def __init__(self, name: str, data: dict):
        self.name = name
        self.data = data
        self.kind = data.get("kind")
        if self.kind not in KINDS:
            raise MapError(f"{name}: unknown kind {self.kind!r}")
        if not isinstance(data.get("verified"), bool):
            raise MapError(f"{name}: needs 'verified: true' or 'verified: false'")
        self.verified = data["verified"]
        self.read_function = data.get("read_function", 3)
        if self.read_function not in (3, 4):
            raise MapError(f"{name}: read_function must be 3 or 4")
        self.regs = {}
        for key, r in (data.get("registers") or {}).items():
            if r.get("type", "u16") not in ("u16", "s16", "u32", "s32"):
                raise MapError(f"{name}: {key} has unknown type {r.get('type')!r}")
            if r.get("order", "hi_lo") not in ("hi_lo", "lo_hi"):
                raise MapError(f"{name}: {key} has unknown order {r.get('order')!r}")
            self.regs[key] = Reg(int(r["addr"]), r.get("type", "u16"), float(r.get("scale", 1.0)),
                                 r.get("order", "hi_lo"))
        for key in KINDS[self.kind]:
            if key not in self.regs:
                raise MapError(f"{name}: register '{key}' is missing")
        self.values = data.get("values") or {}
        self.bits = data.get("status_bits") or {}

    @classmethod
    def load(cls, path) -> "RegMap":
        path = Path(path)
        return cls(path.stem, yaml.safe_load(path.read_text(encoding="utf-8")))

    def __contains__(self, key) -> bool:
        return key in self.regs


class Device:
    """One address on one bus, together with its register map."""

    def __init__(self, name: str, bus, addr: int, regmap: RegMap):
        self.name, self.bus, self.addr, self.map = name, bus, addr, regmap

    def read(self, key: str, retries=None) -> float:
        r = self.map.regs[key]
        f = self.bus.read_holding if self.map.read_function == 3 else self.bus.read_input
        return r.decode(f(self.addr, r.addr, r.words, retries))

    def write(self, key: str, value: float, retries=None) -> None:
        r = self.map.regs[key]
        words = r.encode(value)
        if len(words) == 1:
            self.bus.write_register(self.addr, r.addr, words[0], retries)
        else:
            self.bus.write_registers(self.addr, r.addr, words, retries)

    def read_block(self, retries=None) -> dict:
        """All registers of maps that define a `block`, taken in one request."""
        b = self.map.data["block"]
        f = self.bus.read_holding if self.map.read_function == 3 else self.bus.read_input
        words = f(self.addr, b["addr"], b["count"], retries)
        return {k: r.decode(words[r.addr - b["addr"]:][:r.words]) for k, r in self.map.regs.items()}

    def flags(self, word: int) -> dict:
        return {k: bool(int(word) >> bit & 1) for k, bit in self.map.bits.items()}

    @property
    def stats(self):
        return self.bus.stat(self.addr)
