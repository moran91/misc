"""Drivers and register maps, against the emulated parts of the simulated machine."""

import copy
from pathlib import Path

import pytest
import yaml
from conftest import MemorySlave

from pasta_cell import config
from pasta_cell.bus import DeviceException, ModbusError
from pasta_cell.devices import (AnalogModule, CounterModule, MapError, ReadingDevice, RegMap, RelayModule, StepperDrive,
                                TemperatureModule, WeightTransmitter)
from pasta_cell.sim.clock import VirtualClock
from pasta_cell.sim.emulators import build
from pasta_cell.sim.ptybus import Noise
from pasta_cell.sim.world import Truth, Wiring, World

MAPS = Path(config.DEFAULT_DIR) / "devices"


def regmap(name, **change):
    data = yaml.safe_load((MAPS / f"{name}.yaml").read_text())
    for k, v in change.items():
        data[k] = v
    return RegMap(name, data)


@pytest.fixture
def hw(wire):
    """The emulated devices with a master per bus, without the control program. All motors have power."""
    cfg = config.load()
    world = World(cfg.machine, 1, Wiring(permits=False), Truth())
    clock = VirtualClock(world)
    slaves = build(world)
    w = {n: wire(*s.values(), clock=clock) for n, s in slaves.items()}
    clock.sleep(3.0)
    w["world"], w["clock"] = world, clock
    return w


# --- register maps ------------------------------------------------------------------------------------


def test_every_map_loads_and_says_whether_it_was_verified():
    for f in MAPS.glob("*.yaml"):
        m = RegMap.load(f)
        assert m.verified is False, "set to true only after a check against the manual AND a test on the part"
        assert "NOT VERIFIED" in f.read_text()


@pytest.mark.parametrize("change, text", [
    ({"kind": "toaster"}, "unknown kind"), ({"verified": None}, "verified"), ({"read_function": 5}, "read_function"),
    ({"registers": {"status": {"addr": 1}}}, "missing"),
])
def test_bad_maps_are_refused(change, text):
    with pytest.raises(MapError, match=text):
        regmap("stepper_pr", **change)


def test_32_bit_values_in_both_word_orders(wire):
    s = MemorySlave(1)
    w = wire(s)
    data = yaml.safe_load((MAPS / "stepper_pr.yaml").read_text())
    data["registers"] = {k: {**r, "addr": i * 2} for i, (k, r) in enumerate(data["registers"].items())}
    for order in ("hi_lo", "lo_hi"):
        d = copy.deepcopy(data)
        d["registers"]["position"]["order"] = order
        drive = StepperDrive("x", w.master, 1, RegMap("m", d))
        at = d["registers"]["position"]["addr"]
        for value in (0, 1, -1, 70000, -70000, 2**31 - 1, -2**31):
            drive.write("position", value)
            assert drive.read("position") == value
            raw = value & 0xFFFFFFFF
            assert s.holding[at:at + 2] == ([raw >> 16, raw & 0xFFFF] if order == "hi_lo" else [raw & 0xFFFF, raw >> 16])
        with pytest.raises(MapError):
            drive.write("position", 2**31)


# --- stepper ------------------------------------------------------------------------------------------


def awake(hw, name="x", addr=1, bus="motion"):
    d = StepperDrive(name, hw[bus].master, addr, regmap("stepper_pr"))
    d.configure()
    d.enable()
    return d


def until_still(hw, d, limit=60):
    hw["clock"].sleep(0.15)                          # the "running" bit comes a little after the start command
    t = hw["clock"].now()
    while d.read_status().running:
        hw["clock"].sleep(0.05)
        assert hw["clock"].now() - t < limit


def test_homing_and_moving(hw):
    x, world = awake(hw), hw["world"]
    assert not x.read_status().homed
    x.start_homing(False, 200, 40)
    until_still(hw, x)
    assert x.read_status().homed and abs(world.x.mech) < 0.05
    x.move_to(5.5, 400, 16)
    hw["clock"].sleep(0.2)
    assert x.read_status().running
    until_still(hw, x)
    assert abs(x.read_position() - 5.5) < 0.001 and abs(world.x.mech - 5.5 * 90) < 0.05


def test_a_start_command_sent_twice_moves_once(hw):
    """Lost replies are repeated: with absolute targets that is harmless."""
    pump = awake(hw, "tomato", 12, "process")
    bus = hw["process"].bus
    bus.noise = Noise(lose=0.4, addrs={12})
    hw["process"].master.retries = 10
    start = pump.read_position()
    for i in range(1, 11):
        pump.move_to(start + 0.5 * i, 200, 8)
        until_still(hw, pump)
    bus.noise = None
    assert abs(pump.read_position() - start - 5.0) < 0.002
    assert hw["process"].master.stat(12).retried_ok > 5


