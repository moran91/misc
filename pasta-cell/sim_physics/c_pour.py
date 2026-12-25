"""Test C: drum -> funnel -> bowl.

    python3 c_pour.py             clearance of the swinging drum to the funnel, then one trial per dish
    python3 c_campaign.py         the random-trial campaign

Rigid pieces for the pasta; the thick part of the sauce is carried by 2 g balls (they show where lumps go, they are not a
liquid).  Thin running sauce, the film that stays in the drum, and splashing are separate estimates in c_sauce.py.
A trial passes if >= 98 % of the solid pieces are in the bowl, nothing at all is outside, and no piece hangs in the funnel.
Sauce balls that stay in the drum or on the funnel are listed but do not fail a trial (a real film stays there anyway).
"""
from __future__ import annotations
import hashlib, json, os, time
from dataclasses import replace, asdict
import numpy as np
import mujoco
import granular as g
from geom import Drum, Funnel, Bowl, Path, machine, wilson, HERE

M = machine()
g.LOADS.update({
    "d_penne": [("penne", 75), ("mushroom", 8), ("ragu", 140)],       # 580 g
    "d_ravioli": [("ravioli", 13), ("mushroom", 8), ("ragu", 120)],   # 477 g
    "d_gnocchi": [("gnocchi", 42), ("ragu", 130)],                    # 512 g
    "d_big": [("penne", 100), ("mushroom", 8), ("ragu", 180)],        # 753 g
    "d_dry": [("penne", 75), ("mushroom", 8), ("ragu", 20)],          # pasta that soaked up its sauce
    "d_long": [("chain", 24), ("ragu", 130)],
})


def default_params():
    d = M["drum"]
    return dict(load="d_penne", seed=0, cook_deg=d["cook_deg"], pour_deg=d["pour_deg"], tilt_dps=10.0, tilt_acc=40.0,
                rpm=0.0, hold=2.0, dx=0.0, dy=0.0, bowl_dx=0.0, bowl_dy=0.0,
                funnel=asdict(Funnel()), pour_y=Bowl().y, deck_drop=0.0, sleeve=0.0, sleeve_gap=0.015, sleeve_part="full", collar=0.0, cover_up=0.0, second_turn=0.0, weigh_s=3.0, flip_s=0.0, flip_ramp=0.25, rpm_after=0.0, turn_delay=-0.3, stop_with_hook=False, halt_deg=None, halt_s=0.0, ribs=3,
                mu_ff=0.30, a_ff=0.010, mu_drum=0.20, a_drum=0.010, mu_fun=0.25, a_fun=0.010, mu_bowl=0.35,
                damp=0.8, dt=0.002, solref=0.005, condim=4)


# ------------------------------------------------------------------ parts
def prism(name, tri, out, t, rgba):
    """triangle (3 x 3) thickened by t in direction out -> convex mesh asset + geom"""
    v = np.vstack([tri, tri + np.asarray(out) * t])
    return (f'<mesh name="{name}" vertex="{g.f(v.ravel())}"/>',
            f'<geom name="{name}" class="wall" type="mesh" mesh="{name}" rgba="{rgba}"/>')


def funnel_shell(F: Funnel, nq=4):
    """square-to-round sheet metal: 4 flat triangles and 4 quarter cones.  Returns list of triangles (world, outlet at x=0)"""
    x, y0, y1 = F.lx / 2, F.y - F.front, F.y + F.back
    zr = F.top_z if F.rear_top_z is None else F.rear_top_z
    xr = x if F.rear_lx is None else F.rear_lx / 2
    C = [np.array([xr, y1, zr]), np.array([-xr, y1, zr]), np.array([-x, y0, F.top_z]), np.array([x, y0, F.top_z])]
    def p(a):
        r = F.out_d / 2 / (max(abs(np.cos(a)), abs(np.sin(a))) if F.square else 1.0)
        return np.array([r * np.cos(a), F.y + r * np.sin(a), F.out_z])
    tris = []
    for k in range(4):
        a0 = k * np.pi / 2                                       # quadrant k belongs to corner k
        for j in range(nq):
            tris.append(np.array([C[k], p(a0 + j * np.pi / 2 / nq), p(a0 + (j + 1) * np.pi / 2 / nq)]))
        tris.append(np.array([C[k], C[(k + 1) % 4], p(a0 + np.pi / 2)]))
    if F.ear:                                                    # upright corner plates: on the rear edge and along the sides up to the front edge
        up = np.array([0, 0, F.ear])
        for sg, q, f in ((1, C[0], C[3]), (-1, C[1], C[2])):
            tris += [np.array([q, q + up, q - np.array([sg * F.ear_w, 0, 0])]), np.array([q, q + up, f])]
    if F.lip:                                                    # level strip that turns back what climbs the rear wall
        a, b = C[0], C[1]
        q = np.array([0, -F.lip, 0])
        tris += [np.array([a, b, a + q]), np.array([b, b + q, a + q])]
    return tris


