"""Test A: tipping a cup into the drum (rigid pieces, MuJoCo).

    python3 a_tip.py                  one trial per food at the position in config/machine.yaml
    python3 a_campaign.py             the random-trial campaign (what results.json is made from)

A trial passes only if >= 98 % of the mass is in the drum, nothing is outside it, no piece touched the side arms or
the nozzle posts, and <= 8 g stay in the cup after the allowed shakes.
"""
from __future__ import annotations
import json, os, sys, time
from dataclasses import replace
import numpy as np
import mujoco
import granular as g
from geom import Drum, KIT, FINISH, Path, machine, wilson, HERE, NOZZLES, WASH, INFRARED, WASH_C, INFRARED_C

M = machine()
# with the wash nozzle where the spec has it the cup cannot get in at all (a0_clearance.py), so "spec" already has it 40 mm further forward
POSTS = dict(spec=[NOZZLES, replace(WASH, y=0.130), INFRARED], proposed=[replace(NOZZLES, x=0.102, y=0.193), replace(WASH, y=0.120), INFRARED],
             revc=[WASH_C, INFRARED_C])
REV_A = dict(rev="A", dirn=1, y=0.090, z=1.400, tilt=140, load_deg=45, ribs=0)


def default_params():
    p, d, ax = M["pour"], M["drum"], M["axes"]
    return dict(
        rev="B", load="penne", cup="kit", seed=0, dirn=-1,
        y=p["y"] / 1000, z=p["z"] / 1000, tilt=p["tilt_deg"], shake=p["shake_deg"], shakes=p["shakes"], retries=0,
        vt=ax["tilt"]["v"], at=ax["tilt"]["a"],
        dx=0.0, dy=0.0, dz=0.0, dtilt=0.0,          # position errors
        load_deg=d["load_deg"], rpm=8.0, ribs=3,
        mu_ff=0.45, a_ff=0.010, mu_cup=0.35, a_cup=0.010, mu_drum=0.25, a_drum=0.010,
        damp=0.8, dt=0.002, solref=0.005, condim=4,
        hold=0.3, settle=0.7,
        vib_g=0.0, vib_hz=50.0, vib_t=0.0,          # vibration motor on the tool while tipped (peak acceleration in g)
        knock=0.0, knocks=0,                        # tilt speed (deg/s) at which the paddles run into a hard stop
        posts="spec",                               # nozzle positions: "spec" or "proposed" (from a0_clearance.py)
        clump=0, clump_frac=1.0, clump_pull=0.0,    # rigid clumps; share of the pieces that is clumped; wall pull-off force (N)
        bond_mm=1.0,                                # a set lump that has moved this far has torn off; after that it only sticks like loose pasta
    )


# ------------------------------------------------------------------ building
def clump_groups(q, n, frac, rng):
    """split the settled pieces in n lumps by position; the outer (1 - frac) of each lump stays loose"""
    c = q[:, :3]
    N = len(c)
    if n <= 0:
        return [[i] for i in range(N)]
    seeds = c[rng.choice(N, n, replace=False)]
    for _ in range(8):
        lab = np.argmin(((c[:, None] - seeds[None]) ** 2).sum(-1), 1)
        seeds = np.array([c[lab == k].mean(0) if np.any(lab == k) else seeds[k] for k in range(n)])
    lab = np.argmin(((c[:, None] - seeds[None]) ** 2).sum(-1), 1)
    dist = np.sqrt(((c - seeds[lab]) ** 2).sum(-1))
    keep = np.zeros(N, bool)
    for k in range(n):
        idx = np.where(lab == k)[0]
        keep[idx[np.argsort(dist[idx])[:int(round(frac * len(idx)))]]] = True
    groups = [list(np.where((lab == k) & keep)[0]) for k in range(n)]
    return [gr for gr in groups if gr] + [[i] for i in np.where(~keep)[0]]


