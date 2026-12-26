"""Process image: digital inputs, relays, analog outputs and slow sensors.

Two principles:
  * An input that has not been read for `stale_s` counts as its unsafe value, never as its last value.
  * Dangerous relays are held only for a short time and have to be refreshed (dead man's switch).
"""

from collections import deque

from .bus import ModbusError
from .devices import AnalogModule, CounterModule, ReadingDevice, RelayModule, TemperatureModule, WeightTransmitter

UNSAFE = {"safety_ok": False, "door_closed": False, "trough_at_wash": False, "trough_at_park": False,
          "wheel_home": False, "thermostat_ok": False, "water_pulse": False, "flap_locked": False, "flap_closed": False, "cream_low": False,
          "tomato_low": False, "reset_button": False, "stop_button": False, "drain_high": True, "drum_turning": False,
          "heater_on": False,
          "lid_left_is_open": False, "lid_left_is_closed": False, "lid_right_is_open": False, "lid_right_is_closed": False,
          "bath_level": False, "bath_high": True, "pump_door_closed": False}


class Sensor:
    """A value that is polled now and then. `hurry(s)` polls it every scan for the next s seconds."""

    def __init__(self, name, read, slow: float, clock):
        self.name, self._read, self.slow, self.clock = name, read, slow, clock
        self.value = None
        self.t = -1e9
        self.tried = -1e9
        self.fast_until = -1e9
        self.history = deque(maxlen=40)          # (time, value)

    def hurry(self, seconds: float = 1.0) -> None:
        self.fast_until = max(self.fast_until, self.clock.now() + seconds)

    @property
    def age(self) -> float:
        return self.clock.now() - self.t

    def due(self, now, failing) -> bool:
        period = 0.0 if now < self.fast_until else self.slow
        return now - self.tried >= (max(period, 0.4) if failing else period) - 1e-6

    def poll(self, retries=0) -> bool:
        now = self.tried = self.clock.now()
        try:
            v = self._read(retries)
        except ModbusError:
            return False
        self.value, self.t = v, now
        self.history.append((now, v))
        return True