def funnel_xml(F: Funnel, t=0.012, rgba="0.70 0.75 0.80 0.35"):
    ms, gs = "", ""
    c = np.array([0, F.y, (F.top_z + F.out_z) / 2])
    for i, tri in enumerate(funnel_shell(F)):
        n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        n /= np.linalg.norm(n)
        if (tri.mean(0) - c) @ n < 0:
            n = -n
        if np.ptp(tri[:, 2]) < 1e-9:                             # the level lip is thickened upwards: its lower face is exact
            n = np.array([0, 0, 1.0])
        a, b = prism(f"funnel{i}", tri, n, t, rgba)
        ms += a
        gs += b
    return ms, gs


def bowl_geoms(B: Bowl, dx=0.0, dy=0.0, n=28, t=0.008, rgba="0.86 0.78 0.66 0.55"):
    s = ""
    h = B.height
    sl = np.arctan2(B.top_r - B.bot_r, h)
    L = h / np.cos(sl)
    z0 = B.rim_z - h
    for i in range(n):
        a = 2 * np.pi * i / n
        rm = (B.top_r + B.bot_r) / 2
        nrm = np.array([np.cos(sl), 0, -np.sin(sl)])              # outward normal of the wall in the (r, z) plane
        c = np.array([rm, 0, z0 + h / 2]) + nrm * t / 2
        q = g.quat_mul(g.quat_z(a), np.array([np.cos(sl / 2), 0, np.sin(sl / 2), 0]))
        w = B.top_r * np.tan(np.pi / n) + 0.001
        s += (f'<geom name="bowl{i}" class="wall" type="box" size="{t/2} {w:.6g} {L/2:.6g}" '
              f'pos="{dx + c[0]*np.cos(a):.6g} {B.y + dy + c[0]*np.sin(a):.6g} {c[2]:.6g}" quat="{g.f(q)}" rgba="{rgba}"/>')
    s += f'<geom name="bowlbot" class="wall" type="cylinder" size="{B.bot_r+0.004} 0.004" pos="{dx} {B.y+dy} {z0-0.004:.6g}" rgba="{rgba}"/>'
    return s


def sleeve_geoms(F: Funnel, B: Bowl, d_in, gap, n=24, t=0.004, rgba="0.45 0.60 0.75 0.40", part="full", collar=0.0):
    """short tube between funnel outlet and bowl; it sits on the trough slide and is under the funnel when the trough is parked.
    part="rear": only the rear half (a curved plate on the front end of the trough)"""
    z1, z0 = F.out_z - 0.003, B.rim_z + gap
    s = ""
    for i in range(n):
        a = 2 * np.pi * i / n
        if part == "rear" and np.sin(a) < -0.2:
            continue
        s += (f'<geom name="funnelsleeve{i}" class="wall" type="box" size="{t/2} {d_in/2*np.tan(np.pi/n)+0.0006:.6g} {(z1-z0)/2:.6g}" '
              f'pos="{(d_in/2+t/2)*np.cos(a):.6g} {F.y+(d_in/2+t/2)*np.sin(a):.6g} {(z0+z1)/2:.6g}" quat="{g.f(g.quat_z(a))}" rgba="{rgba}"/>')
        if collar:                                               # flat ring around the lower end, outer diameter `collar`: covers the gap to the bowl rim
            r0, r1 = d_in / 2, collar / 2
            s += (f'<geom name="funnelcollar{i}" class="wall" type="box" size="{(r1-r0)/2:.6g} {r1*np.tan(np.pi/n)+0.0006:.6g} 0.0015" '
                  f'pos="{(r0+r1)/2*np.cos(a):.6g} {F.y+(r0+r1)/2*np.sin(a):.6g} {z0+0.0015:.6g}" quat="{g.f(g.quat_z(a))}" rgba="{rgba}"/>')
    return s


WHEEL = dict(x=-0.120, y=0.365, R=0.272, hole=0.100, handoff=(-0.197, 0.213))     # x from the pour point; hand-off station stays open: the bowl is lifted out there


def on_cover(x, y, by=0.245):
    """is (x, y) over the cover plate?  Wheel disc without: ring for the tube, slot to the front for the tube when the trough moves, hand-off station"""
    W = WHEEL
    return ((np.hypot(x - W["x"], y - W["y"]) < W["R"]) & (np.hypot(x, y - by) > W["hole"]) & ~((np.abs(x) < W["hole"]) & (y < by))
            & (np.hypot(x - W["handoff"][0], y - W["handoff"][1]) > W["hole"]))


