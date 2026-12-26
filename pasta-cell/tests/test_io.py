"""Process image: stale inputs are unsafe, dangerous relays open by themselves, water is counted correctly."""

import pytest

from pasta_cell import config
from pasta_cell.io import UNSAFE, Io
from pasta_cell.sim.clock import VirtualClock
from pasta_cell.sim.emulators import build
from pasta_cell.sim.world import Truth, Wiring, World


@pytest.fixture
def make(wire):
    def f(overrides=None, wiring=None):
        cfg = config.load(overrides=overrides)
        world = World(cfg.machine, 1, wiring or Wiring(), Truth())
        clock = VirtualClock(world)
        slaves = build(world)
        wires = {n: wire(*s.values(), clock=clock) for n, s in slaves.items()}
        io = Io(cfg, {n: w.master for n, w in wires.items()}, clock)

        def scans(seconds):
            end = clock.now() + seconds
            while clock.now() < end:
                io.poll_inputs()
                io.poll_sensors()
                io.flush()
                clock.sleep(0.1)
        return io, world, slaves, scans, wires
    return f


def test_nothing_read_yet_means_unsafe(make):
    io, *_ = make()
    for name, unsafe in UNSAFE.items():
        if io.fitted(name):
            assert io.get(name) is unsafe


def test_input_goes_unsafe_when_the_module_is_silent(make):
    io, world, slaves, scans, _ = make()
    scans(1)
    assert io.get("safety_ok") and io.get("door_closed") and io.get("flap_locked")
    slaves["process"][21].dead = True
    scans(0.3)
    assert io.get("safety_ok")                                  # one lost reply does not stop the machine
    scans(0.6)
    assert not io.get("safety_ok") and not io.get("door_closed") and not io.get("flap_locked")
    slaves["process"][21].dead = False
    scans(0.6)
    assert io.get("safety_ok")


def test_heat_relay_opens_when_the_program_stops_talking(make):
    io, world, _, scans, wires = make()
    scans(0.5)
    io.set("heat", True)
    scans(10)
    assert world.out["heat"]                                    # refreshed all the time
    wires["process"].bus.cut = True
    scans(2.3)
    assert not world.out["heat"]


def test_every_dangerous_relay_is_on_a_timer(make):
    io, *_ = make()
    for name in ("heat", "water", "drum_up", "drum_down", "drum_run", "to_park", "to_wash", "brake_release"):
        assert name in io.timed


def test_command_that_got_lost_is_repeated(make):
    io, world, slaves, scans, wires = make()
    scans(0.3)
    io.set("water", True)
    wires["process"].bus.cut = True
    io.set("water", False)                                      # nobody hears this
    assert "water" in io.unsure
    wires["process"].bus.cut = False
    scans(0.5)
    assert not world.out["water"] and not io.unsure


def test_relay_module_that_restarted_gets_its_state_back(make):
    io, world, slaves, scans, _ = make()
    scans(0.3)
    io.set("door_unlock", True)
    slaves["process"][22].lose_power()
    slaves["process"][22].dead = False
    assert not world.out["door_unlock"]
    scans(3)
    assert world.out["door_unlock"] and io.relay_resets > 0


def test_water_by_counter_module(make):
    io, world, slaves, scans, _ = make()
    world.litres = 6.5                                          # the counter does not start at zero
    scans(3)
    assert io.litres == 0
    world.litres += 0.7
    scans(3)
    assert abs(io.litres - 0.7) < 0.01
    slaves["sensors"][36].base = world.litres                   # the module has restarted: counts from 0 again
    world.litres += 0.3
    scans(3)
    assert abs(io.litres - 1.0) < 0.01


def test_water_by_pulses_on_an_input(make):
    io, world, _, scans, _ = make({"control": {"water_meter": {"source": "input", "pulses_per_l": 20}}},
                                  Wiring(counter=False, pulses_per_l=20))
    scans(0.5)
    for _ in range(100):                                        # 6 l/min for 10 s
        world.litres += 0.01
        scans(0.1)
    assert abs(io.litres - 1.0) <= 0.06


def test_analog_output_is_repeated(make):
    io, world, slaves, scans, _ = make()
    scans(0.3)
    io.set_mv("heat", 5000)
    slaves["process"][23]._set(0, 0)                            # it forgot
    scans(4)
    assert world.heat_mv == 5000
