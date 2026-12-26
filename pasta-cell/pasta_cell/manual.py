"""Cleaning mode and manual (jog) mode. Both can only be entered when the machine is idle, and both use the same
interlocks as the automatic mode."""

from .dosing import PumpStopped
from .errors import CommandError, CupFault, DishFault, Refused, StopFault
from .kernel import TICK


class Panel:
    """A page with buttons; one action at a time."""

    idle_limit_s = 900                            # nobody presses anything: back to automatic

    def __init__(self, m):
        self.m = m
        self.job = None
        self.busy = ""
        self.message = ""
        self.leave = False

    def request(self, action: str, **args) -> str:
        if action == "done":
            if self.busy:
                raise CommandError("Wait until the present step is finished.")
            self.leave = True
            return ""
        if self.busy or self.job:
            raise CommandError("Wait until the present step is finished.")
        f = getattr(self, "do_" + action, None)
        if f is None:
            raise CommandError("Unknown step.")
        self.job = (action, f, args)
        return ""

    async def run(self) -> None:
        since = self.m.clock.now()
        while not self.leave:
            await TICK
            if self.job is None:
                if self.m.clock.now() - since > self.idle_limit_s:
                    return
                continue
            action, f, args = self.job
            self.busy, self.message = action, ""
            try:
                self.message = "Done."
                await f(**args)
            except Refused as r:                  # an interlock: tell the person, nothing has moved
                self.message = "Not possible: " + r.why + "."
            except PumpStopped as p:
                self.message = "Not possible: " + p.why + "."
            except (DishFault, CupFault) as f_:
                self.message = self.m.notes.text(f_.code, f_.info)["title"]
            except (TypeError, ValueError, KeyError) as e:
                self.message = f"This input makes no sense ({e})."
            finally:
                self.busy, self.job = "", None
                since = self.m.clock.now()

    def view(self) -> dict:
        return {"busy": self.busy, "message": self.message}


class Cleaning(Panel):
    async def do_wash(self) -> None:
        """Drum, four cycles; with detergent if a person has put some in."""
        await self.m.wash.run(4)
        self.m.cooking.after_wash()
        await self.m.drum.tilt_to(self.m.drum.load)

    async def do_clean_lines(self) -> None:
        """The four sauce hoses: sauce back into the containers, hot water through the hoses into the jug, hoses empty."""
        m, j = self.m, self.m.jug
        if not j.standing or j.reading > j.j["tare_ok_g"][1]:
            raise Refused("an empty jug has to stand in its place")
        if not await j.powered(20.0):
            raise Refused("the door in front of the pumps is open")
        m.say("Sauce goes back into the containers")
        before, sound = m.store["lines"], not j.lines_spoiled
        j.spoil_lines("RINSE_BROKEN_OFF")                      # from now on nobody knows where the hoses hang if this stops half way
        if sound:
            for p in j.pumps.values():
                await p.check_memory()
                await p.turn(-(1.2 * p.hose - min(p.air or 0.0, p.warm)) / p.g_per_rev, p.cfg["rpm"])
        if await m.ask("LINES_WATER", {"done": "The hoses hang in the hot water, the door is closed", "no": "Do not rinse now, the hoses are still in their containers"}) != "done":
            m.store.put("lines", before)
            m.say("")
            return
        await j.powered()
        await j.rinse_lines(lambda name: m.say(f"Rinsing: {name}"))
        m.say("")
        await m.ask("LINES_BACK", {"done": "The hoses are back in their containers"})
        j.lines_clean()

    async def do_doors(self) -> None:
        """The loader drives away first, then the doors are unlocked (see Machine._live)."""
        self.m.want = "doors"
        self.leave = True

    async def do_drum_down(self) -> None:
        """Mouth down over the trough, for wiping."""
        await self.m.trough.move("wash")
        await self.m.drum.tilt_to(self.m.drum.pour)

    async def do_drum_up(self) -> None:
        await self.m.drum.tilt_to(self.m.drum.load)


