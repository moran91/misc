"""The machine as a whole: the scan loop, the supervisor, the modes and the commands from the screen."""

import queue
import threading
import time as _time
import traceback
from collections import deque
from contextlib import contextmanager
from pathlib import Path

from .bath import Bath
from .content import Content
from .cooking import Cooking
from .dish import LABEL
from .dosing import Jug
from .drum import RelayCookHead
from .errors import CommandError, Fault, Refused, SafetyTrip, StopFault
from .guard import Guard
from .inventory import Inventory
from .io import Io
from .kernel import TICK, first
from .lens import LensCheck
from .lids import Lids
from .line import Keeper, Line
from .loader import Loader
from .flap import Flap
from .manual import Cleaning, Manual
from .notes import Notes
from .orders import Orders
from .overheat import OverheatTest
from .power import Lock, Power
from .recovery import Recovery
from .scales import Scales
from .store import Records, StorageError, Store
from .trough import Trough
from .used import UsedBaskets
from .wash import Wash
from .wheel import Wheel

DEVICE_LABEL = {"relay_a": "relay module A", "relay_b": "relay module B", "relay_c": "relay module C",
                "analog": "analog output module",
                "wrist_scale": "loader scale", "bowl_scale": "bowl scale", "food_ir": "food thermometer",
                "drum_angle": "drum angle sensor", "temps": "counter thermometer", "counter": "water meter module",
                "jug_scale": "jug scale"}