def cover_geoms(B, up, edge=0.015, t=0.003, rgba="0.55 0.60 0.65 0.6"):
    """plate `up` above the rims (lower face), all its edges turned up by `edge`"""
    z, s, k, W = B.rim_z + up, "", 0, WHEEL
    X, h = np.arange(-0.400, 0.1601, 0.002), 0.010
    for y in np.arange(W["y"] - W["R"] + h / 2, W["y"] + W["R"], h):
        o = np.flatnonzero(np.diff(np.r_[0, on_cover(X, np.full_like(X, y), B.y).astype(int), 0]))
        for a, b in zip(o[::2], o[1::2]):
            x0, x1 = X[a], X[b - 1]
            if x1 - x0 > 0.003:
                s += f'<geom name="cover{k}" class="wall" type="box" size="{(x1-x0)/2:.5g} {h/2:.5g} {t/2}" pos="{(x0+x1)/2:.5g} {y:.5g} {z+t/2:.5g}" rgba="{rgba}"/>'
                k += 1
    E = []                                                       # edge pieces: centre, direction
    for cx, cy, r, out in ((W["x"], W["y"], W["R"], -1), (0.0, B.y, W["hole"], 1), (*W["handoff"], W["hole"], 1)):
        n = int(2 * np.pi * r / 0.02)
        for a in np.arange(n) * 2 * np.pi / n:
            q = r + out * 0.003
            E.append((cx + q * np.cos(a), cy + q * np.sin(a), a + np.pi / 2, np.pi * r / n + 0.001))
    E += [(sg * (W["hole"] + 0.003), y, np.pi / 2, 0.0105) for sg in (-1, 1) for y in np.arange(0.080, B.y, 0.02)]
    for x, y, a, l in E:
        if on_cover(np.array([x]), np.array([y]), B.y)[0]:
            s += f'<geom name="cover{k}" class="wall" type="box" size="{l:.5g} 0.001 {edge/2}" pos="{x:.5g} {y:.5g} {z+t+edge/2:.5g}" quat="{g.f(g.quat_z(a))}" rgba="{rgba}"/>'
            k += 1
    return s


def fill_drum(load, seed, deg, ribs=3):
    """drop the dish into the drum standing upright, lean it to `deg` while it turns, let it rest. Cached. -> kinds, qpos, spin angle"""
    kinds = g.food_list(load)
    key = hashlib.md5(repr((load, seed, deg, ribs, g.LOADS[load], "v2")).encode()).hexdigest()[:16]
    fn = os.path.join(g.CACHE, f"drum_{load}_{seed}_{key}.npz")
    if os.path.exists(fn):
        z = np.load(fn)
        return kinds, z["q"], float(z["spin"])
    d_ = Drum()
    rng = np.random.default_rng(3000 + seed)
    order = rng.permutation(len(kinds))
    pos, quat = [None] * len(kinds), [None] * len(kinds)
    z = d_.pivot_z - d_.pivot_from_closed + 0.02
    slots = [(0.055 * np.cos(a), 0.055 * np.sin(a)) for a in np.arange(5) * 2 * np.pi / 5]
    turns = {}
    for i, k in enumerate(j for j in range(len(kinds)) if kinds[j] == "chain"):        # long strands lie at the bottom as three nests
        a = 2 * np.pi * (i % 3) / 3
        pos[k], quat[k], turns[k] = g.coil((0.055 * np.cos(a), d_.pivot_y + 0.055 * np.sin(a)), rng.uniform(0, 6.28), z)
        z += 0.0046
    z += 0.012 if turns else 0.0
    order = [j for j in order if kinds[j] != "chain"]
    for i, k in enumerate(order):
        sx, sy = slots[i % 5]
        if i % 5 == 0 and i:
            z += 0.0165
        pos[k] = [sx + rng.uniform(-.008, .008), d_.pivot_y + sy + rng.uniform(-.008, .008), z]
        quat[k] = g.quat_mul(g.quat_z(rng.uniform(0, 6.28)), np.array([np.cos(np.pi / 4), 0, np.sin(np.pi / 4), 0])) if kinds[k] in ("penne", "gnocchi") else g.quat_z(rng.uniform(0, 6.28))
    collar = "".join(f'<geom class="wall" type="box" size="0.01 0.03 {(z-1.39)/2+0.1:.4g}" pos="{0.16*np.cos(a):.5g} {d_.pivot_y+0.16*np.sin(a):.5g} {1.395+(z-1.39)/2+0.1:.5g}" quat="{g.f(g.quat_z(a))}" rgba="0 0 0 0"/>'
                     for a in np.arange(20) * 2 * np.pi / 20) if z > 1.39 else ""
    xml = g.header() + "<worldbody>" + g.drum_body(d_, ribs=ribs) + '<body name="collar" mocap="true">' + collar + "</body>" + g.food_xml(kinds, pos, quat, g.FOOD_ATTR) + "</worldbody></mujoco>"
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    for k, tq in turns.items():
        a = m.jnt_qposadr[m.body_jntadr[m.body(f"f{k}").id]]
        d.qpos[a + 7:a + 7 + 4 * (g.CHAIN["n"] - 1)] = np.tile(tq, g.CHAIN["n"] - 1)
    g.set_surfaces(m, 0.10, 0.0, {"drum": (0.10, 0.0), "rib": (0.10, 0.0)})
    q1, q2 = m.jnt_qposadr[m.joint("drum_t").id], m.jnt_qposadr[m.joint("drum_s").id]
    v1, v2 = m.jnt_dofadr[m.joint("drum_t").id], m.jnt_dofadr[m.joint("drum_s").id]
    dt = m.opt.timestep
    t1, t2, t3 = 1.3, 1.0, 1.0
    om = 8 * 2 * np.pi / 60
    vadr = [m.jnt_dofadr[m.body_jntadr[m.body(f"f{b}").id]] for b in range(len(kinds))]
    for i in range(int((t1 + t2 + t3) / dt)):
        t = i * dt
        u = np.clip((t - t1) / t2, 0, 1)
        phi = np.radians(90 - deg) * (3 * u * u - 2 * u ** 3)
        w = np.radians(90 - deg) * (6 * u - 6 * u * u) / t2
        sp = om * max(0.0, min(t - t1, t2 + t3 - 0.4))
        d.qpos[q1], d.qpos[q2] = phi, sp
        d.qvel[v1], d.qvel[v2] = w, om if t1 < t < t1 + t2 + t3 - 0.4 else 0.0
        if t > t1 and collar:
            d.mocap_pos[0] = [0, 0, 5]
        mujoco.mj_step(m, d)
        if i % 5 == 0 and t < t1:
            for a in vadr:
                v = np.linalg.norm(d.qvel[a:a + 3])
                if v > 1.2:
                    d.qvel[a:a + 3] *= 1.2 / v
    if g.unstable(d):
        raise RuntimeError("filling the drum blew up")
    q = d.qpos[2:].copy()
    np.savez(fn, q=q, spin=sp)
    return kinds, q, float(sp)


