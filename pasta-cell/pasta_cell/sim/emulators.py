"""Modbus slaves that behave like the purchased parts, connected to the simulated world.

The register numbers in this file are written out by hand and NOT taken from config/devices/*.yaml:
if the driver and the emulator read the same file, a wrong number would go unnoticed in both.
"""

import struct


class Illegal(Exception):
    def __init__(self, code):
        self.code = code


class Slave:
    """Function codes 1 to 6, 15 and 16. Subclasses provide the bits and registers."""

    latency = 0.003

    def __init__(self, world, addr):
        self.world, self.addr = world, addr
        self.dead = False                   # fault: never answers again
        self.log = None

    def alive(self, t) -> bool:
        return self.world.mains and not self.dead

    def answer(self, frame: bytes, t: float) -> bytes | None:
        """frame without CRC -> reply without CRC"""
        if not self.alive(t):
            return None
        fc = frame[1]
        try:
            if fc in (1, 2, 3, 4):
                start, n = struct.unpack(">HH", frame[2:6])
                if fc < 3:
                    bits = self.read_bits(fc, start, n, t)
                    data = bytearray((n + 7) // 8)
                    for i, b in enumerate(bits):
                        if b:
                            data[i // 8] |= 1 << (i % 8)
                    return frame[:2] + bytes((len(data),)) + bytes(data)
                regs = self.read_regs(fc, start, n, t)
                return frame[:2] + bytes((2 * n,)) + struct.pack(f">{n}H", *(int(r) & 0xFFFF for r in regs))
            if fc == 5:
                reg, val = struct.unpack(">HH", frame[2:6])
                self.write_bit(reg, val, t)
                return frame[:6]
            if fc == 6:
                reg, val = struct.unpack(">HH", frame[2:6])
                self.write_regs(reg, [val], t)
                return frame[:6]
            if fc == 15:
                start, n, _ = struct.unpack(">HHB", frame[2:7])
                data = frame[7:]
                self.write_bits(start, [bool(data[i // 8] >> (i % 8) & 1) for i in range(n)], t)
                return frame[:6]
            if fc == 16:
                start, n, _ = struct.unpack(">HHB", frame[2:7])
                self.write_regs(start, list(struct.unpack(f">{n}H", frame[7:7 + 2 * n])), t)
                return frame[:6]
            raise Illegal(1)
        except Illegal as e:
            return bytes((frame[0], fc | 0x80, e.code))

    def read_bits(self, fc, start, n, t):
        raise Illegal(1)

    def read_regs(self, fc, start, n, t):
        raise Illegal(1)

    def write_bit(self, reg, val, t):
        raise Illegal(1)

    def write_bits(self, start, bits, t):
        raise Illegal(1)

    def write_regs(self, start, vals, t):
        raise Illegal(1)


def _s16(v):
    return int(max(-32768, min(32767, round(v)))) & 0xFFFF


def _s32(v):
    v = int(round(v)) & 0xFFFFFFFF
    return v >> 16, v & 0xFFFF


class StepperSlave(Slave):
    """Drive with PR mode. After power-up it has forgotten pulses per revolution, position and reference."""

    latency = 0.002
    POWER_UP_PPR = 4000

    def __init__(self, world, addr, motor, pump=None):
        super().__init__(world, addr)
        self.motor, self.pump = motor, pump
        self.reset()
        self._was_on = True

    def reset(self):
        self.ppr = self.POWER_UP_PPR
        self.path = [0, 0, 0, 60, 100, 100]
        self.home_mode, self.home_fast, self.home_slow = 0, 60, 30
        self.current = 50

    def alive(self, t):
        on = super().alive(t) and self.motor.answers(t)
        if not on:
            self._was_on = False
        elif not self._was_on:
            self._was_on = True
            self.reset()
        return on

    def _get(self, reg, t):
        m = self.motor
        if reg == 0x0001:
            return self.ppr
        if reg == 0x000F:
            return int(m.enabled)
        if reg == 0x0179:
            sensor = False
            return int(bool(sensor))
        if reg == 0x0191:
            return self.current
        if reg == 0x1003:
            return m.status_word(t)
        if reg == 0x2203:
            return m.alarm
        if reg == 0x600A:
            return self.home_mode
        if reg == 0x600F:
            return self.home_fast
        if reg == 0x6010:
            return self.home_slow
        if 0x6200 <= reg <= 0x6205:
            return self.path[reg - 0x6200]
        if reg in (0x602C, 0x602D):
            return _s32(m.pos * self.ppr)[reg - 0x602C]
        raise Illegal(2)

    def read_regs(self, fc, start, n, t):
        if fc != 3:
            raise Illegal(1)
        return [self._get(start + i, t) for i in range(n)]

    def write_regs(self, start, vals, t):
        for i, v in enumerate(vals):
            self._set(start + i, v, t)

    def _set(self, reg, v, t):
        m = self.motor
        if reg == 0x0001:
            if not 200 <= v <= 51200:
                raise Illegal(3)
            self.ppr = v
        elif reg == 0x000F:
            m.enabled = bool(v)
            if not v:
                m.stop(t)
        elif reg == 0x0191:
            self.current = v
            m.soft = v < 20
        elif reg == 0x1801:
            if v == 0x1111 and m.motor_power:
                m.alarm = 0
                m.stall_t = 0.0
        elif reg == 0x600A:
            self.home_mode = v
        elif reg == 0x600F:
            self.home_fast = v
        elif reg == 0x6010:
            self.home_slow = v
        elif 0x6200 <= reg <= 0x6205:
            self.path[reg - 0x6200] = v
        elif reg == 0x6002:
            self._trigger(v, t)
        else:
            raise Illegal(2)

    def _trigger(self, v, t):
        m, w = self.motor, self.world
        if v == 0x010:
            mode, hi, lo, rpm, acc, dec = self.path
            target = hi << 16 | lo
            if target & 0x80000000:
                target -= 1 << 32
            revs = target / self.ppr
            if mode & 0xF != 1:
                return
            if mode & 0xC0:
                revs += m.pos
            k = 1000.0 / 60.0 * 1000.0                          # ms per 1000 rpm -> rev/s2
            w.tell("motion_command", drive=m.name, moves=m.holding and abs(revs - m.pos) > 1e-4)
            m.start(t, revs, max(rpm, 1) / 60.0, k / max(acc, 1), k / max(dec, 1))
        elif v == 0x020:
            w.tell("motion_command", drive=m.name, moves=m.holding)
            m.home(t, bool(self.home_mode & 1), max(self.home_fast, 1) / 60.0, max(self.home_slow, 1) / 60.0)
        elif v == 0x021:
            m.zero_here()
        elif v == 0x040:
            m.stop(t)
        else:
            raise Illegal(3)


class RelaySlave(Slave):
    """8 relays, 8 inputs, relay timers. `hung` = the processor stopped, relays stay as they are."""

    latency = 0.004

    def __init__(self, world, addr, relays, inputs):
        super().__init__(world, addr)
        self.names, self.inputs = relays, inputs
        self.timer = [None] * 8
        world.observers.append(self)

    def on_event(self, world, kind, data):
        pass

    def on_step(self, world, dt):
        if not world.mains:
            self.timer = [None] * 8
        elif not getattr(self, "hung", False):
            for i, end in enumerate(self.timer):
                if end is not None and world.t >= end:
                    self.timer[i] = None
                    self._put(i, False)

    def _put(self, i, on):
        name = self.names[i]
        if name:
            self.world.out[name] = on

    def _is(self, i):
        return bool(self.names[i] and self.world.out[self.names[i]])

    def lose_power(self):
        self.dead = True
        self.timer = [None] * 8
        for i in range(8):
            self._put(i, False)

    def read_bits(self, fc, start, n, t):
        if start + n > 8:
            raise Illegal(2)
        if fc == 1:
            return [self._is(i) for i in range(start, start + n)]
        return [bool(self.inputs[i]()) if self.inputs[i] else False for i in range(start, start + n)]

    def write_bit(self, reg, val, t):
        if reg < 8:
            if val not in (0x0000, 0xFF00):
                raise Illegal(3)
            self.timer[reg] = None
            self._put(reg, val == 0xFF00)
        elif 0x0200 <= reg < 0x0208 and self.world.wiring.relay_timers:
            if not 1 <= val <= 0x7FFF:
                raise Illegal(3)
            self.timer[reg - 0x0200] = t + val * 0.1
            self._put(reg - 0x0200, True)
        else:
            raise Illegal(2)

    def write_bits(self, start, bits, t):
        if start + len(bits) > 8:
            raise Illegal(2)
        for i, b in enumerate(bits):
            self.timer[start + i] = None
            self._put(start + i, b)


class AnalogSlave(Slave):
    latency = 0.004

    def __init__(self, world, addr):
        super().__init__(world, addr)
        self.mv = [0] * 8

    def lose_power(self):
        self.dead = True
        self._set(0, 0)
        self._set(1, 0)

    def _set(self, i, v):
        self.mv[i] = v
        if i == 0:
            self.world.heat_mv = v
        elif i == 1:
            self.world.speed_mv = v

    def read_regs(self, fc, start, n, t):
        if fc != 3 or start + n > 8:
            raise Illegal(2)
        return self.mv[start:start + n]

    def write_regs(self, start, vals, t):
        if start + len(vals) > 8:
            raise Illegal(2)
        if any(v > 10000 for v in vals):
            raise Illegal(3)
        for i, v in enumerate(vals):
            self._set(start + i, v)


class WeightSlave(Slave):
    def __init__(self, world, addr, sensor):
        super().__init__(world, addr)
        self.sensor = sensor

    def read_regs(self, fc, start, n, t):
        if fc != 3 or start + n > 3:
            raise Illegal(2)
        g = self.world.read_sensor(self.sensor)
        hi, lo = _s32(g * 10)
        status = (1 if self.world.is_settled(self.sensor) else 0) | (4 if self.world.fault.get(self.sensor + "_error") else 0)
        return [hi, lo, status][start:start + n]


class ReadingSlave(Slave):
    def __init__(self, world, addr, sensor, per_unit):
        super().__init__(world, addr)
        self.sensor, self.per_unit = sensor, per_unit

    def read_regs(self, fc, start, n, t):
        if fc != 3 or start + n > 2:
            raise Illegal(2)
        return [_s16(self.world.read_sensor(self.sensor) * self.per_unit), 0][start:start + n]


class CounterSlave(Slave):
    """32-bit counters, high word first, from register 16. Loses its counts with the supply."""

    def __init__(self, world, addr):
        super().__init__(world, addr)
        self.base = 0.0

    def alive(self, t):
        if not self.world.mains:
            self.base = self.world.litres
        return super().alive(t) and self.world.wiring.counter

    def read_regs(self, fc, start, n, t):
        if fc != 3 or start < 16 or start + n > 36:
            raise Illegal(2)
        regs = [0] * 20
        regs[0:2] = _s32((self.world.litres - self.base) * self.world.wiring.pulses_per_l)
        return regs[start - 16:start - 16 + n]


class TemperatureSlave(Slave):
    def read_regs(self, fc, start, n, t):
        if fc != 4 or start + n > 4:
            raise Illegal(2)
        w = self.world
        vals = [w.read_sensor("air"), w.read_sensor("product"), w.read_sensor("water"), w.read_sensor("bath")]
        broken = w.fault.get("temp_broken", ())
        return [0x8000 if v is None or i in broken else _s16(v * 10) for i, v in enumerate(vals)][start:start + n]


def build(world) -> dict[str, dict[int, Slave]]:
    """All devices of docs/spec.md section 5, per bus."""
    w = world

    def pulse():
        return not w.wiring.counter and int(w.litres * w.wiring.pulses_per_l * 2) % 2 == 1

    def turning():                                              # four marks on the drum
        return w.wiring.turn_sensor and int(w.drum.turned * 8) % 2 == 1

    def wheel_home():
        i, err = w.pocket_at(0)
        return i == 0 and abs(err) < 2.5 and "wheel_home_dead" not in w.fault


    button = w.buttons = {"reset": False, "stop": False}
    relay_a = RelaySlave(
        w, 21, ["drum_up", "drum_down", "drum_run", "drum_reverse", "heat", "water", "to_park", "to_wash"],
        [lambda: w.chain, lambda: not w.door_open, lambda: w.trough_at_wash, lambda: w.trough_at_park, wheel_home,
         lambda: w.heat_loop, None, lambda: w.flap_says_locked])
    relay_b = RelaySlave(
        w, 22, ["ready_light", "beeper", "alarm_light", "door_unlock", "brake_release", "permit_heat",
                "permit_motion", "flap_unlock"],
        [lambda: w.pumps["cream"].tank < 600, lambda: w.pumps["tomato"].tank < 600, lambda: button["reset"],
         lambda: button["stop"], lambda: w.trough_water > 1500, turning,
         lambda: w.heat_w > 200, pulse])
    relay_c = RelaySlave(
        w, 24, ["lid_left_open", "lid_left_close", "lid_right_open", "lid_right_close", "bath_heat", "bath_water", None, None],
        [lambda: w.lid_switch("left", "open"), lambda: w.lid_switch("left", "closed"),
         lambda: w.lid_switch("right", "open"), lambda: w.lid_switch("right", "closed"),
         lambda: w.bath_level and "bath_level_dead" not in w.fault, lambda: not w.flap_open,
         lambda: w.pump_door_switch, lambda: w.bath_high or "bath_high_stuck" in w.fault])
    motion = [StepperSlave(w, 1, w.x), StepperSlave(w, 2, w.y), StepperSlave(w, 3, w.z), StepperSlave(w, 4, w.tilt),
              StepperSlave(w, 5, w.wheel), StepperSlave(w, 9, w.grip)]
    process = [StepperSlave(w, 11 + i, p.motor, p) for i, p in enumerate(w.pumps.values())]
    process += [relay_a, relay_b, AnalogSlave(w, 23), relay_c]
    sensors = [WeightSlave(w, 31, "wrist"), WeightSlave(w, 32, "bowl"), ReadingSlave(w, 33, "ir", 10),
               ReadingSlave(w, 34, "incl", 100), TemperatureSlave(w, 35), CounterSlave(w, 36),
               WeightSlave(w, 37, "jug")]
    return {name: {s.addr: s for s in slaves}
            for name, slaves in (("motion", motion), ("process", process), ("sensors", sensors))}


NAMES = {"x": ("motion", 1), "y": ("motion", 2), "z": ("motion", 3), "tilt": ("motion", 4), "wheel": ("motion", 5),
         "grip": ("motion", 9), "cream": ("process", 11), "tomato": ("process", 12), "spice": ("process", 13),
         "brine": ("process", 14), "relay_c": ("process", 24), "relay_a": ("process", 21),
         "relay_b": ("process", 22), "analog": ("process", 23), "wrist_scale": ("sensors", 31),
         "bowl_scale": ("sensors", 32), "food_ir": ("sensors", 33), "drum_angle": ("sensors", 34),
         "temps": ("sensors", 35), "counter": ("sensors", 36), "jug_scale": ("sensors", 37)}
