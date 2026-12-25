"""Puts a complete machine together: simulated world, emulated devices on pseudo-terminals, the real controller."""

import random
import shutil
import tempfile
from pathlib import Path

from .. import config
from ..bus import ModbusMaster
from ..machine import Machine
from .clock import VirtualClock
from .emulators import build
from .monitor import Monitor
from .parts import Bowl, Cup, Stuff
from .ptybus import LockstepPort, SimBus
from .world import World


class Killed(BaseException):
    """Raised inside the controller to end it at a chosen instruction."""


class FullDisk:
    """Stands in for the journal file when the disk is full."""

    def write(self, *_):
        raise OSError(28, "No space left on device")

    def flush(self):
        pass

    def close(self):
        pass


class Rig:
    """`with Rig(seed=1) as rig: rig.run(60)`. Everything in it is reproducible from the seed."""

    def __init__(self, seed: int = 0, wiring=None, truth=None, overrides=None, cfg=None, data_dir=None,
                 drum_deg=None, allow=()):
        self.cfg = cfg or config.load(overrides=overrides)
        self.seed = seed
        self.rng = random.Random(f"people {seed}")
        self.world = World(self.cfg.machine, seed, wiring, truth, drum_deg)
        self.clock = VirtualClock(self.world)
        self.slaves = build(self.world)
        self.buses = {n: SimBus(n, self.clock, s, self.cfg.machine["buses"][n]["baud"], seed=f"{seed}{n}")
                      for n, s in self.slaves.items()}
        self._own_dir = data_dir is None
        self.data_dir = Path(data_dir or tempfile.mkdtemp(prefix="pasta-", dir="/dev/shm" if Path("/dev/shm").is_dir() else None))
        self.ports: dict = {}
        self.machine: Machine | None = None
        self.boots = 0
        self.after_scan = []
        self.on_repair = []
        self.person = None
        self.dish_a = None
        self.disk_is_full = False
        self.on_stage = []                      # called with (rig, dish, stage)
        self._later: list = []
        self.monitor = Monitor(self.cfg.recipes, allow)
        self.monitor.program = self._says
        self.world.observers.append(self.monitor)
        self.boot()

    def _says(self):
        return self.machine.snapshot()["drum"]["state"] if self.machine else None

    # --- the controller -------------------------------------------------------------------------------

    def boot(self) -> None:
        """Start the control program (again)."""
        b = self.cfg.machine["buses"]
        self.ports = {n: LockstepPort(bus, b[n]["baud"], self.clock) for n, bus in self.buses.items()}
        masters = {n: ModbusMaster(p, n, timeout=b[n]["timeout_ms"] / 1000) for n, p in self.ports.items()}
        self.machine = Machine(self.cfg, masters, self.clock, self.data_dir, sync=False)
        if self.disk_is_full:
            self.disk_full()
        self.machine.on_stage = lambda dish, stage: [f(self, dish, stage) for f in list(self.on_stage)]
        self.boots += 1
        self.monitor.program_started(self.world)

    def kill(self) -> None:
        """The program dies between two instructions: nothing is sent or written any more, no cleanup."""
        for p in self.ports.values():
            p.dead = True
        m = self.machine
        m.store.dead = m.records.dead = True
        if m.task is not None:
            m.task.close()
        m.store.close()
        for p in self.ports.values():
            p.close()
        self.machine = None
        self.monitor.program_died(self.world)

    # --- what a person does at the screen -------------------------------------------------------------

    def press(self, command: str, **args):
        """A button on the screen. Raises CommandError with the text the person sees."""
        result = self.machine.execute(command, **args)
        if command in ("start", "load_done", "answer"):           # these buttons say that the machine starts
            self.monitor.start_pressed(self.world)
        return result

    def power_cut(self, torn: bool = True) -> None:
        """Mains off: everything dark, the line of the journal that was just being written may be torn."""
        if self.machine is not None:
            self.kill()
        self.world.cut_mains()
        path = self.data_dir / "journal.jsonl"
        if torn and path.exists():
            with open(path, "a", encoding="utf-8") as f:
                f.write('123\tdeadbeef\t{"drum":{"state":"cle')

    # --- things that happen to the controller ---------------------------------------------------------

    def crash(self, seconds: float) -> None:
        """The program dies and is started again after a while."""
        if self.machine is not None:
            self.kill()
            self.later(seconds, lambda rig: rig.boot() if rig.machine is None and rig.world.mains else None)

    def blackout(self, seconds: float, damage: bool = False) -> None:
        if not self.world.mains:
            return
        self.power_cut(torn=self.rng.random() < 0.5)
        if damage:
            path = self.data_dir / "journal.jsonl"
            lines = path.read_bytes().split(b"\n")
            if len(lines) > 3:
                i = self.rng.randrange(1, len(lines) - 2)
                lines[i] = lines[i][:9] + b"#" + lines[i][10:]
                path.write_bytes(b"\n".join(lines))
        self.later(seconds, lambda rig: rig.power_back() if not rig.world.mains else None)

    def disk_full(self) -> None:
        self.disk_is_full = True
        self.machine.store._file = FullDisk()

    def age_cups(self, seconds: float) -> None:
        """All cups were loaded that much earlier (saves two hours of simulated waiting)."""
        m = self.machine
        for slot, cup in self.world.rack.items():
            if cup is not None:
                cup.loaded_t -= seconds
            s = m.inventory.slot(slot)
            if s.get("t"):
                m.store.put("slot:" + slot, {**s, "t": s["t"] - seconds})

    def power_back(self) -> None:
        self.world.restore_mains()
        self.clock.sleep(1.0)
        self.boot()

    def repair(self) -> None:
        """The technician has been here: every part works again."""
        w = self.world
        w.fault.clear()
        w.welded.clear()
        w.frozen.clear()
        for m in w.drives.values():
            m.blocked = m.obstacle = False
        for p in w.pumps.values():
            p.blocked = p.hose_off = False
            p.g_per_rev = p.nominal
        for b in self.buses.values():
            b.noise, b.cut = None, False
        for slaves in self.slaves.values():
            for s in slaves.values():
                s.dead = s.hung = False
        self.disk_is_full = False
        for f in self.on_repair:
            f(self)
        w.mess.clear()
        w.thermostat_ok = True

    def scan(self) -> None:
        if self.machine is not None:
            try:
                self.machine.scan()
            except Killed:
                self.kill()
        else:
            self.clock.sleep(0.1)
        self.monitor.look(self)
        while self._later and self._later[0][0] <= self.clock.now():
            self._later.pop(0)[2](self)
        for f in self.after_scan:
            f(self)

    def later(self, seconds: float, action) -> None:
        """Do action(rig) after some simulated seconds, between two scans of the controller."""
        self._later.append((self.clock.now() + seconds, len(self._later) + self.clock.now(), action))
        self._later.sort(key=lambda x: x[:2])

    def run(self, seconds: float, until=None) -> bool:
        end = self.clock.now() + seconds
        while self.clock.now() < end:
            if until is not None and until():
                return True
            self.scan()
        return until is not None and bool(until())

    def check_records(self) -> None:
        self.monitor.check_records(self.world, self.machine.records.read_all(), self.clock.wall_start)

    def close(self) -> None:
        if self.machine is not None:
            self.kill()
        for b in self.buses.values():
            b.close()
        if self._own_dir:
            shutil.rmtree(self.data_dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # --- food -----------------------------------------------------------------------------------------

    def make_cup(self, type_: str, share: float = 1.0, stuck=None) -> Cup:
        """A cup as a person would fill it: small errors, now and then a clump."""
        r, rng = self.cfg.recipes, self.rng
        kind = "kit" if type_ in r["kits"] else "finish"
        c = r["kits" if kind == "kit" else "finishes"][type_]
        off = min(max(rng.gauss(0, c["tol_g"] * 0.25), -0.7 * c["tol_g"]), 0.7 * c["tol_g"])
        k = (1 + off / c["net_g"]) * share
        tare = {"kit": 260, "finish": 90}[kind] + rng.uniform(-1, 1) * {"kit": 3, "finish": 1}[kind]
        food = Stuff({n: g * k for n, g in c["contents_g"].items()}, self.world.product)
        if stuck is None:
            stuck = rng.uniform(0.05, 0.4) if kind == "kit" and rng.random() < self.world.truth.clump_odds else 0.0
        return Cup(kind, type_, tare, food, stuck=stuck * food.mass)

    def make_bowl(self, count: int = 1) -> Bowl:
        return Bowl(self.rng.gauss(24.0, 0.5), count)

    def fill_everything(self, cups: dict | None = None) -> None:
        """Shortcut for tests that are not about loading: cups, bowls and sauces are there and the screen knows."""
        w, m = self.world, self.machine
        for slot, type_ in (cups or self.default_cups()).items():
            w.put_cup(slot, self.make_cup(type_))
            m.inventory.load(slot, type_)
        for i in range(len(w.pockets)):
            w.pockets[i] = self.make_bowl()
        for name in w.pumps:
            w.refill(name)
            m.inventory.refilled(name)
            w.pumps[name].tube.seg = [["liquid", w.pumps[name].tube.size]]

    def default_cups(self, dish: str | None = None) -> dict:
        r = self.cfg.recipes
        kits, fins = list(r["kits"]), list(r["finishes"])
        if dish:
            kits, fins = [r["dishes"][dish]["kit"]], [r["dishes"][dish]["finish"]]
        k = [s for s in self.world.rack if s[2] == "K"]
        f = [s for s in self.world.rack if s[2] == "F"]
        return {**{s: kits[i % len(kits)] for i, s in enumerate(k)}, **{s: fins[i % len(fins)] for i, s in enumerate(f)}}