def food_bodies(kinds, q, groups):
    """q: world poses.  Each group becomes one rigid free body."""
    s = ""
    for b, gr in enumerate(groups):
        if len(gr) == 1:
            i = gr[0]
            s += f'<body name="f{b}" pos="{g.f(q[i,:3])}" quat="{g.f(q[i,3:])}"><freejoint/>{g.geom_xml(kinds[i], g.FOOD_ATTR)}</body>\n'
        else:
            c = q[gr, :3].mean(0)
            s += f'<body name="f{b}" pos="{g.f(c)}"><freejoint/>'
            for i in gr:
                gs, mass, rgba = g.piece(kinds[i])
                for (t, size, _, _) in gs:
                    s += (f'<geom type="{t}" size="{g.f(size)}" mass="{mass/len(gs):.6g}" rgba="0.80 0.62 0.35 1" class="food" '
                          f'pos="{g.f(q[i,:3]-c)}" quat="{g.f(q[i,3:])}"/>')
            s += "</body>\n"
    return s


def the_cup(P):
    cup = KIT if P["cup"] == "kit" else FINISH
    return replace(cup, axis_above_rim=0.060) if P["rev"] == "A" else cup


def build(P):
    cup, drum = the_cup(P), Drum()
    kinds, q = g.fill_cup(P["load"], P["seed"], cup)
    chains = None
    if "chain" in kinds:                            # jointed strands: keep the joint angles, move only the first link
        chains = q.reshape(len(kinds), -1).copy()
        chains[:, :3] += np.array([P["dx"], P["y"] + P["dy"], P["z"] + P["dz"]])
        q = q.reshape(len(kinds), -1)[:, :7]
    q = q.reshape(-1, 7)
    rng = np.random.default_rng(P["seed"] + 77)
    qw = g.to_world(q, 0.0, (P["dx"], P["y"] + P["dy"], P["z"] + P["dz"]))
    groups = clump_groups(q, P["clump"], P["clump_frac"], rng)
    masses = np.array([sum(g.CHAIN["mass"] if kinds[i] == "chain" else g.piece(kinds[i])[1] for i in gr) for gr in groups])
    revb = P["rev"] == "B"
    xml = (g.header(P["dt"], P["solref"], P["damp"], P["condim"]) + '<worldbody><light pos="0.8 -1.2 2.6" dir="-.45 .6 -.7"/>'
           + '<geom name="floor" type="plane" size="3 3 0.1" pos="0 0 0.855" rgba="0.93 0.93 0.92 1" class="wall" friction="1 0.01 0.01"/>'
           + g.cup_body(cup, tool=revb) + g.drum_body(drum, ribs=P["ribs"], casing=revb)
           + (g.post_geoms(POSTS[P["posts"]]) if revb else "")
           + (food_bodies(kinds, qw, groups) if chains is None else g.food_xml(kinds, qw[:, :3], qw[:, 3:], g.FOOD_ATTR)) + "</worldbody></mujoco>")
    m = mujoco.MjModel.from_xml_string(xml)
    g.set_surfaces(m, P["mu_ff"], P["a_ff"],
                   {"cup": (P["mu_cup"], P["a_cup"]), "paddle": (P["mu_cup"], P["a_cup"]), "arm": (P["mu_cup"], P["a_cup"]),
                    "drum": (P["mu_drum"], P["a_drum"]), "rib": (P["mu_drum"], P["a_drum"]), "casing": (0.4, P["a_cup"]),
                    "post": (0.4, P["a_cup"]), "floor": (1.0, 0.2)})
    return m, cup, drum, kinds, groups, masses, chains


# ------------------------------------------------------------------ one trial
def plan(P):
    tt = Path(0.0)
    tt.t = 0.15
    tilt = P["tilt"] + P["dtilt"]
    tt.move(tilt, P["vt"], P["at"])
    tt.wait(P["hold"])
    marks = [("tipped", tt.t)]
    for r in range(1 + P["retries"]):
        for _ in range(P["shakes"]):
            tt.move(tilt - P["shake"], P["vt"], P["at"])
            tt.move(tilt, P["vt"], P["at"])
        tt.wait(0.25 if r < P["retries"] else P["settle"])
        marks.append((f"round{r}", tt.t))
    return tt, tt.t, marks


