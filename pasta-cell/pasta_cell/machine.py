"""The machine as a whole: the scan loop, the supervisor, the modes and the commands from the screen."""

import queue
import threading
import time as _time
import traceback
from collections import deque
from contextlib import contextmanager
from pathlib import Path

from .content import Content
from .cooking import Cooking
from .dish import LABEL
from .dosing import Dosing
from .drum import RelayCookHead
from .errors import CommandError, CupFault, DishFault, Fault, Refused, SafetyTrip, StopFault
from .guard import Guard
from .inventory import Inventory
from .io import Io
from .kernel import TICK, first
from .line import Keeper, Line
from .loader import Loader
from .manual import Cleaning, Manual
from .notes import Notes
from .orders import Orders
from .power import Lock, Power
from .recovery import Recovery
from .scales import Scales
from .store import Records, StorageError, Store
from .trough import Trough
from .wash import Wash
from .wheel import Wheel

DEVICE_LABEL = {"relay_a": "relay module A", "relay_b": "relay module B", "analog": "analog output module",
                "wrist_scale": "loader scale", "bowl_scale": "bowl scale", "food_ir": "food thermometer",
                "drum_angle": "drum angle sensor", "temps": "counter thermometer", "counter": "water meter module"}


class Machine:
    """modes: stopped     outputs safe, waits for a person to press Start (alarm says why)
              recovering  see recovery.py
              ready       works through the orders
              loading     motors off, door unlocked
              cleaning, manual"""

    def __init__(self, cfg, buses: dict, clock, data_dir, sync: bool = True):
        self.cfg, self.clock, self.buses = cfg, clock, buses
        t = cfg.control["timing"]
        self.scan_s, self.stale_s, self.lost_s = t["scan_s"], t["stale_s"], t["lost_s"]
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
        self.wheel = Wheel(self, buses)
        self.dosing = Dosing(self, buses)
        self.wash = Wash(self)
        self.inventory = Inventory(self)
        self.orders = Orders(self)
        self.cooking = Cooking(self)
        self.wheel_lock = Lock(clock)
        self.line, self.keeper = Line(self), Keeper(self)
        self.panel = None                         # cleaning or manual mode, while active

        self.mode = "stopped"
        self.task = None                          # the one activity of the machine, a coroutine
        self.doing = ""
        self.window_state = "none"
        self.want = None                          # loading, cleaning or manual, as soon as the present dish is done
        self.paused = False
        self.question = None                      # {"code", "options", "answer"}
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
            and self.want is None and not self.steps and (self.paused or self.orders.next() is None)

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
        pumps = list(self.dosing.pumps.values())
        busy = [p for p in pumps if p.busy]
        if busy:
            min(busy, key=lambda p: p.tried).poll()
        elif self.turn % 5 == 0:
            pumps[self.turn // 5 % len(pumps)].poll()

    def _advance(self, trip) -> None:
        """Let the activity go on until its next await, or hand it the trouble."""
        if self.task is None:
            if trip:
                self._stop(trip)
            return
        try:
            if trip:
                self.task.throw(trip)
            else:
                self.task.send(None)
        except StopIteration:
            self.task = None
        except StopFault as f:
            self._stop(f)
        except Fault as f:
            self._stop(StopFault(f.code, **f.info))
        except Refused as r:
            unseen = self._unseen()                                  # refused only because nobody could look?
            self._stop(StopFault("DEVICE_LOST", device=unseen) if unseen else StopFault("INTERLOCK", why=r.why))
        except StorageError as e:
            self._stop(StopFault("STORAGE", why=str(e)))
        except Exception as e:                                       # a mistake in this program: outputs off, person called
            self.log(traceback.format_exc())
            self._stop(StopFault("PROGRAM_ERROR", why=f"{type(e).__name__}: {e}"))

    def _stop(self, fault: StopFault) -> None:
        if self.task is not None:
            self.task.close()
            self.task = None
        self.power.off()
        self.io.set("door_unlock", True)
        self.wheel_lock.owner = None
        self.steps.clear()
        self.line, self.keeper = Line(self), Keeper(self)
        self.panel = self.question = self.want = None
        self.guard.flowing = False
        self.mode, self.doing = "stopped", ""
        self.alarm = fault
        self.beep(8)
        self.log(f"STOPPED: {fault}")
        try:
            if self.cfg.messages.get(fault.code, {}).get("locked"):
                self.store.put("locked", {"code": fault.code, "info": fault.info})
            if fault.code == "CUP_LOST" and fault.info.get("inside"):
                self.content.set_unknown()                          # the cup itself may lie in the drum
            self.store.put("running", None)
        except StorageError as e:
            self.log(f"journal: {e}")

    # --- supervisor -----------------------------------------------------------------------------------

    def _supervise(self) -> StopFault | None:
        self.wheel.watch()
        faults = [self.wash.watch(), self.drum.watch(), self.loader.watch_cup()]
        if self.mode in ("stopped", "loading"):
            return None
        io = self.io
        if io.on("motion_permit") and not io.get("safety_ok"):
            now = self.clock.now()
            if now - io.read_t["relay_a"] > self.stale_s:
                return StopFault("DEVICE_LOST", device=DEVICE_LABEL["relay_a"])
            return SafetyTrip("DOOR_OPEN" if not io.get("door_closed") else "EMERGENCY_STOP")
        lost = self.lost_devices()
        if lost:
            return StopFault("DEVICE_LOST", device=", ".join(lost))
        if not io.get("thermostat_ok"):
            return StopFault("THERMOSTAT")
        return next((f for f in faults if f), None) or self._too_long()

    def _too_long(self) -> StopFault | None:
        """Every wait in this program has its own limit. This is the net below them, in case one was forgotten: the
        machine must never stand there without telling anybody why."""
        now, limit = self.clock.now(), self.cfg.control["waits"]["step_max_s"]
        if self.io.get("hand") or self.question or self.mode not in ("ready", "recovering"):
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
            out += [p.label + " pump" for p in self.dosing.pumps.values() if lost(p.drive.stats)]
            if self.wheel.awake and not self.io.get("hand") and lost(self.wheel.drive.stats):
                out.append("bowl wheel drive")
        return out

    # --- the life of the machine ----------------------------------------------------------------------

    async def _live(self) -> None:
        """Everything between Start and the next stop."""
        self.mode, self.started_t = "recovering", self.clock.now()
        self.store.put("running", True)
        self.io.set("door_unlock", False)
        await Recovery(self).run()
        while True:
            self.mode, self.doing = "ready", ""
            await first(self.line.run(), self.keeper.run())
            want, self.want = self.want, None
            if want == "loading":
                self.doing = "Loader moves aside"
                p = self.cfg.control["loader"]["parked"]
                await self.loader.go(p["x"], p["y"], self.loader.geo.travel_z)
                break
            self.mode = want
            self.panel = Cleaning(self) if want == "cleaning" else Manual(self)
            try:
                await self.panel.run()
            finally:
                self.panel = None
        self.power.off()
        self.io.set("door_unlock", True)
        self.store.put("running", None)
        self.mode, self.doing = "loading", ""

    async def hand_free(self) -> None:
        """Wait until the bowl window has been free for a moment (rule 6). _ask_for_things tells the person."""
        while self.io.get("hand") or self.io.since("hand") < self.cfg.control["waits"]["hand_clear_s"]:
            await TICK

    async def ask(self, code: str, options: dict) -> str:
        """Show a question with buttons and wait for the answer."""
        self.question = {"code": code, "options": options, "answer": None}
        self.beep(4)
        try:
            while self.question["answer"] is None:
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
        # Ready only while it is certain: once a hand has been in, the wheel has to look first whether the bowl is
        # still there. The warning stays until it is certain that the bad bowl is gone.
        state = {"dish": "none" if w.shown in w.doubt else "ready", "waste": "do_not_serve"}.get(shown["s"], "none")
        self.window_state = "none" if w.busy or w.shown is None else state
        io.set("ready_light", self.window_state == "ready")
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
        if self.mode in ("ready", "recovering", "cleaning") and self.io.get("hand") \
                and self.io.since("hand") > self.cfg.control["waits"]["hand_long_s"]:
            n.show("HAND_LONG")
        else:
            n.clear("HAND_LONG")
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
            n.clear("BOWLS_LOW")
            n.clear("LOAD_CUPS")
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
        waiting = self.orders.waiting()
        if waiting and self.line.dish is None and self.line.next is None and self.orders.next() is None:
            need = sorted({x for o in waiting for x in self.inventory.missing(o["dish"])})
            n.show("LOAD_CUPS", need=", ".join(need))
        else:
            n.clear("LOAD_CUPS")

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
        if self.clock.now() - io.read_t["relay_a"] > self.stale_s:
            raise CommandError("The relay module does not answer. Is the control cabinet switched on?")
        if not io.get("door_closed"):
            raise CommandError("Close the loading door first.")
        if not io.get("safety_ok"):
            raise CommandError("Pull out the red emergency stop button first.")
        if not io.get("thermostat_ok"):
            raise CommandError("The overheating protection of the cooker has tripped. Press its reset button first.")

    def cmd_repaired(self):
        """Pressed by the technician, never by the staff: the page asks once more."""
        if not self.store["locked"]:
            raise CommandError("There is nothing to confirm.")
        self.log(f"confirmed as repaired: {self.store['locked']['code']}")
        self.store.put("locked", None)
        self.alarm = StopFault("POWER_UP")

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

    def cmd_order(self, dish: str, ref: str | None = None):
        o = self.orders.add(dish, ref)
        self.log(f"order {o['id']}: {dish}")
        return str(o["id"])

    def cmd_cancel(self, order: int):
        self.orders.cancel(int(order))

    def _wish(self, what: str) -> str:
        if self.mode != "ready":
            raise CommandError("Not now. First the machine must be started and ready.")
        self.want = what
        return "The machine finishes the present dish first." if self.line.dish else ""

    def cmd_load(self):
        if self.mode == "stopped":                       # motors are off and the door is open anyway
            self.mode = "loading"
            return ""
        return self._wish("loading")

    def cmd_load_cancel(self):
        if self.want == "loading":
            self.want = None

    def cmd_set_slot(self, slot: str, type: str | None = None):
        if self.mode not in ("loading", "stopped"):
            raise CommandError("Press \"Load cups\" first.")
        held = self.store["held"]
        if held and held["slot"] == slot:
            raise CommandError("The machine holds the cup of this place. Leave the place empty.")
        self.inventory.load(slot, type)
        self.notes.clear("CUP_GONE", slot)
        for code in ("CUP_NOT_FOUND", "CUP_EMPTY", "WRONG_CUP", "CUP_PARTLY_FULL", "CUP_TOO_FULL", "OUT_TOO_LONG"):
            self.notes.clear(code, slot)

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

    def cmd_calibrate(self, liquid: str, pumped_g: float, weighed_g: float):
        p = self.dosing.pumps.get(liquid)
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
            alarm = {**self.notes.text(self.alarm.code, self.alarm.info), "locked": bool(self.store["locked"])}
        q = None
        if self.question:
            q = {**self.notes.text(self.question["code"]), "options": self.question["options"]}
        return {
            "mode": self.mode, "doing": self.doing, "paused": self.paused, "want": self.want, "clock": wall,
            "alarm": alarm, "question": q, "notes": self.notes.as_list(),
            "window": {"state": self.window_state, "label": shown.get("label"),
                       "order": shown.get("order"), "dish": shown.get("dish"), "why": shown.get("why"),
                       "since": shown.get("poured")},
            "hand": self.io.get("hand"), "door_closed": self.io.get("door_closed"),
            "dish": {"n": d.n, "label": d.r["label"], "order": d.r["order"], "stage": d.stage,
                     "stage_label": LABEL[d.stage], "target": d.recipe.get("cook", {}).get("target_c")} if d else None,
            "next": self.line.next.r["label"] if self.line.next else None,
            "temp": self.cooking.temperature,
            "orders": [{"id": o["id"], "ref": o.get("ref"), "label": labels.get(o["dish"], o["dish"]), "state": o["s"],
                        "why": self.notes.text(o["why"])["title"] if o.get("why") else None, "since": o["t"]}
                       for o in self.orders.all()[-30:]],
            "menu": [{"id": k, "label": v, "missing": inv.missing(k), "allergens":
                      self.cfg.recipes["dishes"][k].get("allergens", [])} for k, v in labels.items()],
            "slots": {n: {**inv.slot(n), "minutes": round(inv.age(n) / 60) if inv.slot(n).get("t") else None,
                          "label": inv.label(inv.slot(n)["type"]) if inv.slot(n).get("type") else None,
                          "why": self.notes.text(inv.slot(n)["why"], {"slot": n, "slots": n})["title"]
                          if inv.slot(n).get("why") else None} for n in inv.slots},
            "held": (self.store["held"] or {}).get("slot"),
            "max_age_min": self.cfg.machine["rack"]["max_age_min"],
            "types": {"kit": {k: v["label"] for k, v in inv.kits.items()},
                      "finish": {k: v["label"] for k, v in inv.finishes.items()}},
            "liquids": {n: {"left": round(inv.liquid(n)["left"]), "full": self.cfg.machine["pumps"][n]["tank_g"],
                            "label": n.replace("_", " "), "blocked": inv.liquid(n).get("why")} for n in self.cfg.liquids},
            "bowls": w.bowls, "pockets": [w.pocket(i)["s"] for i in range(w.n)],
            "drum": {"state": self.content.state, "angle": self.drum.angle},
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
        for _ in range(3):
            self.io.flush()
        self.store.close()
