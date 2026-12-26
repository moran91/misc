"""Puts a complete machine together: simulated world, emulated devices on pseudo-terminals, the real controller."""

import random
import shutil
import tempfile
import time as _time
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
        self.world.loads = self.cfg.recipes["loads"]
        if self.cfg.machine["kitchen_tests"]["one_wash_cycle"]:
            self.world.WASHED_G = 1.5                             # assumed: that much may stay after a single rinse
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
        """What the machine shows about the food in it."""
        if not self.machine:
            return None
        s = self.machine.snapshot()
        return {"drum": s["drum"]["state"], "bath": [p for p, b in s["bath"]["places"].items() if b], "jug": s["jug"]["state"],
                "asks": (s["question"] or (s["alarm"] if s["mode"] in ("stopped", "loading") else None) or {}).get("code"), "mode": s["mode"]}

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
        if command == "throw_away" and self.world.window_bowl is not None:
            self.world.window_bowl.confirmed = True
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
        for slot in self.world.slots:
            cup = self.world.rack[slot]
            if cup is not None:
                cup.loaded_t -= seconds
            s = m.inventory.slot(slot)
            if s.get("t"):
                m.store.put("slot:" + slot, {**s, "t": s["t"] - seconds, "until": s["until"] - seconds})

    def lids_were_open(self, seconds: float) -> None:
        """Both lids have already been open for so long since the cups were put in."""
        st = self.machine.store
        for h in self.world.lid:
            self.world.lid_s[h] += seconds
            st.put("opened:" + h, st.get("opened:" + h, 0.0) + seconds)

    def age_jug(self, seconds: float) -> None:
        self.world.rack["J"].loaded_t -= seconds
        j = self.machine.store["jug"]
        self.machine.store.put("jug", {**j, "clean_t": j["clean_t"] - seconds})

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
            m.faults.clear()
        for p in w.pumps.values():
            p.blocked = p.hose_off = False
            p.motor.faults.clear()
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
        w.pot_glass, w.lens_air = 1.0, 1.0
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

    def whole_log(self) -> list[tuple[float, str]]:
        """The event log of all runs of the program, with simulated seconds."""
        start, t, out = self.clock.wall() - self.clock.now(), 0.0, []
        for line in (self.data_dir / "events.log").read_text(encoding="utf-8").splitlines():
            try:
                t, line = _time.mktime(_time.strptime(line[:19], "%Y-%m-%d %H:%M:%S")) - start, line[20:]
            except ValueError:
                pass                                          # further lines of a traceback
            out.append((t, line))
        return out

    def check_records(self) -> None:
        self.monitor.check_records(self.world, self.machine.records.read_all(), self.clock.wall_start,
                                   {0.0, self.clock.wall_shift})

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
        rng = self.rng
        c = self.cfg.recipes["loads"][type_]
        kind, small = c["cup"], c["cup"] == "small"
        off = min(max(rng.gauss(0, c["tol_g"] * 0.25), -0.7 * c["tol_g"]), 0.7 * c["tol_g"])
        k = (1 + off / c["net_g"]) * share
        tare = (120 if small else 260) + rng.uniform(-1, 1) * (1 if small else 3)
        food = Stuff({n: g * k for n, g in c["contents_g"].items()}, self.world.product)
        if stuck is None:
            stuck = rng.uniform(0.05, 0.4) if not small and rng.random() < self.world.truth.clump_odds else 0.0
        cup = Cup(kind, type_, tare, food, stuck=stuck * food.mass)
        cup.keeps = rng.uniform(15, 40)
        return cup

    def make_jug(self) -> Cup:
        """A clean, empty jug; a film of sauce stays in it every time it is emptied, much more after a tomato sauce
        (assumed: 20 to 57 g altogether, but much the same from jug to jug on one day; the machine allows 60 g)."""
        jug = Cup("jug", None, 260 + self.rng.uniform(-12, 12), Stuff(), glued=self.rng.uniform(3, 9))
        jug.thick = self.world.truth.jug_film_g + self.rng.uniform(-6, 6)
        return jug

    def make_bowl(self, count: int = 1) -> Bowl:
        return Bowl(self.rng.gauss(24.0, 0.5), count)

    def fill_everything(self, cups: dict | None = None) -> None:
        """Shortcut for tests that are not about loading: cups, bowls and sauces are there and the screen knows."""
        w, m = self.world, self.machine
        for slot, type_ in (self.default_cups() if cups is None else cups).items():
            w.put_cup(slot, self.make_cup(type_))
            m.inventory.load(slot, type_)
        for i in range(len(w.pockets)):
            w.pockets[i] = self.make_bowl()
        for name in w.pumps:
            w.refill(name)
            m.inventory.refilled(name)
        w.put_cup("J", self.make_jug())
        m.jug.fresh_one()
        # Put into service: one tomato sauce was tipped before, so the machine knows about how much of it stays in the jug.
        m.store.put("jug_film:thick", round(w.truth.jug_film_g + 6.0, 1))
        m.store.put("stations", True)
        for p in m.jug.pumps.values():                            # the hoses are as World leaves them: drawn empty at the end
            m.store.put("hose:" + p.name, {"air": round(p.warm * 1.1, 1), "t": None})
        m.store.put("lens_t", round(m.clock.wall(), 1))           # the morning check has been done

    def usual_cups(self, big: bool, places: int) -> list[str]:
        """The loads that the dishes of the recipe file need, for the big or the small places of the counter: the most used first,
        baskets before cheese before other extras. Those of several dishes get a place more, if everything then still fits in twice."""
        r = self.cfg.recipes
        need: dict[str, int] = {}
        for part in ("basket", "finish", "extras"):
            for d in r["dishes"].values():
                if d.get(part) and (r["loads"][d[part]]["cup"] != "small") == big:
                    need[d[part]] = need.get(d[part], 0) + 1
        first = sorted(need, key=lambda t: -need[t])
        again = [t for t in first if need[t] > 1]
        return first + again if 2 * len(first + again) <= places else first

    def default_cups(self, dish: str | None = None) -> dict:
        """What a person puts where when nobody has ordered anything special."""
        kind = self.cfg.machine["rack"]["slot_types"]
        k = [s for s in self.world.slots if kind[s[2:]] == "big"]
        f = [s for s in self.world.slots if kind[s[2:]] == "small"]
        if dish:
            r = self.cfg.recipes
            types = [r["dishes"][dish][p] for p in ("basket", "extras", "finish") if r["dishes"][dish].get(p)]
            big = [t for t in types if r["loads"][t]["cup"] != "small"]
            small = [t for t in types if r["loads"][t]["cup"] == "small"]
        else:
            big, small = self.usual_cups(True, len(k)), self.usual_cups(False, len(f))
        return {s: types[i % len(types)] for places, types in ((k, big), (f, small)) if types for i, s in enumerate(places)}
