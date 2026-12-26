"""Command line:

python -m pasta_cell check            read and check the configuration, list what is not verified yet
python -m pasta_cell sim              the simulated machine with its touch screen in the browser
python -m pasta_cell probe            real machine: ask every device whether it is there; nothing moves
python -m pasta_cell run              real machine: the control program
"""

import argparse
import os
import signal
import sys
import threading
import time
from pathlib import Path

from . import config


def _masters(cfg):
    from .bus import ModbusMaster
    from .bus.port import SerialPort
    out = {}
    for name, device in cfg.control["ports"].items():
        b = cfg.machine["buses"][name]
        try:
            port = SerialPort(device, b["baud"])
        except OSError as e:
            raise SystemExit(f"The adapter of the {name} bus cannot be opened: {e}\n"
                             "Is it plugged in? The names of the ports are in config/control.yaml, `ports`.") from None
        out[name] = ModbusMaster(port, name, timeout=b["timeout_ms"] / 1000)
    return out


def check(cfg) -> int:
    print("The configuration fits together.")
    for w in cfg.warnings:
        print("  hint:", w)
    bad = cfg.unverified_maps()
    if bad:
        print("Register maps that nobody has compared with the manual yet (the real machine will not start):")
        for m in bad:
            print(f"  config/devices/{m}.yaml")
    return 0


def probe(cfg) -> int:
    """Reads one register or input of every device. Never writes."""
    from .bus import ModbusError
    masters = _masters(cfg)
    dev, mach = cfg.control["devices"], cfg.machine
    todo = [(n, a["bus"], a["addr"]) for n, a in mach["axes"].items()]
    todo += [(f"pump {n}", dev["pumps"]["bus"], p["addr"]) for n, p in mach["pumps"].items()]
    todo += [(n, d["bus"], d["addr"]) for n, d in dev.items() if "addr" in d]
    missing = 0
    for name, bus, addr in todo:
        answers = []
        for what, ask in (("inputs", lambda b, a: b.read_discrete_inputs(a, 0, 8)), ("registers", lambda b, a: b.read_holding(a, 0, 1))):
            try:
                answers.append(f"{what} {ask(masters[bus], addr)}")
            except ModbusError as e:
                if "exception" in type(e).__name__.lower():
                    answers.append(f"{what}: answers, but refuses this question")
        missing += not answers
        print(f"{bus:8} {addr:3}  {name:14} {'; '.join(answers) or 'NO ANSWER'}")
    print(f"{len(todo) - missing} of {len(todo)} devices answer")
    if missing:
        print("Drives without their own logic supply answer only while the motor contactors are closed. For everything else check "
              "address, baud rate, the two bus wires and the supply.")
    return 1 if missing else 0


def run(cfg, data: str) -> int:
    bad = cfg.unverified_maps()
    if bad:
        print("The machine does not start: these register maps were written without the manual.\n"
              "Compare each with the manual of the bought part, try the part alone, then set `verified: true` in it:")
        for m in bad:
            print(f"  config/devices/{m}.yaml")
        return 2
    from .clock import RealClock
    from .machine import Machine
    from .web import serve
    Path(data).mkdir(parents=True, exist_ok=True)
    m = Machine(cfg, _masters(cfg), RealClock(), data)
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    serve(lambda: m, cfg.control["web"], till_key=os.environ.get("PASTA_TILL_KEY"))
    try:
        m.run_forever(stop)
    finally:
        m.shut_down()
        time.sleep(0.2)
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m pasta_cell", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", default=str(config.DEFAULT_DIR), help="folder with the configuration")
    p.add_argument("--recipes", help="recipe file instead of recipes.demo.yaml")
    sub = p.add_subparsers(dest="what", required=True)
    sub.add_parser("check")
    sub.add_parser("probe")
    r = sub.add_parser("run")
    r.add_argument("--data", default="/var/lib/pasta-cell", help="folder for the journal and the records")
    s = sub.add_parser("sim")
    s.add_argument("--speed", type=float, default=5.0, help="times faster than real time (default 5)")
    s.add_argument("--person", action="store_true", help="a simulated person takes bowls, loads cups and solves alarms")
    s.add_argument("--seed", type=int, default=1, help="another number gives a slightly different machine")
    s.add_argument("--port", type=int, default=8080)
    s.add_argument("--fault", help="break this at the start, for example \"bath gets cold\"")
    a = p.parse_args()
    try:
        cfg = config.load(a.config, a.recipes)
    except config.ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    if a.what == "sim":
        from .sim.live import main as sim
        for w in cfg.warnings:
            print("hint:", w)
        return sim(a.speed, a.person, a.seed, a.port, a.fault, cfg)
    return {"check": lambda: check(cfg), "probe": lambda: probe(cfg), "run": lambda: run(cfg, a.data)}[a.what]()


if __name__ == "__main__":
    raise SystemExit(main())
