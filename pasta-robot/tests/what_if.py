"""How wrong can the assumptions be? One lane at 12 orders/h, 4 evenings each."""
from multiprocessing import Pool

from helpers import service
from report import grade


def heat(x): return lambda sim, ctl: setattr(sim, "heat_scale", x)
def jams(x): return lambda sim, ctl: setattr(sim, "bridge_rate", 0.004 * x)
def pumps_off(x): return lambda sim, ctl: sim.pump_err.update({k: x for k in sim.pump_err})


def slow_augers(x):
    def f(sim, ctl):
        sim.cfg = {**sim.cfg, "augers": {k: {**a, "g_s": a["g_s"] * x} for k, a in sim.cfg["augers"].items()}}
    return f


CASES = {
    "as designed": {}, "heat reaches the food 40% slower": dict(tweak=heat(0.6)),
    "heat reaches the food 60% slower": dict(tweak=heat(0.4)),
    "toppings jam 10x more often": dict(tweak=jams(10)), "toppings jam 50x more often": dict(tweak=jams(50)),
    "augers feed at half speed": dict(tweak=slow_augers(0.5)), "augers feed at a quarter speed": dict(tweak=slow_augers(0.25)),
    "pumps give 10% too little": dict(tweak=pumps_off(0.9)),
    "staff take 2 min to collect a dish": dict(staff_delay=120.0), "staff take 5 min to refill anything": dict(react_s=300),
}


def one(job):
    name, seed = job
    return name, grade(*service(per_hour=12, lanes=("A",), seed=300 + seed, **CASES[name]))


if __name__ == "__main__":
    rows = {}
    with Pool(4) as pool:
        for name, g in pool.imap_unordered(one, [(n, s) for n in CASES for s in range(4)]):
            rows.setdefault(name, []).append(g)
    print("| What if | dishes served | bad dishes served | thrown away, cooked again | toppings added by hand | lane stops | spills or crashes | wait, 9 in 10 under |\n|" + "---|" * 8)
    for name in CASES:
        r = rows[name]
        t = lambda k: sum(x[k] for x in r)
        print(f"| {name} | {t('ready')} of {t('orders')} | {t('overcooked') + t('undercooked') + t('scorched')} | {t('thrown_away')} | {t('by_hand')} | "
              f"{sum(len(x['lane_faults']) for x in r)} | {sum(len(x['crashes_spills']) for x in r)} | {max(x['wait_p90_min'] for x in r)} min |")
