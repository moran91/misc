"""Relay, analog and sensor modules."""

from dataclasses import dataclass

from .regmap import Device


class RelayModule(Device):
    @property
    def count(self) -> int:
        return self.map.data["relays"]["count"]

    @property
    def has_timer(self) -> bool:
        return bool(self.map.data.get("timed_on"))

    def read_inputs(self, retries=None) -> list[bool]:
        i = self.map.data["inputs"]
        return self.bus.read_discrete_inputs(self.addr, i["addr"], i["count"], retries)

    def read_relays(self, retries=None) -> list[bool]:
        r = self.map.data["relays"]
        return self.bus.read_coils(self.addr, r["addr"], r["count"], retries)

    def set(self, number: int, on: bool, retries=None) -> None:
        self.bus.write_coil(self.addr, self.map.data["relays"]["addr"] + number - 1, bool(on), retries)

    def set_all(self, states: list[bool], retries=None) -> None:
        self.bus.write_coils(self.addr, self.map.data["relays"]["addr"], states, retries)

    def on_for(self, number: int, seconds: float, retries=None) -> None:
        """Relay on now, off by itself after `seconds` unless the command is repeated."""
        t = self.map.data["timed_on"]
        self.bus.write_coil(self.addr, t["addr"] + number - 1, max(1, round(seconds / t["unit_s"])), retries)


class AnalogModule(Device):
    def set_mv(self, channel: int, millivolt: float, retries=None) -> None:
        o = self.map.data["outputs"]
        mv = min(max(round(millivolt), 0), o["max_mv"])
        self.bus.write_register(self.addr, o["addr"] + channel - 1, mv, retries)


@dataclass(frozen=True)
class Weight:
    grams: float
    stable: bool
    ok: bool


class WeightTransmitter(Device):
    def read_weight(self, retries=None) -> Weight:
        b = self.read_block(retries)
        f = self.flags(b["status"])
        return Weight(b["weight"], f["stable"], not (f["overload"] or f["error"]))


class ReadingDevice(Device):
    """One value and a status word: infrared thermometer, inclinometer."""

    def read_value(self, retries=None) -> float | None:
        b = self.read_block(retries)
        return None if self.flags(b["status"]).get("error") else b["value"]


class CounterModule(Device):
    """32-bit pulse counters, one per input."""

    def read_count(self, number: int, retries=None) -> int:
        c = self.map.data["counters"]
        f = self.bus.read_holding if self.map.read_function == 3 else self.bus.read_input
        w = f(self.addr, c["addr"] + 2 * (number - 1), 2, retries)
        hi, lo = w if c.get("order", "hi_lo") == "hi_lo" else (w[1], w[0])
        return hi << 16 | lo


class TemperatureModule(Device):
    def read_all(self, retries=None) -> list[float | None]:
        c = self.map.data["channels"]
        f = self.bus.read_holding if self.map.read_function == 3 else self.bus.read_input
        out = []
        for w in f(self.addr, c["addr"], c["count"], retries):
            raw = w - 0x10000 if w & 0x8000 and c.get("type", "s16") == "s16" else w
            out.append(None if raw == c.get("broken") else raw * c.get("scale", 1.0))
        return out
