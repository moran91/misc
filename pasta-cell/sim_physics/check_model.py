"""Is the simulation itself right?  Small tests with a known answer, plus time-step and solver checks.
    python3 check_model.py quick      only the small tests (1 min)
    python3 check_model.py            also the time step, solver and contact variants on whole trials
"""
import json, os, sys
import numpy as np
import mujoco
import granular as g
import a_tip
from geom import KIT, HERE

G = 9.81
out = {}


def world(body, wall_attr="", dt=0.002, extra=""):
    return mujoco.MjModel.from_xml_string(g.header(dt) + "<worldbody>" + extra + body + "</worldbody></mujoco>")


def friction_angle():
    """a flat ravioli on a plate: at which slope does it start to slide?  Should be atan(mu)."""
    rows = []
    for mu in (0.15, 0.3, 0.5, 0.7):
        lo, hi = 0.0, 60.0
        for _ in range(12):
            a = (lo + hi) / 2
            r = np.radians(a)
            m = world(f'<geom name="plate" class="wall" type="box" size="0.6 0.6 0.01" pos="0 0 -0.01"/>'
                      f'<body name="f0" pos="0 0 0.0061"><freejoint/>{g.geom_xml("ravioli", g.FOOD_ATTR)}</body>')
            g.set_surfaces(m, 0.5, 0.0, {"plate": (mu, 0.0)})
            m.opt.gravity[:] = (0, -G * np.sin(r), -G * np.cos(r))
            d = mujoco.MjData(m)
            for i in range(600):
                mujoco.mj_step(m, d)
            slid = abs(d.qvel[1]) > 0.02
            lo, hi = (lo, a) if slid else (a, hi)
        rows.append(dict(mu=mu, slide_deg=round((lo + hi) / 2, 2), atan_mu_deg=round(np.degrees(np.arctan(mu)), 2)))
    return rows


def hang():
    """a penne under a ceiling: pull-off force needed to hold it, in units of its weight (should be 1.0)"""
    rows = []
    W = 0.280 / 75 * G
    for gap in (0.0, g.GAP):
        lo, hi = 0.0, 5.0
        for _ in range(12):
            k = (lo + hi) / 2
            m = world('<geom name="ceil" class="wall" type="box" size="0.1 0.1 0.01" pos="0 0 0.01"/>'
                      f'<body name="f0" pos="0 0 -0.00598" euler="0 90 0"><freejoint/>{g.geom_xml("penne", g.FOOD_ATTR)}</body>')
            m.geom_gap[:] = gap / 2
            g.set_surfaces(m, 0.5, 0.0, {"ceil": (0.4, k * W / 2)})       # two contact points
            d = mujoco.MjData(m)
            for i in range(400):
                mujoco.mj_step(m, d)
            fell = d.qpos[2] < -0.02
            lo, hi = (k, hi) if fell else (lo, k)
        rows.append(dict(reach_mm=gap * 1000, holds_at_x_weight=round((lo + hi) / 2, 2)))
    return rows


def energy():
    """drop the pasta in the cup: total energy may only go down"""
    kinds, q = g.fill_cup("penne", 3)
    q = q.reshape(-1, 7).copy()
    q[:, 2] = -0.095 + (q[:, 2] + 0.135) * 1.6 + 0.03          # stretch the pile so everything falls again
    m = world("".join([g.cup_body(KIT, collar=0.4, fixed=True), g.food_xml(kinds, q[:, :3], q[:, 3:], g.FOOD_ATTR)]))
    m.opt.enableflags |= mujoco.mjtEnableBit.mjENBL_ENERGY
    d = mujoco.MjData(m)
    E = []
    for i in range(800):
        mujoco.mj_step(m, d)
        E.append(d.energy.sum())
    E = np.array(E)
    up = np.maximum(np.diff(E), 0)
    return dict(start_mJ=round(E[0] * 1e3, 2), end_mJ=round(E[-1] * 1e3, 2), biggest_step_up_mJ=round(up.max() * 1e3, 4),
                sum_of_steps_up_pct_of_loss=round(100 * up.sum() / (E[0] - E[-1]), 3))


def free_fall():
    m = world('<body name="f0" pos="0 0 1"><freejoint/><geom class="food" type="sphere" size="0.006" mass="0.004"/></body>')
    d = mujoco.MjData(m)
    n = 0
    while d.qpos[2] > 0.5:
        mujoco.mj_step(m, d)
        n += 1
    return dict(speed_m_s=round(-d.qvel[2], 3), theory=round(np.sqrt(2 * G * 0.5), 3))


