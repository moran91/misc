"""The simulated machine to click on: the same emulators and the same control program as in the tests, slowed down to
(a multiple of) real time. Only the page "/hands" is extra: it plays the person who stands at the machine."""

import random
import threading
import time

from ..web import serve
from .faults import FAULTS
from .operator import Person
from .rig import Rig


class Live:
    def __init__(self, speed=5.0, person=False, seed=1, data_dir=None, cfg=None):
        self.speed, self.lock = speed, threading.RLock()
        self.rig = rig = Rig(seed=seed, data_dir=data_dir, cfg=cfg)
        rig.fill_everything()
        rig.machine.content.set_clean()
        self.person = rig.person = Person(rig, random.Random(seed)) if person else None
        self.actions = []

    # Buttons of the page /hands. They run in the thread of the simulation.
    def hands(self, name: str, args):
        if name == "state":
            w = self.rig.world
            return {"t": round(w.t), "speed": self.speed, "door": "open" if w.door_open else "closed", "estop": w.estop, "flap": "open" if w.flap_open else "locked" if w.bolt else "unlocked",
                    "power": w.mains, "person": self.person is not None,
                    "relay": round(w.pot_display), "loop": bool(w.heat_loop), "technician": w.technician_here, "electrician": w.electrician_here,
                    "wall": round(w.drum.wall), "faults": sorted(FAULTS), "broken": sorted(map(str, w.fault)),
                    "rules": [f"{t} s, rule {r}: {x}" for t, r, x in self.rig.monitor.found]}
        self.actions.append((name, args or {}))
        return {"ok": True}

    def _do(self, name, args) -> None:
        rig, w = self.rig, self.rig.world
        if name == "take":
            if w.open_flap():
                rig.later(1.0, lambda rig: w.take_bowl())
                rig.later(2.0, lambda rig: w.close_flap())
        elif name == "bowl":
            if w.open_flap():
                rig.later(1.0, lambda rig: w.put_bowl(rig.make_bowl()))
                rig.later(2.0, lambda rig: w.close_flap())
        elif name == "flap":
            w.close_flap() if w.flap_open else w.open_flap()
        elif name == "estop":
            w.estop = not w.estop
        elif name == "door":
            w.close_door() if w.door_open else w.open_door(force=bool(args.get("force")))
        elif name == "cup" and w.door_open:                 # what the screen says about this place becomes true
            for slot in rig.world.slots:
                x = rig.machine.inventory.slot(slot) if rig.machine else {}
                if x.get("s") == "ok" and (w.rack.get(slot) is None or w.rack[slot].type != x["type"] or w.rack[slot].food.mass < 5):
                    w.put_cup(slot, rig.make_cup(x["type"]))
                elif x.get("s") == "empty":
                    w.rack[slot] = None
        elif name == "jug" and w.door_open:
            w.put_cup("J", rig.make_jug())
        elif name == "pumpdoor":
            w.pump_door_open = not w.pump_door_open
        elif name == "hoses" and w.pump_door_open:
            for p in w.pumps.values():
                p.source = "tank" if p.source == "water" else "water"
        elif name == "fill" and w.pump_door_open:           # and then "Filled up" on the touch screen
            for k in w.pumps:
                w.refill(k)
        elif name == "baskets" and w.door_open:
            w.take_used_baskets()
        elif name == "air":                                 # the spring-return button beside the limit relay, for 5 seconds
            w.air_button = True
            rig.later(5.0, lambda rig: setattr(w, "air_button", False))
        elif name == "reset":
            w.reset_relay()
        elif name in ("technician", "electrician"):
            setattr(w, name + "_here", not getattr(w, name + "_here"))
        elif name == "power":
            rig.blackout(20.0)
        elif name == "repair":
            rig.repair()
        elif name == "speed":
            self.speed = min(max(float(args.get("speed", 1)), 1.0), 30.0)
        elif name == "fault" and args.get("name") in FAULTS:
            rig.dish_a = rig.dish_a or next(iter(rig.cfg.recipes["dishes"]))
            FAULTS[args["name"]].act(rig, rig.rng)

    def run(self, stop: threading.Event) -> None:
        rig = self.rig
        real, sim = time.monotonic(), rig.clock.now()
        speed, fresh = self.speed, False
        while not stop.is_set():
            while self.actions:
                try:
                    self._do(*self.actions.pop(0))
                except Exception as e:                       # a click that makes no sense at this moment
                    print("hands:", e)
            rig.scan()
            if not fresh and rig.machine and rig.machine.mode == "ready":
                fresh = True                                 # the day begins with a full rack
                rig.fill_everything()
            if speed != self.speed:
                real, sim, speed = time.monotonic(), rig.clock.now(), self.speed
            ahead = (rig.clock.now() - sim) / speed - (time.monotonic() - real)
            if ahead > 0:
                time.sleep(ahead)
            elif ahead < -1.0:                               # the computer is too slow for this speed
                real, sim = time.monotonic(), rig.clock.now()


def main(speed: float, person: bool, seed: int, port: int, fault: str | None, cfg=None) -> int:
    live = Live(speed, person, seed, cfg=cfg)
    web = {"screen": {"host": "127.0.0.1", "port": port}, "till": {"enabled": False}}
    from .. import web as web_module
    web_module.FILES["/hands"] = ("hands.html", "text/html")
    web_module.FILES["/hands.js"] = ("hands.js", "text/javascript")
    serve(lambda: live.rig.machine, web, extra=live.hands)
    print(f"Touch screen of the simulated machine: http://127.0.0.1:{port}/\nHands, door and faults:                http://127.0.0.1:{port}/hands\n"
          f"Speed {speed:g} x real time. End with Ctrl+C.", flush=True)
    if fault:
        live.actions.append(("fault", {"name": fault}))
    stop = threading.Event()
    try:
        live.run(stop)
    except KeyboardInterrupt:
        pass
    finally:
        live.rig.close()
    return 0