class Machine:
    """modes: stopped     outputs safe, waits for a person to press Start (alarm says why)
              recovering  see recovery.py
              ready       works through the orders
              loading     loader parked, motors off, doors unlocked
              cleaning, manual"""

    def __init__(self, cfg, buses: dict, clock, data_dir, sync: bool = True):
        self.cfg, self.clock, self.buses = cfg, clock, buses
        t = cfg.control["timing"]
        self.scan_s, self.stale_s, self.lost_s = t["scan_s"], t["stale_s"], t["lost_s"]
        self.blind_s, self.blind_t = t["blind_s"], None
        self.idle_scan_s = t["idle_scan_s"]
        data = Path(data_dir)
        self.store = Store(data, sync)
        self.records = Records(data / "records", sync)
        self.logfile = data / "events.log"
        self.events = deque(maxlen=200)
        self.notes = Notes(cfg.messages, clock)
        self.io = Io(cfg, buses, clock)
        self.guard, self.power = Guard(self), Power(self)
        self.content = Content(self.store, clock)
        self.scales = Scales(self)
        self.loader = Loader(self, buses)
        self.drum = RelayCookHead(self)
        self.trough = Trough(self)
        self.flap = Flap(self)
        self.wheel = Wheel(self, buses)
        self.lids, self.bath, self.used = Lids(self), Bath(self), UsedBaskets(self)
        self.jug = Jug(self, buses)
        self.wash = Wash(self)
        self.inventory = Inventory(self)
        self.orders = Orders(self)
        self.cooking = Cooking(self)
        self.lens, self.overheat = LensCheck(self), OverheatTest(self)
        self.wheel_lock = Lock(clock)
        self.line, self.keeper = Line(self), Keeper(self)
        self.panel = None                         # cleaning or manual mode, while active

        self.mode = "stopped"
        self.task = None                          # the one activity of the machine, a coroutine
        self.doing = ""
        self.window_state = "none"
        self.want = None                          # loading, cleaning or manual, as soon as the present dish is done
        self.paused = False
        self.stopped_t = -1e9
        self.question = None                      # {"code", "options", "answer"}
        self.leaving: StopFault | None = None     # the loader drives aside, then the machine stops with this message
        self.till_t = -1e9                        # when the till last asked for something
        self.orderly = False                      # the last stop was only for loading cups
        self.loading_side = None                  # the half that is open for loading
        self.opening = False                      # the loader is on its way to its parking place, then the doors are unlocked
        self.doors = True                         # people may open the doors as soon as everything stands still
        self.steps: list[dict] = []               # pieces of work going on now, see step()
        self.calm_t = 0.0                         # last moment at which a person held everything up
        self.last_dishes: list[dict] = []
        self.timeline = deque(maxlen=600)
        self.commands: queue.Queue = queue.Queue()
        self.snap: dict = {}
        self.watched_t = -1e9                     # when somebody last looked at the screen data
        self.snap_lock = threading.Lock()
        self.on_stage = None                      # tests: called with (dish, stage)
        self.turn = 0
        self.beeps = 0
        self.beep_t = 0.0
        self.button_was = {"reset_button": True, "stop_button": True}
        self.alive_t = -1e9
        self.scans = 0
        self.longest_scan = 0.0
        self.failures = 0
        before = self.store["running"]
        locked = self.store["locked"]             # a fault that a technician has to repair before anything may move
        self.alarm: Fault | None = StopFault(locked["code"], **locked["info"]) if locked else \
            StopFault("RESTARTED" if before else "POWER_UP")
        self.log(f"program started, journal: {'new' if self.store.fresh else 'damaged' if self.store.damaged else 'ok'}")

    # --- one scan -------------------------------------------------------------------------------------

    def scan(self) -> None:
        t0 = self.clock.now()
        self.io.poll_inputs()
        self._poll_drives()
        self.io.poll_sensors()
        self.cooking.scan()
        try:
            trip = self._supervise()
        except StorageError as e:
            trip = StopFault("STORAGE", why=str(e))
        self._take_commands()
        self._advance(trip)
        self.power.scan()
        self.io.set("door_unlock", self.doors and self.power.at_rest and not self.store["arm"] and not self.overheat.hot)
        self.io.flush()
        try:
            self._housekeeping()
        except StorageError as e:
            if self.mode != "stopped":
                self._stop(StopFault("STORAGE", why=str(e)))
        self.scans += 1
        used = self.clock.now() - t0
        self.longest_scan = max(self.longest_scan, used)
        self.clock.sleep(max(0.002, (self.idle_scan_s if self.idle else self.scan_s) - used))

    @property
    def idle(self) -> bool:
        """Nothing moves and nothing is about to: no need to ask every device ten times a second."""
        if self.mode in ("stopped", "loading"):
            return self.task is None
        return self.mode == "ready" and self.line.dish is None and self.line.next is None and self.wheel_lock.free() \
            and self.want is None and not self.steps and not self.bath.baskets() \
            and all(self.lids.is_closed(h) for h in self.lids.halves) and (self.paused or self.orders.next() is None)

    def _poll_drives(self) -> None:
        """What moves is read in every scan, the rest now and then. X always: rule 11 hangs on it."""
        self.turn += 1
        if not self.power.motors:
            return
        lo = self.loader
        resting = []
        for a in lo.axes:
            if a.busy or a is lo.x:
                a.poll()
            else:
                resting.append(a)
        if self.wheel.awake:
            if self.wheel.busy:
                self.wheel.poll()
            else:
                resting.append(self.wheel)
        resting[self.turn % len(resting)].poll()
        pumps = [p for p in self.jug.pumps.values() if p.awake]
        busy = [p for p in pumps if p.busy]
        if busy:
            min(busy, key=lambda p: p.tried).poll()
        elif pumps and self.turn % 5 == 0:
            pumps[self.turn // 5 % len(pumps)].poll()

    def _blind(self) -> bool:
        """After a disturbance on a bus the picture of the machine is old for a moment. The work then pauses instead of
        deciding on old inputs; the relays that need refreshing open by themselves after 2 s. When it lasts, the
        interlocks refuse and the supervisor reports the module. A turning tilt motor or pump is never left alone."""
        now, io, x = self.clock.now(), self.io, self.loader.x
        if self.drum.tilting or any(p.busy for p in self.jug.pumps.values()):
            self.blind_t = None
            return False
        old = any(now - io.read_t[n] > self.blind_s for n in io.modules) or io.sensors["incl"].age > 1.0 \
            or self.power.motors and x.known and not x.fresh
        if not old:
            self.blind_t = None
            return False
        self.blind_t = self.blind_t if self.blind_t is not None else now
        return now - self.blind_t < self.lost_s

    def _advance(self, trip) -> None:
        """Let the activity go on until its next await, or hand it the trouble."""
        if self.task is None:
            if trip:
                self._stop(trip)
            return
        try:
            if trip:
                self.task.throw(trip)
            elif self._blind():
                return
            else:
                self.task.send(None)
        except StopIteration:
            self.task = None
        except StopFault as f:
            self._trouble(f)
        except Fault as f:
            self._trouble(StopFault(f.code, **f.info))
        except Refused as r:
            unseen = self._unseen()                                  # refused only because nobody could look?
            self._trouble(StopFault("DEVICE_LOST", device=unseen) if unseen else StopFault("INTERLOCK", why=r.why))
        except StorageError as e:
            self._stop(StopFault("STORAGE", why=str(e)))
        except Exception as e:                                       # a mistake in this program: outputs off, person called
            self.log(traceback.format_exc())
            self._stop(StopFault("PROGRAM_ERROR", why=f"{type(e).__name__}: {e}"))

    # --- the loader above the place where people have to reach in -------------------------------------

    def _sends_inside(self, code: str) -> bool:
        return bool(self.cfg.messages.get(code, {}).get("inside"))

    def _trouble(self, fault: StopFault) -> None:
        """When the message sends somebody into the machine, the loader drives aside before everything is switched off."""
        if self.leaving is not None:
            old, self.leaving = self.leaving, None
            if fault is not old:
                self.log(f"the loader could not drive aside: {fault}")
            self._stop(fault if isinstance(fault, SafetyTrip) else old)
        elif self._sends_inside(fault.code) and self._can_leave(fault):
            self.task.close()
            self._forget_work()
            self.log(f"{fault}: the loader drives aside first")
            self._remember(fault)
            self.leaving, self.mode, self.started_t = fault, "recovering", self.clock.now()
            self.task = self._leave(fault)
        else:
            self._stop(fault)

    # After these the way may be blocked, or nobody knows where the loader is.
    STAYS = ("AXIS_BLOCKED", "AXIS_NOT_THERE", "HOMING_FAILED", "LOADER_OVER_DRUM", "DRUM_OFF_LOAD")

    def _can_leave(self, fault: StopFault) -> bool:
        lo = self.loader
        return self.task is not None and not isinstance(fault, SafetyTrip) and fault.code not in self.STAYS and self.power.motors \
            and not lo.aside and self.io.get("safety_ok") and self.io.get("door_closed") and lo.known \
            and not any(a.status.fault for a in lo.axes)

    async def _leave(self, fault: StopFault) -> None:
        """Everything else stops, then up and away. Ends with the message that was the reason."""
        lo = self.loader
        self.drum.stop()
        self.io.set("heat_permit", False)
        self.trough.off()
        self.wash.close()
        self.lids.off()
        for p in (*self.jug.pumps.values(), self.wheel):
            if p.busy:
                p.stop()
        self.say("Loader moves aside")
        for a in lo.axes:                                            # the tool, too, finishes what it was doing
            await a.settle(1.5)
        lo.grip.stop()                                               # it may still be pressing on a cup
        if abs(lo.tilt.pos) > 0.5:
            await lo.tilt_to(0)
        held = self.store["held"]
        if held and held.get("below"):                               # the tool is below the sauce nozzles
            await lo.from_below_nozzles(held)
        if lo.z.world < lo.geo.travel_z - 0.5:
            await lo.z_to(lo.geo.travel_z)
        await lo.park("left" if fault.info.get("side") == "left" else None)
        raise fault

    @property
    def arm(self) -> str | None:
        """Does the loader hang somewhere above the machine while it stands still? `locked`: the doors stay shut because of it."""
        if self.power.motors or self.loader.aside:
            return None
        return "locked" if self.store["arm"] else "above"

    def _with_arm(self, text: dict) -> dict:
        """The warning comes before everything else that the message tells people to do."""
        arm = self.arm
        return {**text, "arm": arm, "do": (self.cfg.messages["ARM_" + arm.upper()]["do"] if arm else []) + text["do"]}

    def _remember(self, fault: StopFault) -> None:
        """What has to survive the program."""
        try:
            if self.cfg.messages.get(fault.code, {}).get("locked"):
                self.store.put("locked", {"code": fault.code, "info": fault.info})
            if fault.code == "CUP_LOST" and fault.info.get("inside"):
                self.content.set_unknown()                          # the cup itself may lie in the drum
            held = self.store["held"]
            if held and held.get("down") and fault.code not in ("AXIS_BLOCKED", "AXIS_NOT_THERE", "CUP_STUCK_IN_TOOL", "USED_BASKETS_BLOCKED"):
                self.store.put("held", {**held, "down": False, "tries": held["tries"] - 1})      # not the fault of the place
        except StorageError as e:
            self.log(f"journal: {e}")

    def _forget_work(self) -> None:
        self.wheel_lock.owner = self.loader.lock.owner = None
        self.orderly = False
        self.steps.clear()
        self.line, self.keeper = Line(self), Keeper(self)
        self.panel = self.question = self.want = None
        self.opening = False
        self.guard.flowing = False

    def _stop(self, fault: StopFault) -> None:
        if self.task is not None:
            self.task.close()
            self.task = None
        self.leaving = None
        self.power.off()
        self.doors = True                                            # but see Power.at_rest
        self._forget_work()
        self.mode, self.doing = "stopped", ""
        self.stopped_t = self.clock.now()
        self.alarm = fault
        self.beep(8)
        self.log(f"STOPPED: {fault}")
        self._remember(fault)
        try:
            self.store.put("running", None)
            if self._sends_inside(fault.code) and not self.loader.aside:
                self.store.put("arm", fault.code)                    # the doors stay locked until the loader is aside or a technician is here
        except StorageError as e:
            self.log(f"journal: {e}")

    # --- supervisor -----------------------------------------------------------------------------------

    def _supervise(self) -> StopFault | None:
        flap = self.flap.scan()
        self.wheel.watch()
        self.jug.watch_door()
        faults = [flap, self.wash.watch(), self.drum.watch(), self.loader.watch_cup(), self.lids.watch(), self.bath.watch()]
        if self.leaving is not None:                                 # only what can hinder the loader counts now
            for f in faults:
                if f and f.code == "CUP_LOST":
                    self.log(f"while the loader drives aside: {f}")
                    self._remember(f)
            faults = [f for f in faults if f and f.code in self.STAYS]
        if self.mode in ("stopped", "loading"):
            return None
        io = self.io
        if io.on("motion_permit") and not io.get("safety_ok"):
            now = self.clock.now()
            if now - io.read_t["relay_a"] > self.stale_s:
                return StopFault("DEVICE_LOST", device=DEVICE_LABEL["relay_a"])
            return SafetyTrip("DOOR_OPEN" if not io.get("door_closed") else "EMERGENCY_STOP")
        if io.on("motion_permit") and not io.get("door_closed"):
            return SafetyTrip("DOOR_OPEN")
        lost = self.lost_devices()
        if lost:
            return StopFault("DEVICE_LOST", device=", ".join(lost))
        if not io.get("thermostat_ok") and not self.lens.air_test and self.mode != "overheat" and self.leaving is None:
            return StopFault("THERMOSTAT")
        return next((f for f in faults if f), None) or self._too_long()

    def _too_long(self) -> StopFault | None:
        """Every wait in this program has its own limit. This is the net below them, in case one was forgotten: the
        machine must never stand there without telling anybody why."""
        now, limit = self.clock.now(), self.cfg.control["waits"]["step_max_s"]
        if self.leaving is not None:
            return StopFault("NO_PROGRESS", what="loader moves aside") if now - self.started_t > 60.0 else None
        if self.flap.opened or self.question or self.mode not in ("ready", "recovering"):
            self.calm_t = now
            return None
        for s in self.steps:
            most = limit.get(s["step"], limit["other"])
            if most and now - max(s["start"], self.calm_t) > most:
                return StopFault("NO_PROGRESS", what=s["step"])
        if self.wheel_lock.owner and now - max(self.wheel_lock.since, self.calm_t) > limit["bowl wheel"]:
            return StopFault("NO_PROGRESS", what="bowl wheel")
        if self.mode == "recovering" and now - max(self.started_t, self.calm_t) > limit["starting up"]:
            return StopFault("NO_PROGRESS", what="starting up")
        return None

    def _unseen(self) -> str:
        """Inputs that are too old to be believed count as "unsafe" everywhere. Which modules is that?"""
        now, io = self.clock.now(), self.io
        old = [DEVICE_LABEL[n] for n in io.modules if now - io.read_t[n] > 0.5]
        if io.sensors["incl"].age > 1.0:
            old.append(DEVICE_LABEL["drum_angle"])
        return ", ".join(old)

    def lost_devices(self) -> list[str]:
        now = self.clock.now()

        def lost(stats):
            return stats.failing_since is not None and stats.fails_in_a_row >= 4 and now - stats.failing_since > self.lost_s

        out = [DEVICE_LABEL[n] for n, d in self.io.devices().items() if n != "temps" and lost(d.stats)]
        if self.power.motors:
            out += [a.label + " drive" for a in self.loader.axes if lost(a.drive.stats)]
            out += [p.label + " pump" for p in self.jug.pumps.values() if p.awake and lost(p.drive.stats)]
            if self.wheel.awake and self.flap.locked and lost(self.wheel.drive.stats):
                out.append("bowl wheel drive")
        return out

    # --- the life of the machine ----------------------------------------------------------------------

    async def _live(self) -> None:
        """Everything between Start and the next stop."""
        self.line, self.keeper = Line(self), Keeper(self)            # also after loading: only the journal and the sensors count
        self.mode, self.started_t = "recovering", self.clock.now()
        self.store.put("running", True)
        self._lock_doors()
        await Recovery(self).run()
        self.store.put("arm", None)
        await self.lens.run()
        self.orderly = False
        while True:
            self.mode, self.doing = "ready", ""
            await first(self.line.run(), self.keeper.run())
            want, self.want = self.want, None
            if want is None:                                         # taken back at the last moment
                continue
            if want == "loading":
                break
            if want == "lens":                                       # a new day has begun
                self.mode, self.started_t = "recovering", self.clock.now()
                await self.lens.run()
                continue
            if want == "overheat":
                await self.overheat.run()
                continue
            self.mode = want
            self.panel = Cleaning(self) if want == "cleaning" else Manual(self)
            movers = (*self.loader.axes, self.wheel) if want == "manual" else ()
            try:
                for a in movers:
                    a.cap = self.cfg.control["manual"]["speed_share"]
                await self.panel.run()
            finally:
                self.panel = None
                for a in movers:
                    a.cap = 1.0
            if self.want == "doors":                                 # asked for on the cleaning page
                self.want = self.loading_side = None
                break
        self.opening = True                                          # whoever presses "load" once more now means this loading
        await self._open_for_loading()
        self.power.off()
        self.opening, self.want = False, None
        self.doors = True
        self.store.put("running", None)
        self.mode, self.doing, self.orderly = "loading", "", True

    def _lock_doors(self) -> None:
        self.doors = False
        self.io.set("door_unlock", False)

    async def _open_for_loading(self) -> None:
        """Loader to its parking place, one half of the rack open. (With an open door the lids have no power: they stay as they are.)"""
        side = self.loading_side
        self.doing = "Loader moves aside"
        await self.loader.park(side)
        for h in self.lids.halves:
            self.lids.ask(h, "open" if h == side else "closed")
        while not all(self.lids.is_open(h) if h == side else self.lids.is_closed(h) for h in self.lids.halves):
            await TICK

    async def ask(self, code: str, options: dict, until=None, **info) -> str | None:
        """Show a question with buttons and wait for the answer, or until until() is true: then the answer is None."""
        self.question = {"code": code, "options": options, "answer": None, "info": info}
        self.beep(4)
        try:
            while self.question["answer"] is None:
                if until and until():
                    return None
                await TICK
            self.log(f"answer to {code}: {self.question['answer']}")
            return self.question["answer"]
        finally:
            self.question = None

    def bowl_taken(self, pocket: dict) -> None:
        if pocket.get("s") == "dish":
            self.orders.set(pocket.get("order"), "served")
        self.log(f"bowl of dish {pocket.get('dish', '?')} was taken")
        if pocket.get("dish"):
            now = self.clock.wall()
            self.records.append(_time.strftime("%Y-%m", _time.localtime(now)),
                                {"n": pocket["dish"], "event": "taken",
                                 "at": _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(now))})

    # --- every scan, at the end -----------------------------------------------------------------------

    def _housekeeping(self) -> None:
        now, wall = self.clock.now(), self.clock.wall()
        io, w = self.io, self.wheel
        for i in range(w.n):                                         # in the window or still on the way to it
            p = w.pocket(i)
            if p["s"] == "dish" and wall - p.get("poured", wall) > self.cfg.machine["wheel"]["max_wait_taken_s"]:
                w.set_pocket(i, "waste", **{k: v for k, v in p.items() if k not in ("s", "t")} | {"why": "STOOD_TOO_LONG"})
                self.orders.set(p.get("order"), "failed", why="STOOD_TOO_LONG")
                self.beep(6)
        shown = w.pocket(w.shown) if w.shown is not None else {"s": "unknown"}
        # Ready only while it is certain: once the window has been open, the wheel has to look first whether the bowl is
        # still there. The warning stays until it is certain that the bad bowl is gone.
        state = {"dish": "none" if w.shown in w.doubt else "ready", "waste": "do_not_serve"}.get(shown["s"], "none")
        self.window_state = "none" if w.busy or w.shown is None else state
        io.set("ready_light", self.window_state == "ready" and self.flap.state == "unlocked")
        io.set("alarm_light", (self.alarm is not None and self.alarm.code not in ("POWER_UP", "RESTARTED"))
               or self.window_state == "do_not_serve")
        if self.beeps and now - self.beep_t > 0.3:
            self.beep_t = now
            self.beeps -= 1
            io.set("beeper", self.beeps % 2 == 1)
        for name, action in (("reset_button", self._panel_start), ("stop_button", self._panel_pause)):
            on = io.get(name)
            if on and not self.button_was[name]:
                action()
            self.button_was[name] = on
        self.inventory.check()
        if self.power.watch_contactor() and not self.store["locked"]:
            self._stop(StopFault("CONTACTOR_STUCK"))
        if self.scans % 5 == 0:
            self._ask_for_things(shown)
        if self.mode == "ready" and not self.want and not self.paused and not self.lens.passed and self.orders.next() is not None:
            self.want = "lens"                                       # a new day has begun while the machine was on
        if self.content.state == "food" and now - self.alive_t > 8.0 and self.mode in ("ready", "recovering") \
                and self.line.dish is not None:
            self.alive_t = now
            self.store.put("alive", {"t": round(wall, 1), "dish": self.content.dish, **self.cooking.memory()})
        if self.scans % (3 if now - self.watched_t < 5.0 else 60) == 0 or not self.snap:
            s = self.snapshot()
            with self.snap_lock:
                self.snap = s

    def _panel_start(self) -> None:
        try:
            self.execute("start")
        except CommandError as e:
            self.log(f"Start button: {e}")
            self.beep(2)

    def _panel_pause(self) -> None:
        if self.mode == "ready":
            self.execute("pause", on=not self.paused)

    def _ask_for_things(self, shown: dict) -> None:
        """The to-do list on the screen."""
        n, w = self.notes, self.wheel
        if self.window_state == "ready":
            n.show("TAKE_BOWL", label=shown.get("label", "?"), order=shown.get("order", "?"))
        else:
            n.clear("TAKE_BOWL")
        if self.window_state == "do_not_serve":
            n.show("DO_NOT_SERVE", label=shown.get("label") or "the bowl",
                   why=n.text(shown.get("why") or "INTERRUPTED", {})["title"])
        else:
            n.clear("DO_NOT_SERVE")
        if self.mode != "ready":
            for code in ("BOWLS_LOW", "LOAD_CUPS", "LOAD_NOW"):
                n.clear(code)
            return
        doubles = [i for i in range(w.n) if w.pocket(i)["s"] == "double"]
        if doubles:
            n.show("BOWL_ODD", places=", ".join(str(i + 1) for i in doubles))
        else:
            n.clear("BOWL_ODD")
        if w.bowls <= 2 and not w.busy:
            n.show("BOWLS_LOW", left=w.bowls)
        elif w.bowls > 2:
            n.clear("BOWLS_LOW")
        wish = self.inventory.requests()
        turn = self._waits_for_cups()
        code = "LOAD_NOW" if any(r["order"] == turn for r in wish) else "LOAD_CUPS"
        for c in ("LOAD_NOW", "LOAD_CUPS"):
            if wish and c == code:
                n.show(c, need=", ".join(f"{r['label']} into {r['slot']}" for r in wish))
            else:
                n.clear(c)
        self._stations()

    def _waits_for_cups(self) -> int | None:
        """The order that comes next, if it cannot go on because of its cups. As long as another one can go on, nobody has to hurry."""
        nxt = self.line.next
        if nxt is not None:
            return nxt.r["order"] if nxt.parked and not nxt.fault else None
        order, complete = self.orders.turn(tuple(self.line.reserved()), now=True)
        if order is None:                                            # nothing else to do than those whose cups did not come in time
            order = next((o for o in self.orders.waiting() if not self.inventory.dry(o["dish"])), None)
        return None if order is None or complete else order["id"]

    def _stations(self) -> None:
        """Bath, jug and used baskets: what keeps the next dish waiting?"""
        n = self.notes
        for codes, trouble in ((("USED_BASKETS_SOON", "USED_BASKETS_FULL"), self.used.trouble(self.line.baskets_under_way() + 1)),
                               (("LINES_DUE", "LINES_SOON"), self.jug.lines_trouble()),
                               (("PUMP_DOOR",), self.jug.door_trouble()),
                               (("BATH_HIGH", "BATH_NO_WATER", "BATH_FILLING", "BATH_SENSOR", "BATH_COLD", "BATH_WARMING"), self.bath.trouble()),
                               (("JUG_CHANGE", "JUG_TOUCHED", "JUG_OLD", "JUG_MISSING", "JUG_NOT_EMPTY", "JUG_WRONG"),
                                self.jug.trouble())):
            for c in codes:
                if trouble is None or trouble[0] != c:
                    n.clear(c)
            if trouble:
                n.show(trouble[0], **trouble[1])
        if self.jug.trouble() is None and self.jug.age > self.jug.c["soon_min"] * 60:
            n.show("JUG_SOON", minutes=max(1, round((self.jug.max_age - self.jug.age) / 60)))
        else:
            n.clear("JUG_SOON")

    def beep(self, times: int) -> None:
        self.beeps = max(self.beeps, times * 2)

    def say(self, text: str) -> None:
        self.doing = text

    def log(self, text: str, quiet: bool = False) -> None:
        line = f"{_time.strftime('%Y-%m-%d %H:%M:%S', _time.localtime(self.clock.wall()))} {text}"
        self.events.append((round(self.clock.now(), 1), text, quiet))
        if self.store.dead:
            return
        try:
            with open(self.logfile, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass                                                     # the journal reports a broken disk, not the log

    @contextmanager
    def step(self, name: str, dish=None):
        """Start and end of one piece of work, for the timeline."""
        s = {"dish": dish, "step": name, "start": round(self.clock.now(), 2)}
        self.timeline.append(s)
        self.steps.append(s)
        try:
            yield
        finally:
            s["end"] = round(self.clock.now(), 2)
            self.steps.remove(s)

    # --- commands from the screen, the till and the panel ---------------------------------------------

    def command(self, name: str, timeout: float = 3.0, **args) -> str:
        """Called from other threads. Waits until the control thread has dealt with it."""
        box = {"done": threading.Event(), "text": "", "error": None}
        self.commands.put((name, args, box))
        if not box["done"].wait(timeout):
            raise CommandError("The machine does not react. Call the technician.")
        if box["error"]:
            raise CommandError(box["error"])
        return box["text"]

    def _take_commands(self) -> None:
        for _ in range(5):
            try:
                name, args, box = self.commands.get_nowait()
            except queue.Empty:
                return
            try:
                box["text"] = self.execute(name, **args) or ""
            except CommandError as e:
                box["error"] = str(e)
            except Exception as e:
                self.log(traceback.format_exc())
                box["error"] = f"This did not work: {e}"
            box["done"].set()

    def execute(self, name: str, **args):
        """In the control thread only."""
        f = getattr(self, "cmd_" + name, None)
        if f is None:
            raise CommandError("Unknown command.")
        try:
            return f(**args)
        except TypeError as e:
            raise CommandError(f"Something is missing in this command ({e}).") from e
        except StorageError as e:
            raise CommandError(f"The memory of the machine does not work: {e}") from e

    def cmd_start(self):
        if self.mode == "loading":
            return self.cmd_load_done()
        if self.mode != "stopped":
            raise CommandError("The machine is already running.")
        self._may_power_up()
        self.alarm = None
        self.beeps = 0
        self.log("Start pressed")
        self.task = self._live()

    def _may_power_up(self) -> None:
        io = self.io
        if self.store["locked"]:
            raise CommandError("This has to be repaired first. Then the technician presses \"Repaired\".")
        for n in ("relay_a", "relay_b", "relay_c"):              # the door switch and the lid switches are read through them
            if self.clock.now() - io.read_t[n] > self.stale_s:
                raise CommandError(f"The {DEVICE_LABEL[n]} does not answer. Is the control cabinet switched on? If it is, call the technician.")
        if not io.get("door_closed"):
            raise CommandError("Close the loading door first.")
        if not io.get("safety_ok"):
            raise CommandError("Pull out the red emergency stop button first.")
        if not io.get("thermostat_ok"):
            raise CommandError("The overheating protection of the cooker has no contact. Is the small air pump for the lenses running? If it is, "
                               "press the reset button of the protection first.")

    def cmd_repaired(self):
        """Pressed by the technician, never by the staff: the page asks once more."""
        if not self.store["locked"]:
            raise CommandError("There is nothing to confirm.")
        self.log(f"confirmed as repaired: {self.store['locked']['code']}")
        self.store.update({"locked": None, "angle_slipped": None, "blind_deg": 0.0})
        self.alarm = StopFault("POWER_UP")

    def cmd_throw_away(self):
        """Staff promise to throw the "do not serve" bowl away. Only then its flap is unlocked."""
        return self.flap.confirm_waste()

    def cmd_scales_zero(self):
        """Pressed by the technician after work on the loader scale or the jug scale: tool empty, jug taken off. A new or
        repaired scale has another zero, and from a zero far away from the old one the machine would never start again."""
        if self.mode != "stopped":
            raise CommandError("Only while the machine is stopped.")
        if self.store["held"]:
            raise CommandError("The machine still has something in the cup tool. Press Start first.")
        new = {}
        for n in ("wrist", "jug"):
            s = self.io.sensors[n]
            if s.value is None or s.age > 3.0 or not s.value.ok or not s.value.stable:
                raise CommandError(f"The {'loader' if n == 'wrist' else 'jug'} scale gives no steady weight.")
            new[n + "_zero"] = round(s.value.grams, 1)
        self.store.update({**new, "scales_differ": 0})
        self.jug.set_unknown()                                       # the jug was off: a clean one, please
        self.log(f"new zero of the scales: {new}")

    def cmd_stop_now(self):
        if self.mode in ("stopped", "loading"):
            return
        self._stop(StopFault("STOPPED_BY_PERSON"))

    def cmd_pause(self, on: bool = True):
        self.paused = bool(on)
        self.log("no new dishes" if on else "dishes go on")

    def cmd_answer(self, choice: str):
        if not self.question or choice not in self.question["options"]:
            raise CommandError("There is no such question any more.")
        self.question["answer"] = choice

    def till_seen(self) -> None:
        """Called by the thread of the till interface: somebody who can order is logged in."""
        self.till_t = self.clock.now()

    def cmd_order(self, dish: str, ref: str | None = None):
        if self.mode == "overheat" or self.want == "overheat":
            raise CommandError("No orders now: the overheating protection is being tested.")
        if self.jug.lines_due:
            raise CommandError("No new orders: first the sauce hoses have to be cleaned (page \"Clean\").")
        o = self.orders.add(dish, ref)
        self.log(f"order {o['id']}: {dish}")
        return str(o["id"])

    def cmd_cancel(self, order: int):
        self.orders.cancel(int(order))

    def _wish(self, what: str) -> str:
        if self.mode != "ready" or self.opening:
            raise CommandError("Not now. First the machine must be started and ready.")
        self.want = what
        return "The machine finishes the present dish first." if self.line.dish or self.line.next else ""

    def cmd_load(self, side: str | None = None):
        """side: which half of the rack to open; without it the half where most is to be done."""
        if side not in self.lids.halves:
            side = self.inventory.side_to_load()
        if self.mode == "stopped" and not self.loader.aside:
            raise CommandError("Press Start first. The loader then drives aside, and after that the doors are unlocked.")
        if self.mode == "stopped":                       # motors are off
            self.mode, self.loading_side = "loading", next((h for h in self.lids.halves if self.lids.is_open(h)), side)
            return ""
        if self.opening:
            return ""
        text = self._wish("loading")
        self.loading_side = side
        return text

    def cmd_load_cancel(self):
        if self.want == "loading":
            self.want = None

    def cmd_set_slot(self, slot: str, type: str | None = None):
        if self.mode not in ("loading", "stopped"):
            raise CommandError("Press \"Load cups\" first.")
        held = self.store["held"]
        if held and held["home"] == slot:
            raise CommandError("The machine holds the cup of this place. Leave the place empty.")
        self.inventory.load(slot, type)
        self.notes.clear("CUP_GONE", slot)
        for code in ("CUP_NOT_FOUND", "CUP_EMPTY", "WRONG_CUP", "CUP_PARTLY_FULL", "CUP_TOO_FULL", "OUT_TOO_LONG"):
            self.notes.clear(code, slot)

    def cmd_clean_jug(self):
        """A person has put a clean, empty jug on the jug scale."""
        if self.mode not in ("loading", "stopped"):
            raise CommandError("Press \"Load cups\" first.")
        held = self.store["held"]
        if held and held["kind"] == "jug":
            raise CommandError("The machine still holds the jug. Press Start first.")
        self.jug.fresh_one()
        for code in ("JUG_CHANGE", "JUG_TOUCHED", "JUG_OLD", "JUG_MISSING", "JUG_WRONG", "JUG_NOT_EMPTY"):
            self.notes.clear_all(code)
        self.log("a clean jug was put in")

    def cmd_baskets_out(self):
        """A person has taken the whole stack of used baskets out."""
        if self.mode not in ("loading", "stopped"):
            raise CommandError("Press \"Load cups\" first.")
        self.log(f"{self.used.n} used baskets were taken out")
        self.used.taken_out()

    def cmd_load_done(self):
        if self.mode != "loading":
            raise CommandError("The machine is not in the loading mode.")
        self._may_power_up()
        self.mode, self.alarm = "stopped", None
        self.log("loading finished")
        self.task = self._live()

    def cmd_refilled(self, liquid: str, grams: float | None = None):
        self.inventory.refilled(liquid, grams)
        self.log(f"{liquid} refilled")

    def cmd_clean(self):
        return self._wish("cleaning")

    def cmd_manual(self):
        if self.orders.next() is not None and not self.paused:
            raise CommandError("There are orders waiting. Press \"No new dishes\" first.")
        if self.line.dish or self.line.next:
            raise CommandError("Not while a dish is being made.")
        return self._wish("manual")

    def cmd_panel(self, action: str, **args):
        """A button on the cleaning or the manual page."""
        if self.panel is None:
            raise CommandError("Not in this mode.")
        return self.panel.request(action, **args)

    def cmd_overheat(self):
        """Overheat test, service page only. Two questions follow before anything gets hot."""
        why = self.overheat.refuse()
        if why:
            raise CommandError(why)
        self.want = "overheat"

    def cmd_unlock_arm(self):
        """The technician stands at the machine, holds the arm or has put a prop under it, and wants the doors open."""
        if not self.store["arm"]:
            raise CommandError("The doors are not held shut.")
        self.log("the technician has unlocked the doors although the arm hangs above the machine")
        self.store.put("arm", None)

    def cmd_calibrate(self, liquid: str, pumped_g: float, weighed_g: float):
        p = self.jug.pumps.get(liquid)
        ratio = float(weighed_g) / float(pumped_g)
        if p is None or not 0.7 < ratio < 1.4:
            raise CommandError("These numbers cannot be right. Measure again.")
        self.store.put("cal:" + liquid, round(p.g_per_rev * ratio, 4))
        self.store.put("weight_trend", None)
        self.log(f"pump {liquid} calibrated: {p.g_per_rev} g per revolution")
        return f"{p.g_per_rev:.3f} g per revolution"

    # --- what the screen shows ------------------------------------------------------------------------

    def snapshot(self) -> dict:
        inv, w, wall = self.inventory, self.wheel, self.clock.wall()
        d = self.line.dish
        shown = w.pocket(w.shown) if w.shown is not None else {}
        labels = {k: v["label"] for k, v in self.cfg.recipes["dishes"].items()}
        alarm = None
        if self.alarm is not None:
            alarm = {**self._with_arm(self.notes.text(self.alarm.code, self.alarm.info)), "locked": bool(self.store["locked"])}
        q = None
        if self.question:
            q = {**self.notes.text(self.question["code"], self.question.get("info")), "options": self.question["options"]}
            q = self._with_arm(q) if self._sends_inside(q["code"]) else q
        return {
            "mode": self.mode, "doing": self.doing, "paused": self.paused, "want": "loading" if self.opening else self.want, "clock": wall,
            "alarm": alarm, "question": q, "notes": self.notes.as_list(),
            "window": {"state": self.window_state, "label": shown.get("label"),
                       "order": shown.get("order"), "dish": shown.get("dish"), "why": shown.get("why"),
                       "confirmed": bool(shown.get("confirmed")), "since": shown.get("poured")},
            "flap": self.flap.state, "door_closed": self.io.get("door_closed"),
            "dish": {"n": d.n, "label": d.r["label"], "order": d.r["order"], "stage": d.stage,
                     "stage_label": LABEL[d.stage], "target": d.recipe.get("cook", {}).get("sauce_c")} if d else None,
            "next": {"n": x.n, "label": x.r["label"], "order": x.r["order"], "waits": x.parked} if (x := self.line.next) else None,
            "temp": self.cooking.temperature,
            "orders": [{"id": o["id"], "ref": o.get("ref"), "label": labels.get(o["dish"], o["dish"]), "state": o["s"],
                        "why": self.notes.text(o["why"])["title"] if o.get("why") else None, "since": o["t"],
                        "can_cancel": self.orders.can_cancel(o)}
                       for o in self.orders.all()[-30:]],
            "menu": [{"id": k, "label": v, "missing": inv.missing(k), "allergens":
                      self.cfg.recipes["dishes"][k].get("allergens", [])} for k, v in labels.items()],
            "slots": {n: {**inv.slot(n), "left_min": max(0, int(inv.left(n) // 60)) if inv.slot(n)["s"] == "ok" else None,
                          "openings_left": inv.openings_left(n) if inv.slot(n)["s"] == "ok" else None,
                          "row": inv.kind_of(n), "half": inv.places[n].lid, "minutes": round(inv.age(n) / 60) if inv.slot(n).get("t") else None,
                          "label": inv.label(inv.slot(n)["type"]) if inv.slot(n).get("type") else None,
                          "why": self.notes.text(inv.slot(n)["why"], {"slot": n, "slots": n})["title"]
                          if inv.slot(n).get("why") else None} for n in inv.slots},
            "held": (self.store["held"] or {}).get("home"),
            "lids": {h: "open" if self.lids.is_open(h) else "closed" if self.lids.is_closed(h) else "between"
                     for h in self.lids.halves},
            "lid_open_s": round(max(self.lids.open_for(h) for h in self.lids.halves)), "loading_side": self.loading_side,
            "requests": inv.requests(), "proposals": inv.proposals(),
            "types": {k: {"label": v["label"], "cup": v["cup"], "place": inv.vessels[v["cup"]]["place"]}
                      for k, v in inv.loads.items()},
            "bath": {"temp": self.bath.temp, "ready": self.bath.ready, "level": self.bath.level_ok,
                     "places": {p: ({"slot": b["slot"], "dish": b["dish"], "ready_in": round(self.bath.ready_in(p)),
                                     "left": round(self.bath.left(p))} if (b := self.bath.basket(p)) else None)
                                for p in self.bath.places}},
            "used_baskets": {"n": self.used.n, "steps": self.used.steps, "max": self.used.max},
            "jug": {"state": self.jug.state, "grams": self.jug.reading, "age_min": round(self.jug.age / 60),
                    "kept_for": x["order"] if (x := self.store["next"]) and x.get("parked") and self.jug.state == "full"
                    and self.jug.d.get("dish") == x["n"] else None},
            "liquids": {n: {"left": round(inv.liquid(n)["left"]), "full": self.cfg.machine["pumps"][n]["tank_g"],
                            "label": n.replace("_", " "), "blocked": inv.liquid(n).get("why")} for n in self.cfg.liquids},
            "pump_door_closed": self.io.get("pump_door_closed"), "lines_left_min": self.jug.lines_left_min,
            "bowls": w.bowls, "pockets": [w.pocket(i)["s"] for i in range(w.n)],
            "drum": {"state": self.content.state, "angle": self.drum.angle, "hot": self.overheat.hot},
            "counter_c": inv.product_c, "panel": self.panel.view() if self.panel else None,
            "warnings": self.cfg.warnings,
        }

    def public(self) -> dict:
        self.watched_t = self.clock.now()
        with self.snap_lock:
            return self.snap

    def run_forever(self, stop: threading.Event | None = None) -> None:
        while not (stop and stop.is_set()):
            try:
                self.scan()
            except Exception:                                        # nothing may end this loop
                self.failures += 1
                self.log(traceback.format_exc())
                try:
                    self._stop(StopFault("PROGRAM_ERROR", why="see events.log"))
                except Exception:
                    self.log(traceback.format_exc())
                self.clock.sleep(0.2)

    def shut_down(self) -> None:
        """Orderly end of the program."""
        if self.mode != "stopped":
            self._stop(StopFault("STOPPED_BY_PERSON"))
        for _ in range(20):                                          # the drives brake first, then their supply goes
            self.io.flush()
            self.power.scan()
            if not self.io.on("motion_permit") and not self.io.unsure:
                break
            self.clock.sleep(0.05)
        self.store.close()