class Manual(Panel):
    """Jogging. Distances are small on purpose."""

    MAX_STEP = {"x": 100.0, "y": 100.0, "z": 100.0, "tilt": 30.0}

    async def do_jog(self, axis: str, by: float) -> None:
        lo, by = self.m.loader, float(by)
        if axis not in self.MAX_STEP:
            raise ValueError(axis)
        if abs(by) > self.MAX_STEP[axis]:
            raise Refused(f"one step is at most {self.MAX_STEP[axis]:.0f}")
        a = getattr(lo, axis)
        want = min(max(a.pos + by, a.min), a.max)
        if axis == "z":
            await lo.z_to(want + a.world_offset, 0.3)
        elif axis == "tilt":
            await lo.tilt_to(want, 0.3)
        else:
            x, y, _ = lo.here
            await lo.xy_to(*((want + a.world_offset, y) if axis == "x" else (x, want + a.world_offset)), 0.3)

    def request(self, action: str, **args) -> str:
        """Nobody is inside while a drive has power. An open door has stopped the machine already."""
        if action != "done" and not self.m.flap.locked:
            raise CommandError("Close the bowl window first. By hand the machine moves only when all doors and the window are closed.")
        return super().request(action, **args)

    async def do_goto(self, place: str) -> None:
        lo = self.m.loader
        if place in lo.geo.places:
            await lo.above(place)
        elif place == "gate":
            await lo.to_gate()
        elif place == "pour":
            await lo.to_gate()
            await self.m.drum.tilt_to(self.m.drum.load)
            await lo.go(lo.geo.pour_x, lo.geo.pour_y, lo.geo.pour_z)
        else:
            raise ValueError(place)

    async def do_tool(self, open: bool) -> None:
        if open:
            await self.m.loader.open_tool()
        else:
            await self.m.loader.close_tool()

    async def do_drum(self, place: str) -> None:
        d = self.m.drum
        await d.tilt_to({"load": d.load, "cook": d.cook, "pour": d.pour}[place])

    async def do_spin(self, on: bool) -> None:
        d = self.m.drum
        if on:
            await d.spin(self.m.cfg.machine["drum"]["rpm_gentle"])
        else:
            d.stop_spin()

    async def do_trough(self, place: str) -> None:
        if place not in ("wash", "park"):
            raise ValueError(place)
        await self.m.trough.move(place)

    async def do_wheel(self, pocket: int, station: int) -> None:
        await self.m.wheel.go(int(pocket), int(station) % self.m.wheel.n)

    async def do_lid(self, side: str, open: bool) -> None:
        if side not in self.m.lids.halves:
            raise ValueError(side)
        self.m.lids.ask(side, "open" if open else "closed")

    async def do_pump(self, liquid: str, grams: float) -> None:
        """Pumps into the jug and reads the jug scale: shows how good the pump and its calibration are."""
        grams, j = float(grams), self.m.jug
        if not 0 < grams <= 200:
            raise Refused("1 to 200 g")
        if j.state not in ("clean", "dirty") or not j.standing or j.reading > j.j["tare_ok_g"][1] + 400:
            raise Refused("an empty jug has to stand in its place")
        j.set_dirty()                                      # afterwards a person changes the jug
        self.m.inventory.take(liquid, grams)
        got, per_rev = await j.try_out(liquid, grams)
        self.message = f"planned {grams:.1f} g, weighed {got:.1f} g ({per_rev:.3f} g per revolution)"

    async def do_wash(self) -> None:
        await self.m.wash.run()
        self.m.cooking.after_wash()
        await self.m.drum.tilt_to(self.m.drum.load)

    async def run(self) -> None:
        await super().run()
        m = self.m
        if m.content.state == "dirty":
            await self.do_wash()
        m.drum.stop_spin()
        held = m.store["held"]
        if held:
            raise StopFault("UNKNOWN_CUP")
        m.lids.close_all()
        await m.loader.to_gate()

    def view(self) -> dict:
        lo = self.m.loader
        pos = {}
        if lo.known:
            x, y, z = lo.here
            pos = {"x": round(x, 1), "y": round(y, 1), "z": round(z, 1), "tilt": round(lo.tilt.pos, 1),
                   "tool": round(lo.grip.pos, 2)}
        return {**super().view(), "pos": pos, "places": list(lo.geo.places), "drum": self.m.drum.angle}
