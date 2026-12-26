"""One fault, once: two dishes are ordered, the fault strikes at a chosen stage of the first one, a person reacts to
what the machine tells them, and in the end the repaired machine has to make one more good dish."""

import random

from .faults import FAULTS, LENGTH
from .operator import Person
from .rig import Rig

LIMIT_S = 4 * 3600.0
LONG_STEAM_G = 80.0                     # a dish that is cooked without waiting loses 30 to 60 g
SAFE_CODES = ("STOPPED_BY_PERSON",)


def run_case(name: str, stage: str, seed: int = 1, wiring=None, trace=None, overrides=None) -> dict:
    f = FAULTS[name]
    r = random.Random(f"{name}/{stage}/{seed}")
    dishes = list(_recipes(overrides))
    a = f.recipe or r.choice(dishes)
    b = r.choice(dishes)
    b = f.second or b
    with Rig(seed=r.randrange(10 ** 6), wiring=wiring, allow=f.extra, overrides=overrides) as rig:
        w = rig.world
        rig.dish_a = a
        person = rig.person = Person(rig, r)
        rig.fill_everything()
        rig.machine.content.set_clean()
        if trace:
            rig.after_scan.append(trace)
        res = {"fault": name, "group": f.group, "text": f.text, "stage": stage, "seed": seed, "dish": a, "hung": False}
        if not rig.run(300, lambda: rig.machine.mode == "ready"):
            return {**res, "ok": False, "problems": ["did not start"], "violations": rig.monitor.found}
        t0 = [None]
        air = [w.air]
        rig.after_scan.append(lambda rig: air.__setitem__(0, max(air[0], w.air)))

        def strike(rig):
            if t0[0] is None:
                t0[0] = w.t
                f.act(rig, r)

        def at_stage(rig, dish, s):
            if s == stage and t0[0] is None and dish.n == 1:
                lo, hi = f.window.get(stage, (0.0, LENGTH.get(stage, 10.0)))
                rig.later(r.uniform(lo, hi), strike)

        if stage in ("ORDER", "IDLE"):
            strike(rig)
            if stage == "IDLE":
                rig.run(r.uniform(5, 60))
        rig.on_stage.append(at_stage)
        orders = [_order(rig, a), _order(rig, b)]

        def finished():
            m = rig.machine
            if person.technician >= 3:
                return True
            if m is None or m.mode != "ready" or m.line.dish or m.line.next or person.job or w.flap_open or rig._later:
                return False
            if any((m.orders.get(o) or {}).get("s") in ("waiting", "making", "ready") for o in orders):
                return False
            return not w.wheel.busy and not (w.window_bowl and w.window_bowl.food.mass > 5)

        done = rig.run(LIMIT_S, finished) and person.technician < 3
        m = rig.machine
        if not done:
            res["hung"] = True
        start = t0[0] if t0[0] is not None else 1e9
        stops = [c for t, c in person.alarms if t > start]
        res.update(
            struck=t0[0] is not None, t_fault=round(start, 1), stops=stops, titles=dict(person.told),
            person=list(person.did), technician=person.technician,
            orders=[(m.orders.get(o) or {}).get("s", "?") for o in orders] if m else ["?"] * 2,
            first_stop_after=next((round(t - start, 1) for t, c in person.alarms if t > start), None))
        # The technician repairs whatever is still broken; then one more dish must be perfect.
        res["after"] = False
        if done:
            rig.repair()
            before = len(person.alarms)
            o = _order(rig, "gnocchi_rose")
            res["after"] = rig.run(4000, lambda: rig.machine.orders.get(o)["s"] in ("served", "failed")
                                   and rig.machine.line.dish is None) and rig.machine.orders.get(o)["s"] == "served" \
                and len(person.alarms) == before
        if rig.machine is not None:
            rig.check_records()
            res["records"] = [(x["n"], x["dish"], x["result"], x.get("why")) for x in rig.machine.records.read_all()
                              if "event" not in x]
            res["steam"] = {str(x["n"]): x.get("steam_g") or 0 for x in rig.machine.records.read_all() if "event" not in x}
            res["log"] = rig.whole_log()
        res["air_max"] = round(air[0], 2)
        res["served"] = len(rig.monitor.served)
        res["violations"] = rig.monitor.found
        res["seconds"] = round(w.t)
        res["problems"] = _judge(f, res)
        res["ok"] = not res["problems"]
        return res


def _recipes(overrides):
    from .. import config
    return config.load(overrides=overrides).recipes["dishes"]


def _order(rig, dish) -> int:
    """Like the till: tries again while the machine takes no orders (sauce hoses due, overheat test)."""
    while rig.machine is None or rig.machine.jug.lines_due or rig.machine.mode == "overheat" or rig.machine.want == "overheat" \
            or rig.world.electrician_here and rig.machine.mode != "ready":
        rig.scan()
        assert rig.world.t < LIMIT_S
    return int(rig.press("order", dish=dish))


def _judge(f, res) -> list[str]:
    bad = [f"rule {r}: {text} (at {t} s)" for t, r, text in res["violations"]]
    if res["hung"]:
        bad.append("does not get going again" if res["technician"] >= 3 else "hung: no end after four hours")
    if not res["struck"]:
        bad.append("the fault never struck")
    switched_off = "switches the machine off and on" in res["person"]
    # The weight of the steam is a calculation. A dish that had to wait long has lost so much that the bowl may look 2 % too light.
    steamy = [int(n) for n, g in res.get("steam", {}).items() if g > LONG_STEAM_G]
    for c in dict.fromkeys(res["stops"]):
        if c == "FOOD_STUCK_IN_DRUM" and steamy:
            continue
        if c not in f.stop and not (switched_off and c in ("POWER_UP", "RESTARTED")):
            bad.append(f"stopped with {c}")
    if not f.quiet_ok and not res["stops"]:
        bad.append("nobody was told")
    fair = ("SAUCE_AMOUNT",)                                     # see WIDENED: tomato that stays in the jug
    for n, dish, result, why in res.get("records", []):
        if why == "WEIGHT_OFF" and n in steamy:
            continue
        if why and why not in f.dish + ("INTERRUPTED",) * bool(f.stop) + fair:
            bad.append(f"dish {n} refused: {why}")
    if not res["hung"] and not res["after"]:
        bad.append("not healthy afterwards")
    return bad


def cases(seeds=(1,)) -> list[tuple]:
    return [(n, s, k) for n, f in FAULTS.items() for s in f.stages for k in seeds]