def test_quick_stop_and_alarm(hw):
    z, world = awake(hw, "z", 3), hw["world"]
    world.out["brake_release"] = True
    z.move_to(z.read_position() - 10, 600, 10)
    hw["clock"].sleep(0.6)
    z.quick_stop()
    until_still(hw, z, 1)
    here = z.read_position()
    hw["clock"].sleep(1)
    assert z.read_position() == here
    world.z.blocked = True
    z.move_to(here - 5, 600, 10)
    hw["clock"].sleep(2)
    assert z.read_status().fault and z.read_alarm()
    world.z.blocked = False
    z.clear_alarm()
    assert not z.read_status().fault


def test_drive_forgets_everything_with_its_supply(hw):
    x, world = awake(hw), hw["world"]
    x.start_homing(False, 300, 40)
    until_still(hw, x)
    world.estop = True
    hw["clock"].sleep(1)
    with pytest.raises(ModbusError):
        x.read_status()
    world.estop = False
    hw["clock"].sleep(4)
    st = x.read_status()
    assert not st.homed and x.read("pulses_per_rev") != x.ppr


def test_target_outside_the_counter_is_refused(hw):
    x = awake(hw)
    with pytest.raises(ValueError):
        x.move_to(300000, 100, 10)


def test_a_part_with_other_registers_needs_only_another_map(wire):
    """The same driver code works a drive whose registers all lie elsewhere."""
    s = MemorySlave(4)
    data = yaml.safe_load((MAPS / "stepper_pr.yaml").read_text())
    data["registers"] = {k: {**r, "addr": 100 + 3 * i} for i, (k, r) in enumerate(data["registers"].items())}
    data["path0_layout"] = ["velocity_rpm", "position_lo", "position_hi", "mode", "decel_ms", "accel_ms"]
    d = StepperDrive("z", wire(s).master, 4, RegMap("other", data))
    d.move_to(2.0, 300, 10)
    at = data["registers"]["path0_mode"]["addr"]
    assert s.holding[at:at + 6] == [300, 20000, 0, 1, 1667, 1667]
    assert s.holding[data["registers"]["trigger"]["addr"]] == data["values"]["run_path0"]


# --- modules ------------------------------------------------------------------------------------------


def test_relays_and_their_timers(hw):
    m = RelayModule("a", hw["process"].master, 21, regmap("relay8_di8"))
    out, clock = hw["world"].out, hw["clock"]
    m.set(1, True)
    assert out["drum_up"] and m.read_relays()[0]
    m.set(1, False)
    assert not out["drum_up"]
    m.on_for(5, 2.0)
    clock.sleep(1.5)
    m.on_for(5, 2.0)                                # repeated in time: stays on
    clock.sleep(1.5)
    assert out["heat"]
    clock.sleep(0.7)
    assert not out["heat"]                          # nobody repeated it: off by itself
    m.set_all([False] * 7 + [True])
    assert out["to_wash"]
    assert m.read_inputs()[0] is True               # safety chain


def test_analog_output(hw):
    m = AnalogModule("o", hw["process"].master, 23, regmap("analog_out8"))
    m.set_mv(1, 4321.4)
    m.set_mv(2, 99999)
    assert (hw["world"].heat_mv, hw["world"].speed_mv) == (4321, 10000)


def test_scales(hw):
    world, clock = hw["world"], hw["clock"]
    s = WeightTransmitter("w", hw["sensors"].master, 31, regmap("weight_transmitter"))
    world.wrist_zero = -12.3
    clock.sleep(2)
    w = s.read_weight()
    assert w.ok and w.stable and abs(w.grams + 12.3) < 2                      # negative weights work
    world.fault["wrist_error"] = True
    assert not s.read_weight().ok


def test_temperature_module_marks_broken_sensor(hw):
    m = TemperatureModule("t", hw["sensors"].master, 35, regmap("temperature_4ch"))
    hw["world"].fault["temp_broken"] = (1,)
    v = m.read_all()
    assert v[1] is None and abs(v[0] - hw["world"].air) < 1 and v[2] > 40 and v[3] > 80      # channel 4: the bath (rev C)


def test_infrared_and_angle(hw):
    world = hw["world"]
    world.drum.angle = -44.0
    hw["clock"].sleep(3)
    a = ReadingDevice("incl", hw["sensors"].master, 34, regmap("inclinometer")).read_value()
    assert abs(a + 44) < 0.5
    t = ReadingDevice("ir", hw["sensors"].master, 33, regmap("ir_thermometer")).read_value()
    assert 10 < t < 60


def test_counter_is_read_as_32_bit(wire):
    s = MemorySlave(36)
    s.holding[16:20] = [1, 2, 0, 7]
    c = CounterModule("c", wire(s).master, 36, regmap("counter_10in"))
    assert (c.read_count(1), c.read_count(2)) == (65538, 7)
    data = yaml.safe_load((MAPS / "counter_10in.yaml").read_text())
    data["counters"]["order"] = "lo_hi"
    assert CounterModule("c", wire(s).master, 36, RegMap("c", data)).read_count(1) == 131073


def test_unknown_register_is_reported_not_guessed(hw):
    with pytest.raises(DeviceException):
        hw["motion"].master.read_holding(1, 0x4444)