def build(P):
    kinds, q, spin = fill_drum(P["load"], P["seed"], P["cook_deg"], P["ribs"])
    F = Funnel(**P["funnel"])
    B = Bowl(y=P["pour_y"], rim_z=Bowl().rim_z - P["deck_drop"], deck_z=Bowl().deck_z - P["deck_drop"])
    drum = replace(Drum(), pivot_y=Drum().pivot_y + P["dy"])
    fm, fg = funnel_xml(F)
    pos, quat = [[0, 0, 0]] * len(kinds), [[1, 0, 0, 0]] * len(kinds)
    head = g.header(P["dt"], P["solref"], P["damp"], P["condim"]).replace("</asset>", fm + "</asset>")
    body = g.drum_body(drum, ribs=P["ribs"], casing=True).replace('<body name="drumtilt" pos="0 ', f'<body name="drumtilt" pos="{P["dx"]:.6g} ')
    xml = (head + '<worldbody><light pos="0.8 -1.2 2.6" dir="-.45 .6 -.7"/>'
           + f'<geom name="floor" type="plane" size="3 3 0.1" pos="0 0 {B.deck_z}" rgba="0.93 0.93 0.92 1" class="wall"/>'
           + body + ("" if P.get("nofunnel") else fg + bowl_geoms(B, P["bowl_dx"], P["bowl_dy"]) + (sleeve_geoms(F, B, P["sleeve"], P["sleeve_gap"], part=P["sleeve_part"], collar=P["collar"]) if P["sleeve"] else "") + (cover_geoms(B, P["cover_up"]) if P["cover_up"] else "")) + g.food_xml(kinds, pos, quat, g.FOOD_ATTR) + "</worldbody></mujoco>")
    m = mujoco.MjModel.from_xml_string(xml)
    # food first in the model? the drum joints come first, food after (same order as in fill_drum)
    q = q.copy()
    n = 0
    for b in range(len(kinds)):                                   # shift with the drum
        a = m.jnt_qposadr[m.body_jntadr[m.body(f"f{b}").id]] - 2
        q[a] += P["dx"]
        q[a + 1] += P["dy"]
    g.set_surfaces(m, P["mu_ff"], P["a_ff"], {"drum": (P["mu_drum"], P["a_drum"]), "rib": (P["mu_drum"], P["a_drum"]), "casing": (P["mu_fun"], P["a_fun"]),
                                              "funnel": (P["mu_fun"], P["a_fun"]), "cover": (P["mu_fun"], P["a_fun"]), "bowl": (P["mu_bowl"], P["a_fun"]), "floor": (1.0, 0.2)})
    return m, drum, F, B, kinds, q, spin