def knock_profile(P, t, t_start):
    """turn back a little, run forward into a hard stop at `knock` deg/s and stop within one or two time steps"""
    v = P["knock"]
    back = min(30.0, v * v / (2 * P["at"]) + 2.0)
    t_back = 2 * np.sqrt(back / P["at"])
    a = v * v / (2 * back)
    t_fwd = v / a
    T = t_back + t_fwd + 0.25
    k = int((t - t_start) // T)
    if t < t_start or k >= P["knocks"]:
        return 0.0, 0.0
    u = (t - t_start) - k * T
    if u < t_back:
        h = t_back / 2
        if u < h:
            return -0.5 * P["at"] * u * u, -P["at"] * u
        r = t_back - u
        return -(back - 0.5 * P["at"] * r * r), -P["at"] * r
    u -= t_back
    if u < t_fwd:
        return -back + 0.5 * a * u * u, a * u
    return 0.0, 0.0


def locate(m, d, drum, cup, P, xb):
    """0 = in cup, 1 = in drum, 2 = elsewhere (lost); xb = food body ids"""
    x = d.xipos[xb]
    s, r = drum.local(x, P["load_deg"])
    in_drum = (s > -0.005) & (s < drum.length) & (r < drum.r + 0.002)
    cb = m.body("cup").id
    loc = (x - d.xpos[cb]) @ d.xmat[cb].reshape(3, 3)
    in_cup = ((np.abs(loc[:, 0]) < cup.ix + 0.012) & (np.abs(loc[:, 1]) < cup.iy + 0.012)
              & (loc[:, 2] < -cup.axis_above_rim + 0.010) & (loc[:, 2] > -cup.axis_above_rim - cup.depth - 0.01))
    w = np.full(len(xb), 2)
    w[in_drum] = 1
    w[in_cup & ~in_drum] = 0
    return w


def run_tip(over=None, keep=None, hook=None):
    P = default_params()
    if (over or {}).get("rev") == "A":
        P.update(REV_A)
    P.update(over or {})
    t_wall = time.time()
    m, cup, drum, kinds, groups, masses, chains = build(P)
    d = mujoco.MjData(m)
    if chains is not None:
        d.qpos[-chains.size:] = chains.ravel()
    nb = len(groups)
    xb = np.array([m.body(f"f{i}").id for i in range(nb)])
    names = ("cup_x", "cup_y", "cup_z", "cup_t", "drum_t", "drum_s")
    qa = [m.jnt_qposadr[m.joint(k).id] for k in names]
    va = [m.jnt_dofadr[m.joint(k).id] for k in names]
    tt, T, marks = plan(P)
    t_extra = marks[-1][1] - P["settle"] + 0.10
    if P["knocks"]:
        T = t_extra + P["knocks"] * 0.9 + P["settle"]
    if P["vib_t"]:
        T = max(T, t_extra + P["vib_t"] + P["settle"])
    phi = np.radians(90.0 - P["load_deg"])
    om = P["rpm"] * 2 * np.pi / 60
    dt = P["dt"]
    n = int(T / dt)
    gname = [m.geom(i).name for i in range(m.ngeom)]
    wall_geoms = np.array([i for i in range(m.ngeom) if gname[i].startswith("cup")])
    bad_geoms = np.array([gname[i].startswith(("arm", "post")) for i in range(m.ngeom)])
    is_food = m.geom_contype == 1
    geom2food = np.full(m.nbody, -1)
    geom2food[xb] = np.arange(nb)
    hit = np.zeros(nb, bool)
    clump_on = P["clump"] and P["clump_pull"] > 0
    broke, rel0 = None, None
    hist = []
    stats = dict(max_pen=0.0, tunnel=0)
    was_in = np.zeros(nb, bool)
    wv = 2 * np.pi * P["vib_hz"]
    A = P["vib_g"] * 9.81 / wv ** 2
    for i in range(n):
        t = i * dt
        qt, vt = tt.at(t)
        if P["knocks"]:
            a, b = knock_profile(P, t, t_extra)
            qt += a
            vt += b
        z, zv = P["z"] + P["dz"], 0.0
        if P["vib_t"] and t_extra <= t < t_extra + P["vib_t"]:
            z += A * np.sin(wv * (t - t_extra))
            zv = A * wv * np.cos(wv * (t - t_extra))
        qv = (P["dx"], P["y"] + P["dy"], z, P["dirn"] * np.radians(qt), phi, om * t)
        vv = (0.0, 0.0, zv, P["dirn"] * np.radians(vt), 0.0, om)
        for k in range(6):
            d.qpos[qa[k]] = qv[k]
            d.qvel[va[k]] = vv[k]
        mujoco.mj_step(m, d)
        if d.ncon:
            cg = d.contact.geom
            bad = bad_geoms[cg[:, 0]] | bad_geoms[cg[:, 1]]
            if bad.any():
                for a, b in cg[bad]:
                    fb = m.body_rootid[m.geom_bodyid[a if is_food[a] else b]]
                    if geom2food[fb] >= 0:
                        hit[geom2food[fb]] = True
        if clump_on and i == int(0.10 / dt):
            # share the wall pull-off force over the contacts the clumps really have with the pan
            cg = d.contact.geom
            nc = int((np.isin(cg[:, 0], wall_geoms) ^ np.isin(cg[:, 1], wall_geoms)).sum())
            stats["clump_contacts"] = nc
            m.geom_adhesion[wall_geoms] = P["clump_pull"] / max(1, nc)
        if clump_on and broke is None and t > 0.12 and i % 2 == 0:
            cb = m.body("cup").id
            loc = (d.xpos[xb] - d.xpos[cb]) @ d.xmat[cb].reshape(3, 3)
            if rel0 is None:
                rel0 = loc.copy()
            if np.linalg.norm(loc - rel0, axis=1)[:P["clump"]].max() > P["bond_mm"] / 1000:
                broke = t
                m.geom_adhesion[wall_geoms] = P["a_cup"]
        if i % 5 == 0:
            w = locate(m, d, drum, cup, P, xb)
            s, r = drum.local(d.xipos[xb], P["load_deg"])
            stats["tunnel"] += int((was_in & (s < drum.length - 0.03) & (r > drum.r + 0.008)).sum())
            was_in = (s > 0) & (s < drum.length - 0.03) & (r < drum.r - 0.004)
            if d.ncon:
                stats["max_pen"] = max(stats["max_pen"], -float(min(0, d.contact.dist.min())))
            hist.append((t, float(masses[w == 1].sum()), float(masses[w == 0].sum()), float(masses[w == 2].sum())))
        if hook:
            hook(m, d, t, i)
    if g.unstable(d):
        raise RuntimeError("run blew up")
    w = locate(m, d, drum, cup, P, xb)
    tot = masses.sum()
    lost = w == 2
    x = d.xipos[xb]
    mouth = drum.mouth(P["load_deg"])
    H = np.array(hist)
    after = {nm: round(float(H[np.searchsorted(H[:, 0], tm) - 1, 2]) * 1000, 1) for nm, tm in marks}
    res = dict(in_drum=float(masses[w == 1].sum() / tot), cup_g=float(masses[w == 0].sum() * 1000),
               lost_g=float(masses[lost].sum() * 1000), lost_front_g=float(masses[lost & (x[:, 1] < mouth[0])].sum() * 1000),
               hit_g=float(masses[hit].sum() * 1000), total_g=float(tot * 1000), cup_after=after, broke=broke,
               wall_s=round(time.time() - t_wall, 1), t_end=float(T), **stats)
    res["ok"] = bool(res["in_drum"] >= 0.98 and res["lost_g"] < 0.05 and res["hit_g"] < 0.05 and res["cup_g"] <= 8.0)
    if keep is not None:
        keep.update(m=m, d=d, hist=H, w=w, masses=masses, P=P)
    return res


# ------------------------------------------------------------------ random trials
STICKY = {"normal": (0.001, 0.030), "sticky": (0.030, 0.150)}      # stick force per touching point, N (a penne weighs 0.037 N)


SMALL = {"cheese30": 0.45, "cheese50": 0.45}                      # shreds and crumbs: adhesion goes with the radius of the piece


def sample(seed, sticky="normal"):
    """What differs from tip to tip in a real kitchen.  'normal' = rinsed or lightly oiled, 'sticky' = no oil"""
    r = np.random.default_rng(50_000 + seed)
    lo, hi = STICKY[sticky]
    lu = lambda a, b: float(np.exp(r.uniform(np.log(a), np.log(b))))
    return dict(seed=int(seed % 40), mu_ff=float(r.uniform(0.3, 0.7)), mu_cup=float(r.uniform(0.15, 0.7)),
                mu_drum=float(r.uniform(0.1, 0.4)), a_ff=lu(lo, hi), a_cup=lu(lo, hi), a_drum=lu(lo, hi),
                dx=float(r.uniform(-.01, .01)), dy=float(r.uniform(-.01, .01)), dz=float(r.uniform(-.01, .01)),
                dtilt=float(r.uniform(-2, 2)), rpm=float(r.uniform(4, 12)), damp=float(r.uniform(0.5, 1.0)))


def _job(a):
    tag, over = a
    try:
        r = run_tip(over)
    except Exception as e:                          # a crashed run counts as a failure, never as a pass
        r = dict(ok=False, error=repr(e), in_drum=0.0, cup_g=np.nan, lost_g=np.nan, hit_g=np.nan, total_g=np.nan, cup_after={})
    return tag, over, r


def summarise(rs):
    ok = sum(r["ok"] for _, r in rs)
    p, lo, hi = wilson(ok, len(rs))
    v = lambda k: np.array([r[k] for _, r in rs], float)
    ind, cg, lg, hg = v("in_drum"), v("cup_g"), v("lost_g"), v("hit_g")
    return dict(trials=len(rs), passed=ok, pass_rate=round(p, 3), ci95=[round(lo, 3), round(hi, 3)],
                in_drum_mean=round(float(np.nanmean(ind)), 4), in_drum_p5=round(float(np.nanpercentile(ind, 5)), 4),
                spilled_trials=int((lg > 0.05).sum()), lost_g_mean=round(float(np.nanmean(lg)), 2), lost_g_max=round(float(np.nanmax(lg)), 1),
                hit_arm_trials=int((hg > 0.05).sum()), cup_g_mean=round(float(np.nanmean(cg)), 2),
                cup_g_p95=round(float(np.nanpercentile(cg, 95)), 1), cup_over_8g=int((cg > 8).sum()),
                tunnel=int(sum(r.get("tunnel", 0) for _, r in rs)), errors=sum("error" in r for _, r in rs))


def campaign(cases, n, sticky="normal", procs=4, first=0, quiet=False):
    """cases: {name: overrides}.  Same random draws for every case.  Returns {name: summary}, raw"""
    from multiprocessing import Pool
    jobs = []
    for name, over in cases.items():
        for s in range(first, first + n):
            p = sample(s, over.get("_sticky", sticky))
            for k in over.get("_exact", ()):        # switch off a random error
                p.pop(k, None)
            p.update({k: v for k, v in over.items() if not k.startswith("_")})
            f = SMALL.get(p.get("load"), 1.0)
            for k in ("a_ff", "a_cup", "a_drum"):
                p[k] = p[k] * f
            jobs.append((name, p))
    out = {k: [] for k in cases}
    with Pool(procs) as pool:
        for tag, over, r in pool.imap_unordered(_job, jobs, chunksize=1):
            out[tag].append((over, r))
            if len(out[tag]) == n and not quiet:
                print(f"{tag:40s} {json.dumps(summarise(out[tag]))}", flush=True)
    return {k: summarise(rs) for k, rs in out.items()}, out


if __name__ == "__main__":
    for load, cup in (("penne", "kit"), ("ravioli", "kit"), ("gnocchi", "kit"), ("ragu", "kit"), ("cheese30", "finish")):
        r = run_tip(dict(load=load, cup=cup))
        print(load, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}, flush=True)