class Io:
    def __init__(self, cfg, buses, clock):
        c = cfg.control
        self.clock = clock
        self.stale_s = c["timing"]["stale_s"]

        def dev(name, cls):
            d = c["devices"][name]
            return cls(name, buses[d["bus"]], d["addr"], cfg.maps[d["map"]])

        self.modules = {n: dev(n, RelayModule) for n in ("relay_a", "relay_b", "relay_c")}
        self.analog = dev("analog", AnalogModule)
        self.analog_ch = c["analog"]
        self.wrist = dev("wrist_scale", WeightTransmitter)
        self.bowl = dev("bowl_scale", WeightTransmitter)
        self.jug = dev("jug_scale", WeightTransmitter)
        self.ir = dev("food_ir", ReadingDevice)
        self.incl = dev("drum_angle", ReadingDevice)
        self.temps = dev("temps", TemperatureModule)
        self.meter = c["water_meter"]
        self.counter = dev("counter", CounterModule) if self.meter["source"] == "counter" else None

        # inputs
        self.in_wire = {n: tuple(w) for n, w in c["inputs"].items() if w is not None}
        self.in_by_module = {m: [(n, w[1] - 1) for n, w in self.in_wire.items() if w[0] == m] for m in self.modules}
        self.val = dict.fromkeys(self.in_wire, None)
        self.edges = dict.fromkeys(self.in_wire, 0)
        self.changed = dict.fromkeys(self.in_wire, -1e9)
        self.blind = dict.fromkeys(self.in_wire, 0.0)       # seconds without a reading since the last change
        self.read_t = dict.fromkeys(self.modules, -1e9)
        self.tried_t = dict.fromkeys(self.modules, -1e9)

        # relays
        self.relay_wire = {n: tuple(w) for n, w in c["relays"].items() if w is not None}
        self.want = dict.fromkeys(self.relay_wire, False)
        self.unsure = set(self.relay_wire)              # not confirmed by the module yet
        self.refreshed = dict.fromkeys(self.relay_wire, -1e9)
        h = c["hold_to_run"]
        self.hold_s, self.refresh_s = h["hold_s"], h["refresh_s"]
        self.timed = {n for n in h["relays"] if n in self.relay_wire and self.modules[self.relay_wire[n][0]].has_timer}
        self.compared = -1e9
        self.relay_resets = 0

        # analog outputs in millivolt
        self.mv = {"heat": 0.0, "drum_speed": 0.0}
        self.mv_sent = {"heat": None, "drum_speed": None}
        self.mv_t = {"heat": -1e9, "drum_speed": -1e9}

        self.sensors = {
            "wrist": Sensor("wrist", self.wrist.read_weight, 1.0, clock),
            "bowl": Sensor("bowl", self.bowl.read_weight, 1.0, clock),
            "jug": Sensor("jug", self.jug.read_weight, 1.0, clock),
            "ir": Sensor("ir", self.ir.read_value, 1.0, clock),
            "incl": Sensor("incl", self.incl.read_value, 0.25, clock),
            "temps": Sensor("temps", self.temps.read_all, 2.0, clock),
        }
        if self.counter:
            self.sensors["counter"] = Sensor("counter", lambda r: self.counter.read_count(self.meter["input"], r), 1.0, clock)
        self._count = None                       # last counter reading
        self._pulses = 0

    # --- inputs ---------------------------------------------------------------------------------------

    def poll_inputs(self) -> None:
        now = self.clock.now()
        for name, mod in self.modules.items():
            failing = mod.stats.fails_in_a_row > 3
            if failing and now - self.tried_t[name] < 0.3:
                continue
            self.tried_t[name] = now
            try:
                bits = mod.read_inputs(0 if failing else 1)
            except ModbusError:
                continue
            t = self.clock.now()
            gap = max(0.0, t - self.read_t[name] - 0.15)
            self.read_t[name] = t
            for n, i in self.in_by_module[name]:
                v = bits[i]
                self.blind[n] += gap
                if v is not self.val[n]:
                    if self.val[n] is not None:
                        self.edges[n] += 1
                    self.changed[n] = t
                    self.blind[n] = 0.0
                    self.val[n] = v

    def fitted(self, name: str) -> bool:
        return name in self.in_wire

    def fitted_relay(self, name: str) -> bool:
        return name in self.relay_wire

    def get(self, name: str) -> bool:
        wire = self.in_wire.get(name)
        if wire is None or self.val[name] is None or self.clock.now() - self.read_t[wire[0]] > self.stale_s:
            return UNSAFE[name]
        return self.val[name]

    def since(self, name: str) -> float:
        """Seconds since the input last changed."""
        return self.clock.now() - self.changed[name]

    def seen_since(self, name: str) -> float:
        """The same without the time in which the module gave no answer."""
        return self.since(name) - self.blind[name]

    def poll_sensors(self) -> None:
        now = self.clock.now()
        for s in self.sensors.values():
            failing = s.age > 1.0 and s.tried > s.t and s.t > -1e8
            if s.due(now, failing):
                s.poll()
        s = self.sensors.get("counter")
        if s and s.value is not None and s.value != self._count:
            if self._count is not None:
                step = s.value - self._count
                self._pulses += step if step >= 0 else s.value       # the module has started again from zero
            self._count = s.value

    @property
    def litres(self) -> float:
        """Water that has run through the meter since the program started."""
        pulses = self._pulses if self.counter else self.edges["water_pulse"] / 2
        return pulses / self.meter["pulses_per_l"]

    # --- relays ---------------------------------------------------------------------------------------

    def set(self, name: str, on: bool) -> None:
        """Switch a relay at once. If the module does not answer, `flush` keeps trying every scan."""
        if name not in self.relay_wire:
            return
        on = bool(on)
        if self.want[name] == on and name not in self.unsure:
            return
        self.want[name] = on
        self._send(name)

    def on(self, name: str) -> bool:
        return self.want.get(name, False)

    def _send(self, name, retries=None) -> bool:
        module, number = self.relay_wire[name]
        mod = self.modules[module]
        try:
            if self.want[name] and name in self.timed:
                mod.on_for(number, self.hold_s, retries)
            else:
                mod.set(number, self.want[name], retries)
        except ModbusError:
            self.unsure.add(name)
            return False
        self.unsure.discard(name)
        self.refreshed[name] = self.clock.now()
        return True

    def flush(self) -> None:
        """Once per scan: repeat what was not confirmed, refresh the dead man's switches, compare now and then."""
        now = self.clock.now()
        dead = {m for m, mod in self.modules.items() if mod.stats.fails_in_a_row > 3}
        tried = set()
        for name in sorted(self.unsure, key=lambda n: self.want[n]):          # switching off comes first
            m = self.relay_wire[name][0]
            if m in dead:
                if m in tried or now - self.refreshed.get("try " + m, -1e9) < 0.3:
                    continue
                self.refreshed["try " + m] = now
            tried.add(m)
            self._send(name, 0)
        for name in self.timed:
            if self.want[name] and name not in self.unsure and now - self.refreshed[name] >= self.refresh_s \
                    and self.relay_wire[name][0] not in dead:
                self._send(name, 1)
        for ch in self.mv:
            if self.mv[ch] != self.mv_sent[ch] or now - self.mv_t[ch] > 3.0:
                self._send_mv(ch, 0)
        if now - self.compared > 2.0 and not self.unsure:
            self.compared = now
            self._compare(dead)

    def _compare(self, dead) -> None:
        """Has a module lost its memory (power dip) or is a contact in another state than ordered?"""
        for m, mod in self.modules.items():
            if m in dead:
                continue
            try:
                states = mod.read_relays(0)
            except ModbusError:
                continue
            for n, (module, number) in self.relay_wire.items():
                if module == m and states[number - 1] != self.want[n]:
                    self.unsure.add(n)
                    self.relay_resets += 1

    def set_mv(self, channel: str, mv: float) -> None:
        mv = round(min(max(mv, 0.0), 10000.0))
        if mv != self.mv[channel]:
            self.mv[channel] = mv
            self._send_mv(channel, None)

    def _send_mv(self, channel, retries) -> None:
        self.mv_t[channel] = self.clock.now()
        if self.analog.stats.fails_in_a_row > 3 and retries is None:
            retries = 0
        try:
            self.analog.set_mv(self.analog_ch[channel], self.mv[channel], retries)
            self.mv_sent[channel] = self.mv[channel]
        except ModbusError:
            self.mv_sent[channel] = None

    # --- health ---------------------------------------------------------------------------------------

    def devices(self) -> dict:
        return {**self.modules, "analog": self.analog, "wrist_scale": self.wrist, "bowl_scale": self.bowl,
                "jug_scale": self.jug,
                "food_ir": self.ir, "drum_angle": self.incl, "temps": self.temps,
                **({"counter": self.counter} if self.counter else {})}