def tilt_path(P):
    """drum angle over time: from COOK to POUR, with one stop on the way if asked for"""
    tt = Path(P["cook_deg"])
    tt.t = 0.1
    if P["halt_deg"] is not None:
        tt.move(P["halt_deg"], P["tilt_dps"], P["tilt_acc"])
        tt.wait(P["halt_s"])
    tt.move(P["pour_deg"], P["tilt_dps"], P["tilt_acc"])
    return tt


def run_pour(over=None, keep=None, hook=None):
    P = default_params()
    P.update(over or {})
    t_wall = time.time()
    m, drum, F, B, kinds, q0, spin = build(P)
    d = mujoco.MjData(m)
    d.qpos[2:] = q0
    masses = np.array([g.piece(k)[1] if k != "chain" else g.CHAIN["mass"] for k in kinds])
    xb = np.array([m.body(f"f{b}").id for b in range(len(kinds))])
    kinds_a = np.array(kinds)
    solid = kinds_a != "ragu"
    links = [np.where(m.body_rootid == b)[0] for b in xb]                         # all links of a long strand
    still, x_old = 0, None
    q1, q2 = m.jnt_qposadr[m.joint("drum_t").id], m.jnt_qposadr[m.joint("drum_s").id]
    v1, v2 = m.jnt_dofadr[m.joint("drum_t").id], m.jnt_dofadr[m.joint("drum_s").id]
    tt = tilt_path(P)
    T_tilt = tt.t
    T = T_tilt + P["hold"]
    dt = P["dt"]
    om = P["rpm"] * 2 * np.pi / 60
    hist, vmax_bowl, peak_fun = [], 0.0, 0.0
    first_out = None
    tcount = 0
    rec_v = []
    crossed = np.zeros(len(kinds), bool)
    seen_f, seen_b = np.zeros(len(kinds), bool), np.zeros(len(kinds), bool)       # was ever inside the funnel / inside the bowl
    T1, after1, i = T, np.nan, -1
    past = np.full((len(kinds), 2), np.nan)                      # where a piece passes the height of the bowl rim
    while True:
        i += 1
        if i >= int(T / dt):
            if not P["second_turn"] or T > T1:
                break
            after1 = float(masses[in_d & solid].sum() * 1000)   # the scale says: more than 2 % of the pasta missing -> wait weigh_s, turn once more
            if after1 <= 0.02 * masses[solid].sum() * 1000:
                break
            T = T1 + P["weigh_s"] + P["second_turn"]
        t = i * dt
        b, bv = tt.at(t)
        w = om if t < T_tilt + P["turn_delay"] else max(om, P["rpm_after"] * 2 * np.pi / 60)
        if T1 <= t < T1 + P["weigh_s"]:
            w = 0.0
        if P["flip_s"] and t > T_tilt + P["turn_delay"]:          # turn to and fro: +rpm for flip_s, ramp of flip_ramp, -rpm for flip_s, ...
            u = (t - T_tilt - P["turn_delay"]) % (2 * (P["flip_s"] + P["flip_ramp"]))
            a1, a2, a3 = P["flip_s"], P["flip_s"] + P["flip_ramp"], 2 * P["flip_s"] + P["flip_ramp"]
            w *= 1.0 if u < a1 else 1 - 2 * (u - a1) / P["flip_ramp"] if u < a2 else -1.0 if u < a3 else -1 + 2 * (u - a3) / P["flip_ramp"]
        spin += w * dt
        d.qpos[q1], d.qpos[q2] = np.radians(90 - b), spin
        d.qvel[v1], d.qvel[v2] = -np.radians(bv), w
        mujoco.mj_step(m, d)
        if i % 5 == 0:
            x = d.subtree_com[xb]
            s, r = drum.local(x - np.array([P["dx"], 0, 0]), b)
            in_d = (s < drum.length) & (r < drum.r + 0.01) & (s > -0.01)
            in_f = (~in_d) & (x[:, 2] > F.out_z) & (x[:, 2] < F.top_z + 0.02) & (np.abs(x[:, 0]) < F.lx / 2 + 0.01) & (x[:, 1] > F.y - F.front - 0.01) & (x[:, 1] < F.y + F.back + 0.01)
            rb = np.hypot(x[:, 0] - P["bowl_dx"], x[:, 1] - B.y - P["bowl_dy"])
            in_b = (rb < B.top_r + 0.002) & (x[:, 2] < B.rim_z + 0.06) & (x[:, 2] > B.deck_z)
            seen_f |= in_f
            seen_b |= (rb < B.top_r - 0.004) & (x[:, 2] < B.rim_z)
            now = x[:, 2] < B.rim_z
            q = now & np.isnan(past[:, 0])
            past[q] = x[q, :2]
            nw = now & ~crossed & (rb < B.top_r)
            if nw.any():
                for k in np.where(nw)[0]:
                    a = m.jnt_dofadr[m.body_jntadr[xb[k]]]
                    rec_v.append(float(np.linalg.norm(d.qvel[a:a + 3])))
                crossed |= nw
            if first_out is None and (~in_d).any():
                first_out = (round(t, 2), round(b, 1))
            tcount += int((in_d & (r > drum.r + 0.006) & (s < drum.length - 0.03)).sum())
            hist.append((t, b, float(masses[in_d].sum()), float(masses[in_f].sum()), float(masses[in_b].sum())))
            if t > T_tilt + 0.5 and x_old is not None:           # stop early once drum and funnel are empty and the bowl is at rest
                out = ~(in_d | in_f | in_b)
                calm = not in_d.any() and not in_f.any() and not (out.any() and np.linalg.norm(x[out] - x_old[out], axis=1).max() > 0.05 * 5 * dt) and (not in_b.any() or np.linalg.norm(x[in_b] - x_old[in_b], axis=1).max() < 0.03 * 5 * dt)
                still = still + 1 if calm else 0
            x_old = x.copy()
        if hook:
            hook(m, d, t, i)
        if still >= 25 and (P["stop_with_hook"] or not hook):
            break
    if g.unstable(d):
        raise RuntimeError("run blew up")
    x = d.subtree_com[xb]
    b = P["pour_deg"]
    s, r = drum.local(x - np.array([P["dx"], 0, 0]), b)
    in_d = (s < drum.length) & (r < drum.r + 0.01) & (s > -0.01)
    rb = np.hypot(x[:, 0] - P["bowl_dx"], x[:, 1] - B.y - P["bowl_dy"])
    in_b = (rb < B.top_r + 0.003) & (x[:, 2] < B.rim_z + 0.06) & (x[:, 2] > B.deck_z)
    in_f = (~in_d) & (~in_b) & (x[:, 2] > F.out_z - 0.03) & (x[:, 2] < F.top_z + 0.05) & (np.abs(x[:, 0]) < F.lx / 2 + 0.02) & (x[:, 1] > F.y - F.front - 0.02) & (x[:, 1] < F.y + F.back + 0.02)
    if P["sleeve"]:                                              # a lump that hangs in the tube is stuck, not spilled
        in_f |= (~in_d) & (~in_b) & (rb < P["sleeve"] / 2 + 0.005) & (x[:, 2] > B.rim_z) & (x[:, 2] < F.out_z)
    hang = np.zeros(len(kinds), bool)
    for k in np.where(kinds_a == "chain")[0]:                                       # a strand that hangs over the rim of the bowl counts as spilled
        y = d.xipos[links[k]]
        hang[k] = bool(((np.hypot(y[:, 0] - P["bowl_dx"], y[:, 1] - B.y - P["bowl_dy"]) > B.top_r + 0.008) & (y[:, 2] < B.rim_z - 0.004)).any())
    in_b &= ~hang
    lost = ~(in_d | in_b | in_f)
    cov = lost & on_cover(x[:, 0], x[:, 1], B.y) & (x[:, 2] > B.rim_z) & (x[:, 2] < B.rim_z + 0.08) if P["cover_up"] else np.zeros(len(kinds), bool)
    hand = lost & ~cov & (np.hypot(past[:, 0] - WHEEL["handoff"][0], past[:, 1] - WHEEL["handoff"][1]) < B.top_r)
    tot = masses.sum()
    H = np.array(hist)
    out95 = H[np.argmax(H[:, 2] < 0.05 * tot), :2] if (H[:, 2] < 0.05 * tot).any() else [np.nan, np.nan]
    res = dict(in_bowl=float(masses[in_b].sum() / tot), drum_g=float(masses[in_d].sum() * 1000), funnel_g=float(masses[in_f].sum() * 1000),
               funnel_solid_g=float(masses[in_f & solid].sum() * 1000), drum_solid_g=float(masses[in_d & solid].sum() * 1000),
               lost_g=float(masses[lost].sum() * 1000), lost_solid_g=float(masses[lost & solid].sum() * 1000),
               solid_in_bowl=float(masses[in_b & solid].sum() / masses[solid].sum()),
               funnel_peak_g=float(H[:, 3].max() * 1000), heap_mm=float((x[in_b, 2].max() - B.rim_z) * 1000) if in_b.any() else np.nan,
               first_out_deg=first_out[1] if first_out else np.nan, empty_t=float(out95[0]), empty_deg=float(out95[1]),
               v_bowl_p95=float(np.percentile(rec_v, 95)) if rec_v else np.nan, tunnel=tcount,
               lost_missed_funnel_g=float(masses[lost & ~seen_f].sum() * 1000), lost_missed_bowl_g=float(masses[lost & seen_f & ~seen_b].sum() * 1000),
               lost_out_of_bowl_g=float(masses[lost & seen_b].sum() * 1000),
               lost_where=[[round(float(v) * 1000) for v in x[k]] for k in np.where(lost)[0][:4]],
               cover_g=float(masses[cov].sum() * 1000), handoff_bowl_g=float(masses[hand].sum() * 1000), beside_g=float(masses[lost & ~cov & ~hand].sum() * 1000),
               beside_where=[[None if np.isnan(v) else round(float(v) * 1000) for v in past[k]] for k in np.where(lost & ~cov)[0][:4]], drum_solid_after_first_g=after1,
               hang_over_rim_g=float(masses[hang].sum() * 1000), t_end=round(t, 2),
               total_g=float(tot * 1000), wall_s=round(time.time() - t_wall, 1))
    res["ok"] = bool(res["solid_in_bowl"] >= 0.98 and res["lost_g"] < 0.05 and res["funnel_solid_g"] < 0.05)
    res["ok_cover"] = bool(res["solid_in_bowl"] >= 0.98 and res["funnel_solid_g"] < 0.05 and not (lost & ~cov).any())
    if keep is not None:
        keep.update(m=m, d=d, hist=H, P=P)
    return res


