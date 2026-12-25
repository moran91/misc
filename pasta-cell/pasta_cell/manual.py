"""Cleaning mode and manual (jog) mode. Both can only be entered when the machine is idle, and both use the same
interlocks as the automatic mode."""

from .errors import CommandError, CupFault, DishFault, Refused, StopFault
from .kernel import TICK, gather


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
                await f(**args)
                self.message = "Done."
            except Refused as r:                  # an interlock: tell the person, nothing has moved
                self.message = "Not possible: " + r.why + "."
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

    async def do_sauces_to_cold(self) -> None:
        await self.m.dosing.all_to_cold()

    async def do_rinse_lines(self, liquid: str | None = None) -> None:
        """The person has put the suction tubes into hot water: pump it through into the drum, then into the drain."""
        m = self.m
        if m.content.state != "clean":
            raise Refused("the drum is not clean")
        m.content.set_dirty()
        pumps = [m.dosing.pumps[liquid]] if liquid else list(m.dosing.pumps.values())
        for p in pumps:
            p.set_gap(None)
        try:
            await gather(*(p.turn(2.0 * p.line) for p in pumps))
            await gather(*(p.turn(-1.1 * p.line) for p in pumps))
        finally:
            for p in pumps:
                p.set_gap(None)
                m.inventory.block_liquid(p.name, "LINE_RINSED")
        await self.do_wash()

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

    async def do_goto(self, place: str) -> None:
        lo = self.m.loader
        if place in lo.geo.slots:
            await lo.to_slot(place)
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

    async def do_pump(self, liquid: str, grams: float) -> None:
        """For calibration: a cup on a kitchen scale is held under the nozzle... with the drum as catcher."""
        grams = float(grams)
        if not 0 < grams <= 200:
            raise Refused("1 to 200 g")
        m = self.m
        if m.content.state == "food":
            raise Refused("there is food in the drum")
        m.content.set_dirty()
        got = await m.dosing.pumps[liquid].dose(grams)
        m.inventory.take(liquid, grams)
        self.message = f"{got:.1f} g pumped"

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
        await m.loader.to_gate()

    def view(self) -> dict:
        lo = self.m.loader
        pos = {}
        if lo.known:
            x, y, z = lo.here
            pos = {"x": round(x, 1), "y": round(y, 1), "z": round(z, 1), "tilt": round(lo.tilt.pos, 1),
                   "tool": round(lo.grip.pos, 2)}
        return {**super().view(), "pos": pos, "slots": list(lo.geo.slots), "drum": self.m.drum.angle}
