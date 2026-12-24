"""python3 -m morano demo      the kitchen screen on a simulated machine, 10x speed
   python3 -m morano run       the real machine (needs pyserial and a checked wiring.toml)"""
import sys
import time
from pathlib import Path

from . import config
from .controller import Controller
from .server import serve_in_background


def demo(port=8080, speed=10, minutes=None):
    from .sim import Sim
    cfg = config.load()
    sim = Sim(cfg.machine)
    ctl = Controller(sim, cfg, clock=lambda: sim.t)
    server, lock = serve_in_background(ctl, port=port)
    print(f"Kitchen screen: http://127.0.0.1:{server.server_port}  (simulated machine, {speed}x speed)")
    end = minutes and time.monotonic() + minutes * 60
    while not end or time.monotonic() < end:
        with lock:
            for _ in range(speed):
                ctl.tick()
                sim.step(0.1)
        time.sleep(0.1)


def run():
    from .modbus import ModbusHal, Watchful, load_wiring, serial_port
    cfg = config.load()
    hal = ModbusHal(load_wiring(Path(__file__).parent / "wiring.toml"), serial_port)
    hal.poll()
    ctl = Controller(hal, cfg, clock=time.monotonic)
    ctl.stop_all(know_food=False)            # nothing moves until someone has looked inside and pressed reset
    _, lock = serve_in_background(ctl)
    loop = Watchful(hal, ctl)
    while True:
        with lock:
            loop.step()
        time.sleep(0.002)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    {"demo": demo, "run": run}.get(what, lambda: print(__doc__))()