PLANES = (1.010, 0.985, 0.950, 0.920, 0.890, 0.855)


def landing(over=None, planes=PLANES):
    """pour with nothing under the drum: where (x, y) and at which drum angle does each piece cross the heights in `planes`"""
    P = default_params()
    P.update(over or {})
    P["nofunnel"] = True
    m, drum, F, B, kinds, q0, spin = build(P)
    d = mujoco.MjData(m)
    d.qpos[2:] = q0
    n = len(kinds)
    masses = np.array([g.piece(k)[1] if k != "chain" else g.CHAIN["mass"] for k in kinds])
    xb = np.array([m.body(f"f{b}").id for b in range(n)])
    q1, q2 = m.jnt_qposadr[m.joint("drum_t").id], m.jnt_qposadr[m.joint("drum_s").id]
    v1, v2 = m.jnt_dofadr[m.joint("drum_t").id], m.jnt_dofadr[m.joint("drum_s").id]
    tt = tilt_path(P)
    T, dt, om = tt.t + P["hold"], P["dt"], P["rpm"] * 2 * np.pi / 60
    R = np.full((n, len(planes), 5), np.nan)                      # x, y, angle, speed, time
    prev = d.xpos[xb].copy()
    for i in range(int(T / dt)):
        t = i * dt
        b, bv = tt.at(t)
        d.qpos[q1], d.qpos[q2] = np.radians(90 - b), spin + om * t
        d.qvel[v1], d.qvel[v2] = -np.radians(bv), om
        mujoco.mj_step(m, d)
        x = d.xipos[xb]
        if i > 2:
            for k, z in enumerate(planes):
                c = (prev[:, 2] >= z) & (x[:, 2] < z) & np.isnan(R[:, k, 0])
                if c.any():
                    for j in np.where(c)[0]:
                        R[j, k] = (x[j, 0], x[j, 1], b, np.linalg.norm(x[j] - prev[j]) / dt, t)
        prev = x.copy()
        if i % 50 == 0 and not np.isnan(R[:, -1, 0]).any():
            break
    return dict(P=P, kinds=kinds, masses=masses, R=R)


