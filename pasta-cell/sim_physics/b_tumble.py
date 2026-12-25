"""Test B: tumbling in the drum at the cooking angle.  Does it mix, does it slide as one lump, does anything fall out,
how hard are the pieces hit?

    python3 b_tumble.py           a small sample
    python3 b_campaign.py         the sweep over angle, speed, blades

Mixing index: every piece looks at its 6 nearest neighbours.  0 = the two halves are still apart, 1 = as mixed as shuffled cards.
Two starts are scored: front/back half (along the drum) and top/bottom half.
"""
from __future__ import annotations
import json, os, time
import numpy as np
import mujoco
from scipy.spatial import cKDTree
import granular as g
import c_pour as c
from geom import Drum, HERE

D = Drum()


def neighbours(x, lab, k=6):
    """share of unlike neighbours, scaled so that a random mix gives 1"""
    _, idx = cKDTree(x).query(x, k=k + 1)
    unlike = (lab[idx[:, 1:]] != lab[:, None]).mean(1)
    p = lab.mean()
    n = len(lab)
    exp = np.where(lab, (1 - p) * n / (n - 1), p * n / (n - 1))
    return float((unlike / exp).mean())


def run_tumble(over=None, hook=None, keep=None):
    P = dict(load="d_penne", seed=0, deg=25.0, rpm=18.0, ribs=3, rib_h=0.025, turns=4.0, tmin=6.0, tmax=20.0, mu_ff=0.35, a_ff=0.010, mu_drum=0.20, a_drum=0.010, damp=0.8, dt=0.002)
    P.update(over or {})
    t0 = time.time()
    kinds, q, spin = c.fill_drum(P["load"], P["seed"], P["deg"], P["ribs"])
    pos, quat = [[0, 0, 0]] * len(kinds), [[1, 0, 0, 0]] * len(kinds)
    xml = (g.header(P["dt"], 0.005, P["damp"]) + '<worldbody><light pos="0.8 -1.2 2.6" dir="-.45 .6 -.7"/>'
           + '<geom name="floor" type="plane" size="3 3 0.1" pos="0 0 0.7" class="wall" rgba="0.93 0.93 0.92 1"/>'
           + g.drum_body(D, ribs=P["ribs"], rib_h=P["rib_h"], casing=True) + g.food_xml(kinds, pos, quat, g.FOOD_ATTR) + "</worldbody></mujoco>")
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    g.set_surfaces(m, P["mu_ff"], P["a_ff"], {"drum": (P["mu_drum"], P["a_drum"]), "rib": (P["mu_drum"], P["a_drum"]), "casing": (0.3, 0.01), "floor": (1, 0.2)})
    d.qpos[2:] = q
    n = len(kinds)
    kn = np.array(kinds)
    solid = kn != "ragu"
    masses = np.array([g.piece(k)[1] for k in kinds])
    xb = np.array([m.body(f"f{i}").id for i in range(n)])
    b2f = np.full(m.nbody, -1)
    b2f[xb] = np.arange(n)
    q1, q2 = 0, 1
    phi = np.radians(90 - P["deg"])
    om = P["rpm"] * 2 * np.pi / 60
    T = float(np.clip(P["turns"] * 60 / P["rpm"], P["tmin"], P["tmax"]))
    mujoco.mj_forward(m, d)
    s, r = D.local(d.xipos[xb], P["deg"])
    s0, q0, _ = D.frame(d.xipos[xb], P["deg"])
    labA = s0 > np.median(s0)                       # front / back
    labB = q0 > np.median(q0)                       # top / bottom
    hist, force, top = [], [], []
    main = solid & np.isin(kn, ("penne", "ravioli", "gnocchi"))
    f6 = np.zeros(6)
    dt = P["dt"]
    out = np.zeros(n, bool)
    lift = []
    for i in range(int(T / dt)):
        t = i * dt
        w = om * min(1.0, t / 0.4)
        d.qpos[q1], d.qvel[q1] = phi, 0.0
        d.qpos[q2] = spin
        d.qvel[q2] = w
        spin += w * dt
        mujoco.mj_step(m, d)
        if i % 10 == 0 and t > 0.6:
            # total push on each piece (sum of contact forces), N
            F = np.zeros(n)
            for ci in range(d.ncon):
                con = d.contact[ci]
                mujoco.mj_contactForce(m, d, ci, f6)
                a, b = b2f[m.geom_bodyid[con.geom1]], b2f[m.geom_bodyid[con.geom2]]
                fn = np.hypot(np.hypot(f6[0], f6[1]), f6[2])
                if a >= 0:
                    F[a] = max(F[a], fn)
                if b >= 0:
                    F[b] = max(F[b], fn)
            force.append(F[main])
        if i % 50 == 0:
            x = d.xipos[xb]
            s, qq, xx = D.frame(x, P["deg"])
            r = np.hypot(qq, xx)
            out |= (s > D.length + 0.01) | (r > D.r + 0.02)
            hist.append((t, neighbours(x, labA), neighbours(x, labB), float(s[~out].max())))
            lift.append(np.degrees(np.arctan2(np.average(xx[~out], weights=masses[~out]), np.average(qq[~out], weights=masses[~out]))))
        if hook:
            hook(m, d, t, i)
    if g.unstable(d):
        raise RuntimeError("run blew up")
    H = np.array(hist)
    F = np.concatenate(force)
    turns = H[:, 0] * P["rpm"] / 60

    def t_to(col, lim=0.9):
        k2 = np.where(H[:, col] >= lim)[0]
        return float(H[k2[0], 0]) if len(k2) else np.nan
    tA, tB = t_to(1), t_to(2)
    res = dict(out_g=float(masses[out].sum() * 1000), mix_front_back=round(float(H[-10:, 1].mean()), 3), mix_top_bottom=round(float(H[-10:, 2].mean()), 3),
               t90_front_back=tA, t90_top_bottom=tB, T=T, turns=round(float(turns[-1]), 2), front_reach_mm=round(float(H[:, 3].max() * 1000)),
               lift_deg=round(float(np.mean(lift[len(lift) // 3:])), 1), force_median=round(float(np.median(F)), 3), force_p99=round(float(np.percentile(F, 99)), 2),
               force_p999=round(float(np.percentile(F, 99.9)), 2), hits_over_1N_per_piece_min=round(float((F > 1.0).sum() / main.sum() / (T - 0.6) * 60 * 1.0 / 1.0 * (10 * dt) / 0.02), 1),
               wall_s=round(time.time() - t0, 1))
    if keep is not None:
        keep.update(H=H, m=m, d=d)
    return res


def sample(seed):
    r = np.random.default_rng(90_000 + seed)
    lu = lambda a, b: float(np.exp(r.uniform(np.log(a), np.log(b))))
    return dict(seed=int(seed % 12), mu_ff=float(r.uniform(0.2, 0.5)), mu_drum=float(r.uniform(0.08, 0.35)), a_ff=lu(0.002, 0.040), a_drum=lu(0.002, 0.030), damp=float(r.uniform(0.5, 1.0)))


def _job(a):
    tag, p = a
    try:
        return tag, p, run_tumble(p)
    except Exception as e:
        return tag, p, dict(error=repr(e))


def campaign(cases, n, procs=4):
    from multiprocessing import Pool
    jobs = [(k, {**sample(s), **v}) for k, v in cases.items() for s in range(n)]
    out = {k: [] for k in cases}
    with Pool(procs) as pool:
        for tag, p, r in pool.imap_unordered(_job, jobs, chunksize=1):
            out[tag].append((p, r))
            if len(out[tag]) == n:
                print(f"{tag:40s} {json.dumps(summarise(out[tag]))}", flush=True)
    return out


def summarise(rs):
    ok = [r for _, r in rs if "error" not in r]
    v = lambda k: np.array([r[k] for r in ok], float)
    med = lambda k: round(float(np.median(v(k))), 2)

    def t90(k):                                     # a run that never got to 90 % counts as "longer than the run", not as missing
        x = float(np.median(np.where(np.isnan(v(k)), np.inf, v(k))))
        return None if np.isinf(x) else round(x, 1)
    return dict(trials=len(rs), spilled=int((v("out_g") > 0.05).sum()), out_g_max=round(float(v("out_g").max()), 1), mix_front_back=med("mix_front_back"), mix_top_bottom=med("mix_top_bottom"),
                mix_worst=round(float(np.minimum(v("mix_front_back"), v("mix_top_bottom")).min()), 2), t90_front_back_s=t90("t90_front_back"), t90_top_bottom_s=t90("t90_top_bottom"),
                never90=int((np.isnan(v("t90_front_back")) | np.isnan(v("t90_top_bottom"))).sum()), front_reach_mm=round(float(v("front_reach_mm").max())), lift_deg=med("lift_deg"), force_median=med("force_median"), force_p99=med("force_p99"),
                force_p999=med("force_p999"), hits=med("hits_over_1N_per_piece_min"), T=med("T"), errors=len(rs) - len(ok))


if __name__ == "__main__":
    for load in ("d_penne", "d_ravioli"):
        for rpm in (8, 18):
            print(load, rpm, run_tumble(dict(load=load, rpm=rpm)), flush=True)
