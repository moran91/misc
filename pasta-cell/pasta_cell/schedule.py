"""When should the loader do what? Pure calculation on forecasts, without hardware.

There is one loader, one jug, one drum and a few places in the water bath. The drum works on one dish while the next
one is prepared. Every dish needs the loader three times:
    dip     basket from the rack into the bath         at a moment this file chooses
    fill    extras and jug into the washed drum        when the drum is free
    serve   basket out of the bath, into the drum, then the finish cup       when the sauce is hot
The dip has to end when the sauce is hot: later costs time, much earlier spoils the pasta (rule 13).
"""


def best_start(now: float, earliest: float, due: float, seconds: float, busy) -> float:
    """When to begin a trip of `seconds` that should begin at `due` and must not begin before `earliest`.
    busy: [(from, to)] when the loader is needed elsewhere. Rather a little early than late: early costs nothing but
    a longer bath, late lets the drum wait."""
    t = due
    for s, e in sorted(busy, reverse=True):
        if t < e and t + seconds > s:
            t = s - seconds
    if t >= max(earliest, now):
        return t
    t = max(due, now)
    for s, e in sorted(busy):
        if t < e and t + seconds > s:
            t = e
    return t


def dip_window(need: float, way: float, trip: float, dip_s: float, dip_max_s: float, spare: float, reserve: float):
    """(earliest, due) start of the trip into the bath, for a basket that should be at the drum at `need`.
    way: seconds from lifting the basket to the drum; trip: from the rack into the water; spare: seconds the dip should
    be finished before it is needed; reserve: of the time between dip_s and dip_max_s that must remain for delays."""
    lift = need - way
    due = lift - dip_s - spare - trip
    slack = max(0.0, dip_max_s - dip_s - spare)
    earliest = due - max(0.0, slack - min(reserve, slack / 2))
    return earliest, due
