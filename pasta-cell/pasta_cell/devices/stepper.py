"""Integrated stepper drives (axes, cup grip, bowl wheel, pumps). Unit here: motor revolutions."""

from dataclasses import dataclass

from .regmap import Device


@dataclass(frozen=True)
class StepperStatus:
    fault: bool = False
    enabled: bool = False
    running: bool = False
    path_done: bool = False
    homed: bool = False


class StepperDrive(Device):
    """All moves are absolute. That is on purpose: when the reply to a start command gets lost the command is
    sent again, and a repeated absolute move is harmless while a repeated relative one would dose twice."""

    def __init__(self, name, bus, addr, regmap, pulses_per_rev: int = 10000):
        super().__init__(name, bus, addr, regmap)
        self.ppr = pulses_per_rev

    def configure(self) -> None:
        self.write("pulses_per_rev", self.ppr)

    def enable(self, on: bool = True) -> None:
        self.write("enable", 1 if on else 0)

    def read_status(self, retries=None) -> StepperStatus:
        f = self.flags(self.read("status", retries))
        return StepperStatus(f["fault"], f["enabled"], f["running"], f["path_done"], f["homed"])

    def read_position(self, retries=None) -> float:
        return self.read("position", retries) / self.ppr

    def read_alarm(self) -> int:
        return int(self.read("alarm"))

    def clear_alarm(self) -> None:
        self.write("command", self.map.values["reset_alarm"])

    def move_to(self, revs: float, rpm: float, rev_per_s2: float) -> None:
        """Start an absolute move and return at once."""
        pulses = round(revs * self.ppr)
        if not -(1 << 31) <= pulses < 1 << 31:
            raise ValueError(f"{self.name}: position counter would overflow")
        rpm = max(1, min(round(rpm), self.map.data.get("limits", {}).get("max_rpm", 3000)))
        ms = max(1, min(round(1000.0 / 60.0 / rev_per_s2 * 1000.0), 0xFFFF))      # ms per 1000 rpm
        field = {"mode": self.map.values["mode_absolute"], "position_hi": pulses >> 16 & 0xFFFF,
                 "position_lo": pulses & 0xFFFF, "velocity_rpm": rpm, "accel_ms": ms, "decel_ms": ms}
        self.bus.write_registers(self.addr, self.map.regs["path0_mode"].addr,
                                 [field[k] for k in self.map.data["path0_layout"]])
        self.trigger()

    def trigger(self) -> None:
        self.write("trigger", self.map.values["run_path0"])

    def quick_stop(self, retries=None) -> None:
        self.write("trigger", self.map.values["quick_stop"], retries)

    def start_homing(self, positive: bool, fast_rpm: float, slow_rpm: float) -> None:
        self.write("home_mode", self.map.values["home_mode_positive" if positive else "home_mode_negative"])
        self.write("home_fast", max(1, round(fast_rpm)))
        self.write("home_slow", max(1, round(slow_rpm)))
        self.write("trigger", self.map.values["home"])

    def set_zero_here(self) -> None:
        self.write("trigger", self.map.values["set_zero_here"])

    def set_peak_current(self, ampere: float) -> None:
        if "peak_current" in self.map:
            self.write("peak_current", ampere)

    def read_input(self, number: int, retries=None) -> bool | None:
        """Digital input 1..n of the drive itself; None when the map does not have it."""
        if "inputs" not in self.map:
            return None
        return bool(int(self.read("inputs", retries)) >> (number - 1) & 1)
