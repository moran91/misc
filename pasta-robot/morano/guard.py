"""Every command to a motor, valve or heater passes through here first.

These rules repeat the hard-wired interlocks (safety relay, limit switches); they do not replace
them. A refused command is a bug or a broken sensor, so it raises and the lane stops.
"""


class Interlock(Exception):
    pass


class Guard:
    CLEAR = 45      # deg: up to here the basket stays on the boiler side, away from the shuttle
    ZONE = 260      # mm: the shuttle is "in" a lane when it is closer than this to its centre

    def __init__(self, hal, machine: dict, lanes):
        self.hal, self.m, self.lanes = hal, machine, list(lanes)
        self.food_in = dict.fromkeys(lanes, False)     # the controller marks a drum as holding food
        self.last: dict[str, object] = {}

    def get(self, tag):
        return self.hal.get(tag)

    def lane_x(self, lane):
        return self.m["lanes"][lane]["x"]

    def shuttle_in(self, lane):
        x = self.lane_x(lane)
        return (abs(self.get("shuttle.pos") - x) < self.ZONE
                or abs(self.last.get("shuttle.target", 0) - x) < self.ZONE)

    def set(self, tag, value):
        why = self.check(tag, value)
        if why:
            raise Interlock(f"{tag} = {value} refused: {why}")
        self.last[tag] = value
        self.hal.set(tag, value)

    def halt(self, axis):
        """Stopping a motor where it stands is always allowed."""
        self.last.pop(f"{axis}.target", None)
        self.hal.set(f"{axis}.stop", False)               # so that a second stop is sent as well
        self.hal.set(f"{axis}.stop", True)

    def check(self, tag, value):
        g = self.get
        head, rest = tag.split(".", 1)
        if tag.endswith(".target") and not g(tag[:-6] + "homed"):
            return "it has not found its start position yet"
        up = lambda L: not g(f"{L}.basket.homed") or g(f"{L}.basket.pos") > 60      # unknown counts as up
        if head in self.lanes:
            L = head
            if rest == "basket.target":
                if value > self.CLEAR and not g("shuttle.homed"):
                    return "nobody knows where the shuttle is"
                if value > self.CLEAR and self.shuttle_in(L):
                    return "the shuttle is over this lane"
                if value > 60 and g(f"{L}.drum.tilt") < 75:
                    return "the drum is not upright"
            elif rest == "drum.tilt_target":
                if value < 75 and up(L):
                    return "the basket is over the drum"
                if value < 0:
                    inside = g(f"{L}.drawer.pos")
                    if self.food_in[L] and not (inside > 395 and g(f"{L}.bowl.present") and g(f"{L}.bowl.empty")):
                        return "no empty bowl under the drum"
                    if not self.food_in[L] and inside > 5:
                        return "the drawer is in the way of the rinse water"
            elif rest == "drawer.target" and value > 0:
                if not self.food_in[L] or g(f"{L}.drum.tilt") > 60:
                    return "nothing to pour yet"
            elif rest == "rinse.on" and value:
                if self.food_in[L]:
                    return "there is food in the drum"
                if g(f"{L}.drawer.pos") > 5:
                    return "the drawer is in"
            elif rest == "gate.open" and value:
                if up(L) or g(f"{L}.basket.pos") > 5:
                    return "the basket is not in the water"
            elif rest == "carousel.target" or (rest == "carousel.home" and value):
                if g(f"{L}.gate.open"):
                    return "the gate is open"
                if not g(f"{L}.lid.closed"):
                    return "the carousel lid is open"
            elif rest == "drum.power" and value > 0:
                if self.last.get(f"{L}.drum.rpm", 0) < 5:
                    return "the drum is not turning"
                if g(f"{L}.drum.wall_c") > 200:
                    return "the drum is too hot"
        elif tag == "shuttle.target":
            for L in self.lanes:
                if abs(value - self.lane_x(L)) < self.ZONE and (
                        not g(f"{L}.basket.homed") or
                        g(f"{L}.basket.pos") > self.CLEAR or self.last.get(f"{L}.basket.target", 0) > self.CLEAR):
                    return f"basket {L} is up"
        elif head == "pump" and value > 0:
            if not any(abs(g("shuttle.pos") - self.lane_x(L)) < 5 and g(f"{L}.drum.tilt") > 25 for L in self.lanes):
                return "no drum under the nozzles"
        elif head == "auger" and value > 0:
            if abs(g("shuttle.pos") - self.m["augers"][rest]["x"]) > 5 or self.last.get("cup.open"):
                return "the cup is not under this auger"
        elif tag == "cup.open" and value:
            spots = [self.lane_x(L) for L in self.lanes] + [self.m["shuttle"]["waste_x"]]
            if not any(abs(g("shuttle.pos") - x) < 5 for x in spots):
                return "no drum under the cup"
        return None