def sample(seed):
    r = np.random.default_rng(80_000 + seed)
    lu = lambda a, b: float(np.exp(r.uniform(np.log(a), np.log(b))))
    return dict(seed=int(seed % 12), mu_ff=float(r.uniform(0.15, 0.5)), mu_drum=float(r.uniform(0.08, 0.35)), mu_fun=float(r.uniform(0.10, 0.45)),
                mu_bowl=float(r.uniform(0.2, 0.5)), a_ff=lu(0.002, 0.040), a_drum=lu(0.002, 0.030), a_fun=lu(0.002, 0.040),
                dx=float(r.uniform(-.01, .01)), dy=float(r.uniform(-.01, .01)), bowl_dx=float(r.uniform(-.005, .005)), bowl_dy=float(r.uniform(-.005, .005)),
                tilt_dps=float(r.uniform(7, 20)), damp=float(r.uniform(0.5, 1.0)))


def _job(a):
    tag, over = a
    try:
        r = run_pour(over)
    except Exception as e:
        r = dict(ok=False, error=repr(e), in_bowl=0.0, solid_in_bowl=0.0, drum_g=np.nan, funnel_g=np.nan, funnel_solid_g=np.nan, drum_solid_g=np.nan, lost_g=np.nan, heap_mm=np.nan, funnel_peak_g=np.nan, tunnel=0)
    return tag, over, r


