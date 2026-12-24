"""Orders cooked through real Modbus frames: controller -> bytes -> fake devices -> simulated machine."""
import random
import struct
from pathlib import Path

import pytest
from helpers import DT
from morano import config
from morano.controller import Controller
from morano.modbus import BusError, ModbusHal, Rtu, TYPES, crc, load_wiring
from morano.sim import Sim

WIRING = load_wiring(Path(__file__).parent.parent / "morano" / "wiring.toml")


class FakeBus:
    """Answers like the devices on one RS485 line, from what the simulated machine is doing."""

    def __init__(self, name, sim, noise=0.0, seed=1):
        self.sim, self.buf, self.rng, self.noise, self.cut = sim, b"", random.Random(seed), noise, False
        self.by = {}
        for tag, t in WIRING["tag"].items():
            d = WIRING["device"][t["device"]]
            if d["bus"] == name:
                for way in ("read", "write"):
                    if way in t:
                        kind = "bit" if t[way]["as"] == "bit" else "reg"
                        key = (d["unit"], way, kind, t[way].get("fn", t[way].get("value")), t[way]["addr"])     # value: a command word
                        assert key not in self.by, f"{tag} shares an address with {self.by.get(key)}"
                        self.by[key] = (tag, t[way])

    def reset_input_buffer(self):
        self.buf = b""

    def read(self, n):
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def write(self, f):
        assert crc(f[:-2]) == f[-2:]
        if self.cut:
            return
        unit, fn, addr = struct.unpack(">BBH", f[:4])
        if fn in (1, 2, 3, 4):
            kind = "bit" if fn < 3 else "reg"
            default = 2 if kind == "bit" else 3
            tag, r = self.by.get((unit, "read", kind, fn, addr)) or self.by[(unit, "read", kind, None, addr)]
            assert r.get("fn", default) == fn
            v = self.sim.get(tag) if tag != "heartbeat" else 0
            if kind == "bit":
                body = bytes([1, int(bool(v))])
            else:
                raw = (r["mask"] if v else 0) if "mask" in r else v * r.get("per_unit", 1)
                data = struct.pack(TYPES[r["as"]], raw if r["as"] == "float32" else round(raw))
                body = bytes([len(data)]) + data
        elif fn == 5:
            tag, _ = self.by[(unit, "write", "bit", None, addr)]
            if tag != "heartbeat":
                self.sim.set(tag, f[4:6] == b"\xff\x00")
            body = f[2:6]
        else:
            word = struct.unpack(">H", f[7:9])[0]
            if (unit, "write", "reg", None, addr) in self.by:
                tag, w = self.by[(unit, "write", "reg", None, addr)]
                self.sim.set(tag, struct.unpack(TYPES[w["as"]], f[7:-2])[0] / w.get("per_unit", 1))
            elif (unit, "write", "reg", word, addr) in self.by:     # a command word; otherwise it means "go"
                self.sim.set(self.by[(unit, "write", "reg", word, addr)][0], True)
            body = f[2:6]
        r = bytes([unit, fn]) + body
        r += crc(r)
        if self.rng.random() < self.noise:                          # interference on the cable
            i = self.rng.randrange(2, len(r))
            r = r[:i] + bytes([r[i] ^ 0x10]) + r[i + 1:]
        self.buf = r


def rig(noise=0.0):
    cfg = config.load()
    sim = Sim(cfg.machine)
    buses = {}

    def open_port(name, _):
        buses[name] = FakeBus(name, sim, noise)
        return buses[name]
    hal = ModbusHal(WIRING, open_port, allow_unchecked=True)
    hal.poll()
    return sim, hal, Controller(hal, cfg, clock=lambda: sim.t), buses


def drive(sim, hal, ctl, seconds, until=lambda: False):
    end = sim.t + seconds
    while sim.t < end and not until():
        hal.poll()
        ctl.tick()
        sim.step(0.1)
    return until()


def test_crc_matches_the_standard_example():
    assert crc(bytes.fromhex("010300000001")) == bytes.fromhex("840a")


@pytest.mark.parametrize("noise", [0.0, 0.002])
def test_two_dishes_over_the_bus(noise):
    sim, hal, ctl, _ = rig(noise)
    ctl.place("alfredo")
    ctl.place("ravioli_rosa")
    assert drive(sim, hal, ctl, 900, lambda: len(sim.served) == 2), (ctl.alerts, hal.down)
    assert sim.violations == []
    assert all(f.peak_c > 80 and f.scorch < 1 for _, _, f in sim.served)


def test_a_cut_cable_stops_the_machine():
    sim, hal, ctl, buses = rig()
    ctl.place("alfredo")
    drive(sim, hal, ctl, 100)
    buses["sensors"].cut = True
    hal.poll()
    ctl.tick()
    assert hal.get("safety.ok") is False and "safety" in ctl.alerts


def test_commands_are_sent_once_and_sent_again_after_a_break():
    _, hal, _, buses = rig()
    sent, real = [], buses["sensors"].write
    buses["sensors"].write = lambda f: (sent.append(f), real(f))
    for _ in range(5):
        hal.set("A.drum.rpm", 18)
    assert len(sent) == 1
    buses["sensors"].cut = True
    hal.poll()
    buses["sensors"].cut = False
    hal.poll()
    sent.clear()
    hal.set("A.drum.rpm", 18)
    assert len(sent) == 1


def test_emergency_stop_in_mid_dish_then_cooks_again_over_the_bus():
    sim, hal, ctl, _ = rig()
    ctl.place("alfredo")
    drive(sim, hal, ctl, 170)
    sim.safety_ok = False
    drive(sim, hal, ctl, 5)
    assert not sim.shuttle.homed and not sim.lanes["A"].basket.homed
    sim.safety_ok = True
    for n in ("A", "B"):
        sim.staff_clean(n)
    drive(sim, hal, ctl, 3)
    for n in ("A", "B"):
        ctl.reset_lane(n)
    assert drive(sim, hal, ctl, 900, lambda: sim.served), (ctl.alerts, hal.down)
    assert sim.violations == [] and sim.shuttle.homed


def test_refuses_to_start_with_unchecked_registers():
    with pytest.raises(SystemExit):
        ModbusHal(WIRING, lambda n, b: None)


def test_garbage_is_never_believed():
    class Port:
        def write(self, f): pass
        def read(self, n): return b"\x01\x03\x02\x00\x99\x00\x00"[:n]
    with pytest.raises(BusError):
        Rtu(Port()).read_regs(1, 3, 0)