def tunnelling():
    """shoot pieces at a wall much faster than they ever go in the machine (they fall at 1.2-2.9 m/s).  Drum walls are 20 mm in the model.
    The plate must be big: on the first, 0.4 m wide plate some pieces slid off the edge and were miscounted as gone through."""
    rows = []
    for t in (10, 20):
        for v in (2.5, 4.0, 6.0, 9.0):
            rng = np.random.default_rng(1)
            thru = 0
            for k in range(20):
                qd = rng.normal(size=4)
                qd /= np.linalg.norm(qd)
                m = world(f'<geom name="wall" class="wall" type="box" size="2 2 {t/2000}" pos="0 0 {-t/2000}"/>'
                          f'<body name="f0" pos="0 0 0.08" quat="{g.f(qd)}"><freejoint/>{g.geom_xml("penne", g.FOOD_ATTR)}</body>')
                d = mujoco.MjData(m)
                d.qvel[2] = -v
                for i in range(200):
                    mujoco.mj_step(m, d)
                thru += d.qpos[2] < -t / 2000
            rows.append(dict(speed_m_s=v, wall_mm=t, through=int(thru), of=20))
    return rows


def packing():
    """level in the cup against the known bulk density of cooked penne (about 0.45-0.55 kg/l)"""
    r = []
    for s in range(6):
        kinds, q = g.fill_cup("penne", s)
        z = q.reshape(-1, 7)[:, 2] + KIT.axis_above_rim + KIT.depth
        lvl = 2 * np.average(z, weights=[g.piece(k)[1] for k in kinds])           # uniform bed: level = 2 x centre height
        d = np.linspace(KIT.depth - lvl, KIT.depth, 100)
        hx, hy = KIT.half(d)
        vol = np.trapezoid(4 * hx * hy - (4 - np.pi) * KIT.corner_r ** 2, d)
        r.append(0.300 / (vol * 1000))
    return dict(bulk_density_kg_per_l=[round(x, 3) for x in r], expected="0.45-0.55")


def paired(raw, base, key):
    order = lambda rs: [r for _, r in sorted(rs, key=lambda t: (t[0]["mu_ff"], t[0]["dx"]))]
    b = np.array([r[key] for r in order(raw[base])], float)
    res = {}
    for k, rs in raw.items():
        v = np.array([r[key] for r in order(rs)], float)
        dv = v - b
        res[k] = dict(trials=len(v), passed=int(sum(r["ok"] for _, r in rs)), mean=round(float(np.nanmean(v)), 4), difference=round(float(np.nanmean(dv)), 4), difference_se=round(float(np.nanstd(dv, ddof=1) / np.sqrt(len(v))), 4))
    return res


def tip_variants(n):
    """same random draws, sticky pasta (where the result is neither 0 nor 100 %): share of the food that reaches the drum"""
    A = dict(load="penne_tomato", _sticky="sticky")
    cases = {"used: step 2 ms, contact 5 ms": dict(A), "step 1 ms": dict(A, dt=0.001), "step 1 ms, contact 2.5 ms (stiffer food)": dict(A, dt=0.001, solref=0.0025),
             "contact 10 ms (softer food)": dict(A, solref=0.010), "no spinning friction (condim 3)": dict(A, condim=3)}
    _, raw = a_tip.campaign(cases, n)
    return paired(raw, "used: step 2 ms, contact 5 ms", "in_drum")


def pour_variants(n):
    """pour of the dry dish through the proposed funnel"""
    import c_pour, c_campaign
    A = dict(load="d_dry", **c_campaign.FINAL)
    cases = {"used: step 2 ms, contact 5 ms": dict(A), "step 1 ms": dict(A, dt=0.001), "no spinning friction (condim 3)": dict(A, condim=3)}
    _, raw = c_pour.campaign(cases, n)
    return paired(raw, "used: step 2 ms, contact 5 ms", "solid_in_bowl")


if __name__ == "__main__":
    quick = "quick" in sys.argv
    for name, fn in (("friction_angle", friction_angle), ("sticking", hang), ("free_fall", free_fall), ("energy", energy),
                     ("tunnelling", tunnelling), ("packing", packing)):
        out[name] = fn()
        print(name, json.dumps(out[name]), flush=True)
    fn = os.path.join(HERE, "results", "check_model.json")
    old = json.load(open(fn)) if os.path.exists(fn) else {}
    old.pop("time_step_and_solver", None)
    json.dump({**old, **out}, open(fn, "w"), indent=1)
    if not quick:
        out["tipping_variants"] = tip_variants(24)
        json.dump({**old, **out}, open(fn, "w"), indent=1)
        out["pour_variants"] = pour_variants(8)
        print(json.dumps({k: out[k] for k in ("tipping_variants", "pour_variants")}, indent=1))
        json.dump({**old, **out}, open(fn, "w"), indent=1)