def summarise(rs):
    ok = sum(r["ok"] for _, r in rs)
    p, lo, hi = wilson(ok, len(rs))
    v = lambda k: np.array([r.get(k, np.nan) for _, r in rs], float)
    return dict(trials=len(rs), passed=ok, pass_rate=round(p, 3), ci95=[round(lo, 3), round(hi, 3)], in_bowl_mean=round(float(np.nanmean(v("in_bowl"))), 4),
                solid_in_bowl_mean=round(float(np.nanmean(v("solid_in_bowl"))), 4), solid_in_bowl_p5=round(float(np.nanpercentile(v("solid_in_bowl"), 5)), 4), spilled_trials=int((v("lost_g") > 0.05).sum()), lost_g_mean=round(float(np.nanmean(v("lost_g"))), 1), lost_g_max=round(float(np.nanmax(v("lost_g"))), 1),
                piece_stuck_in_funnel_trials=int((v("funnel_solid_g") > 0.05).sum()), funnel_g_max=round(float(np.nanmax(v("funnel_g"))), 1),
                lost_missed_funnel_g=round(float(np.nanmean(v("lost_missed_funnel_g"))), 1), lost_missed_bowl_g=round(float(np.nanmean(v("lost_missed_bowl_g"))), 1),
                lost_bounced_out_g=round(float(np.nanmean(v("lost_out_of_bowl_g"))), 1),
                solid_left_in_drum_trials=int((v("drum_solid_g") > 0.05).sum()),
                drum_g_mean=round(float(np.nanmean(v("drum_g"))), 1), drum_g_max=round(float(np.nanmax(v("drum_g"))), 1),
                heap_mm_p95=round(float(np.nanpercentile(v("heap_mm"), 95)), 0), funnel_peak_g=round(float(np.nanmean(v("funnel_peak_g"))), 0),
                tunnel=int(np.nansum(v("tunnel"))), errors=sum("error" in r for _, r in rs))


def campaign(cases, n, procs=4, first=0, quiet=False):
    from multiprocessing import Pool
    jobs = []
    for name, over in cases.items():
        for s in range(first, first + n):
            p = sample(s)
            ov = {k: v for k, v in over.items() if not k.startswith("_")}
            for k in ("dx", "dy"):                                # a systematic error comes on top of the random one
                if "_add_" + k in over:
                    p[k] += over["_add_" + k]
            if "_funnel" in over:
                ov["funnel"] = {**asdict(Funnel()), **over["_funnel"]}
                ov.setdefault("pour_y", ov["funnel"]["y"])
            p.update(ov)
            jobs.append((name, p))
    out = {k: [] for k in cases}
    with Pool(procs) as pool:
        for tag, over, r in pool.imap_unordered(_job, jobs, chunksize=1):
            out[tag].append((over, r))
            if len(out[tag]) == n and not quiet:
                print(f"{tag:44s} {json.dumps(summarise(out[tag]))}", flush=True)
    return {k: summarise(rs) for k, rs in out.items()}, out


# ------------------------------------------------------------------ does the swinging drum hit the funnel?
def funnel_clearance(F: Funnel, d=Drum(), degs=np.arange(-45, 61, 1.0), dy=0.0):
    import a0_clearance as c0
    pts = []
    for tri in funnel_shell(F, 6):
        for u in np.linspace(0, 1, 30):
            for v in np.linspace(0, 1 - u, max(2, int(30 * (1 - u)) + 1)):
                pts.append(tri[0] * (1 - u - v) + tri[1] * u + tri[2] * v)
    pts = np.array(pts)
    pts[:, 1] -= dy
    best = min(((c0.head_gap(pts, b, d).min(), b) for b in degs))
    return round(best[0] * 1000, 1), best[1]


if __name__ == "__main__":
    print("smallest gap between funnel sheet and cook head (casing 390, coil box 80, motor end; all assumed sizes):")
    for nm, F in (("spec: 220 deep, top Z 985", Funnel()), ("300 deep (turned round)", Funnel(lx=0.220, front=0.150, back=0.150))):
        print("  ", nm, funnel_clearance(F))
    for load in ("d_penne", "d_ravioli", "d_gnocchi", "d_dry"):
        r = run_pour(dict(load=load))
        print(load, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}, flush=True)
