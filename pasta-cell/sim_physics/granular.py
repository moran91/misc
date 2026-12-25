"""MuJoCo scenes for food pieces, cup, drum, funnel and bowl.

Units: m, kg, s.  World frame as in geom.py (x = 0 on the drum axis, y to the back, z up).

Kinematic parts (cup, drum) have real joints with a huge armature; before every step their position and speed are
overwritten with the planned path, so contacts "feel" the true wall speed but cannot push the machine around.
Contact stickiness uses MuJoCo's per-contact adhesion force with a 0.5 mm reach.  Two traps, both found by
check_model.py: with zero reach a sticky piece cannot hang from a wall at all, and the engine ignores stickiness that is
set after compiling unless it was non-zero in the XML (hence the 1e-9 below).
"""
from __future__ import annotations
import hashlib, os, tempfile
import numpy as np
import mujoco
from geom import Drum, Cup, KIT, FINISH, Funnel, Bowl, Tool

CACHE = os.environ.get("SIM_CACHE", os.path.join(tempfile.gettempdir(), "pasta_sim_cache"))
os.makedirs(CACHE, exist_ok=True)
GAP = 0.0005                    # reach of the stickiness (m), sum of both surfaces
ARM = 1e4
FILL_MU = 0.06
ITER, TOL = int(os.environ.get("SIM_ITER", 80)), os.environ.get("SIM_TOL", "1e-7")     # solver effort.  15 / 1e-5 is twice as fast but WRONG for sticky food


# ------------------------------------------------------------------ food
def piece(kind):
    """one piece: list of (type, size, pos, quat), mass kg, colour"""
    if kind == "penne":
        return [("capsule", (0.006, 0.0165), None, None)], 0.280 / 75, "0.93 0.80 0.52 1"
    if kind == "ravioli":       # flat sealed edge + filled pillow
        return [("box", (0.025, 0.025, 0.002), None, None), ("ellipsoid", (0.0195, 0.0195, 0.006), None, None)], 0.0167, "0.95 0.84 0.60 1"
    if kind == "gnocchi":
        return [("capsule", (0.0095, 0.0045), None, None)], 0.006, "0.96 0.90 0.72 1"
    if kind == "mushroom":
        return [("ellipsoid", (0.014, 0.010, 0.0035), None, None)], 0.0025, "0.55 0.42 0.32 1"
    if kind == "tomato":        # half cherry tomato
        return [("ellipsoid", (0.013, 0.013, 0.009), None, None)], 0.0067, "0.85 0.20 0.13 1"
    if kind == "ragu":          # 2 g of meat sauce.  Real sauce fills the gaps between the pasta and hard balls cannot,
        #                         so the ball is smaller than 2 g of sauce would be; this gives the true fill level.
        return [("sphere", (0.0060,), None, None)], 0.002, "0.55 0.20 0.12 1"
    if kind == "mozz":          # one shred of mozzarella
        return [("capsule", (0.0022, 0.0105), None, None)], 0.00033, "0.98 0.97 0.90 1"
    if kind == "parm":          # small cluster of grated parmesan
        return [("sphere", (0.0030,), None, None)], 0.00013, "0.95 0.86 0.55 1"
    raise KeyError(kind)


LOADS = {                       # what sits in a cup
    "penne": [("penne", 75), ("mushroom", 8)],
    "penne_tomato": [("penne", 75), ("tomato", 6)],
    "ravioli": [("ravioli", 12), ("mushroom", 8)],
    "gnocchi": [("gnocchi", 42)],
    "ragu": [("penne", 75), ("ragu", 110)],
    "big": [("penne", 75), ("ragu", 185)],        # 650 g, the heaviest kit the spec allows
    "cheese30": [("mozz", 60), ("parm", 77)],
    "cheese50": [("mozz", 60), ("parm", 230)],
    "long": [("chain", 24)],
}
CHAIN = dict(n=11, seg=0.022, r=0.0036, mass=0.280 / 24)   # a "strand" stands for a bundle of ~5 fettuccine, 24 cm long, laid in as a nest


def food_list(load):
    out = []
    for k, n in LOADS[load]:
        out += [k] * n
    return out


def geom_xml(kind, food_attr):
    gs, mass, rgba = piece(kind)
    s = ""
    for i, (t, size, pos, quat) in enumerate(gs):
        mm = mass / len(gs)
        s += f'<geom type="{t}" size="{" ".join(f"{v:.6g}" for v in size)}" mass="{mm:.6g}" rgba="{rgba}" {food_attr}/>'
    return s


def coil(centre, yaw, z):
    """start pose of a strand wound up as a flat helix: position, quaternion of the first link, and the turn of every following link"""
    c = CHAIN
    pitch = np.arcsin(2.3 * c["r"] / (8 * c["seg"]))
    q0 = quat_mul(quat_z(yaw), np.array([np.cos(pitch / 2), 0, -np.sin(pitch / 2), 0]))
    turn = quat_mul(quat_mul(q0 * np.array([1, -1, -1, -1]), quat_z(np.pi / 4)), q0)
    loc = np.array([c["seg"] / 2, c["seg"] / 2 / np.tan(np.pi / 8)])
    ca, sa = np.cos(yaw), np.sin(yaw)
    p = [centre[0] - (ca * loc[0] - sa * loc[1]), centre[1] - (sa * loc[0] + ca * loc[1]), z]
    return p, q0, turn


def food_xml(kinds, pos, quat, food_attr):
    """free bodies; chains become articulated bodies"""
    s = ""
    for i, k in enumerate(kinds):
        p = " ".join(f"{v:.6g}" for v in pos[i])
        q = " ".join(f"{v:.6g}" for v in quat[i])
        if k == "chain":
            c = CHAIN
            m = c["mass"] / c["n"]
            inner = ""
            for j in range(c["n"]):
                jt = '<freejoint/>' if j == 0 else '<joint type="ball" damping="2e-5" stiffness="0" armature="3e-7"/>'
                pp = f'pos="{p}" quat="{q}" name="f{i}"' if j == 0 else f'pos="{c["seg"]} 0 0"'
                inner += (f'<body {pp}>{jt}<geom type="capsule" fromto="0 0 0 {c["seg"]} 0 0" size="{c["r"]}" mass="{m:.6g}" '
                          f'rgba="0.93 0.82 0.55 1" {food_attr}/>')
            s += inner + "</body>" * c["n"]
        else:
            s += f'<body name="f{i}" pos="{p}" quat="{q}"><freejoint/>{geom_xml(k, food_attr)}</body>\n'
    return s


FOOD_ATTR = 'class="food"'


def header(dt=0.002, solref=0.005, damp=1.0, condim=4, extra_opt=""):
    return f"""<mujoco><option timestep="{dt}" integrator="implicitfast" cone="elliptic" impratio="3" fricmix="geometric"
 solmix="series" solver="CG" tolerance="{TOL}" iterations="{ITER}" {extra_opt}/>
 <size memory="120M"/>
 <visual><global offwidth="1600" offheight="1200" fovy="35"/><quality shadowsize="4096"/><headlight ambient=".45 .45 .45" diffuse=".45 .45 .45" specular=".1 .1 .1"/>
 <map znear="0.01" zfar="20"/></visual>
 <asset><texture type="skybox" builtin="gradient" rgb1="1 1 1" rgb2=".9 .93 .96" width="64" height="64"/></asset>
 <default>
  <default class="food"><geom contype="1" conaffinity="3" condim="{condim}" friction="0.5 0.002 0.0005" gap="{GAP/2}" adhesion="1e-9" solref="{solref} {damp}"/></default>
  <default class="wall"><geom contype="2" conaffinity="1" condim="{condim}" priority="1" friction="0.4 0.002 0.0005" gap="{GAP/2}" adhesion="1e-9" solref="{solref} {damp}"/></default>
 </default>"""


# ------------------------------------------------------------------ walls
def quat_x(a):
    return np.array([np.cos(a / 2), np.sin(a / 2), 0, 0])


def quat_z(a):
    return np.array([np.cos(a / 2), 0, 0, np.sin(a / 2)])


def quat_mul(a, b):
    r = np.zeros(4)
    mujoco.mju_mulQuat(r, np.asarray(a, float), np.asarray(b, float))
    return r


def f(v):
    return " ".join(f"{x:.6g}" for x in np.atleast_1d(v))


def cup_geoms(cup: Cup, t=0.004, rgba="0.72 0.75 0.78 0.35", collar=0.0, name="cup"):
    """walls in the cup frame shifted so the origin is the tilt axis. Inner faces are exact; thickness goes outward."""
    s = ""
    z0 = -cup.axis_above_rim
    H = cup.depth
    d = np.radians(cup.draft_deg)
    hx, hy = cup.half(H / 2)
    L = H / 2 / np.cos(d) + 0.002
    # long walls (normal +-x)
    for sg in (1, -1):
        q = quat_mul([1, 0, 0, 0], np.array([np.cos(sg * d / 2), 0, np.sin(sg * d / 2), 0]))
        s += f'<geom name="{name}_x{sg}" class="wall" type="box" size="{t/2} {hy+0.004:.6g} {L:.6g}" pos="{sg*(hx+t/2/np.cos(d)):.6g} 0 {z0-H/2:.6g}" quat="{f(q)}" rgba="{rgba}"/>'
        q = quat_x(-sg * d)
        s += f'<geom name="{name}_y{sg}" class="wall" type="box" size="{hx+0.004:.6g} {t/2} {L:.6g}" pos="0 {sg*(hy+t/2/np.cos(d)):.6g} {z0-H/2:.6g}" quat="{f(q)}" rgba="{rgba}"/>'
    # rounded vertical corners: two flat facets each
    r = cup.corner_r
    for sx in (1, -1):
        for sy in (1, -1):
            for k, a in enumerate((22.5, 67.5)):
                a = np.radians(a)
                n = np.array([sx * np.cos(a), sy * np.sin(a)])
                c = np.array([sx * (hx - r), sy * (hy - r)]) + n * (r * np.cos(np.radians(22.5)) * 1.03 + t / 2)
                ang = np.arctan2(n[1], n[0])
                w = r * np.tan(np.radians(22.5)) + 0.001
                # lean the facet with the draft
                axis = np.array([n[1], -n[0], 0.0])
                qd = np.r_[np.cos(d / 2), -np.sin(d / 2) * axis]
                q = quat_mul(qd, quat_z(ang))
                s += f'<geom name="{name}_c{sx}{sy}{k}" class="wall" type="box" size="{t/2} {w:.6g} {L:.6g}" pos="{c[0]:.6g} {c[1]:.6g} {z0-H/2:.6g}" quat="{f(q)}" rgba="{rgba}"/>'
    bx, by = cup.half(H)
    s += f'<geom name="{name}_bot" class="wall" type="box" size="{bx+t:.6g} {by+t:.6g} {t/2}" pos="0 0 {z0-H-t/2:.6g}" rgba="{rgba}"/>'
    # bottom edge rounding: one 45 deg facet per side
    rb = cup.bottom_r
    cut = rb * (2 - np.sqrt(2))
    for sg in (1, -1):
        off = (cut / 2 + t / 2 / np.sqrt(2))
        w = cut / np.sqrt(2) + 0.0005
        q = np.array([np.cos(sg * np.pi / 8), 0, np.sin(sg * np.pi / 8), 0])
        s += f'<geom name="{name}_bx{sg}" class="wall" type="box" size="{t/2} {by:.6g} {w:.6g}" pos="{sg*(bx-cut/2+t/2/np.sqrt(2)):.6g} 0 {z0-H+cut/2-t/2/np.sqrt(2):.6g}" quat="{f(q)}" rgba="{rgba}"/>'
        q = quat_x(-sg * np.pi / 4)
        s += f'<geom name="{name}_by{sg}" class="wall" type="box" size="{bx:.6g} {t/2} {w:.6g}" pos="0 {sg*(by-cut/2+t/2/np.sqrt(2)):.6g} {z0-H+cut/2-t/2/np.sqrt(2):.6g}" quat="{f(q)}" rgba="{rgba}"/>'
    # flange
    fx, fy, w = cup.lx_rim / 2, cup.ly_rim / 2, cup.flange
    for sg in (1, -1):
        s += f'<geom name="{name}_fy{sg}" class="wall" type="box" size="{fx:.6g} {w/2-0.0015:.6g} 0.001" pos="0 {sg*(fy-w/2+0.0015):.6g} {z0-0.001:.6g}" rgba="{rgba}"/>'
        s += f'<geom name="{name}_fx{sg}" class="wall" type="box" size="{w/2-0.0015:.6g} {fy:.6g} 0.001" pos="{sg*(fx-w/2+0.0015):.6g} 0 {z0-0.001:.6g}" rgba="{rgba}"/>'
    if collar:                  # only while filling: a chute above the rim
        for sg in (1, -1):
            s += f'<geom class="wall" type="box" size="0.005 {cup.iy+0.01} {collar/2}" pos="{sg*(cup.ix+0.005)} 0 {z0+collar/2}" rgba="0 0 0 0"/>'
            s += f'<geom class="wall" type="box" size="{cup.ix+0.01} 0.005 {collar/2}" pos="0 {sg*(cup.iy+0.005)} {z0+collar/2}" rgba="0 0 0 0"/>'
    return s


def drum_geoms(d: Drum, n=32, t=0.020, rgba="0.35 0.37 0.40 0.30", ribs=0, rib_h=0.025, rib_w=0.006, rib_len=None,
               casing=False):
    """tube in the drum frame: origin at the pivot, +z from closed end to mouth"""
    z0, z1 = -d.pivot_from_closed, d.length - d.pivot_from_closed
    s = ""
    w = d.r * np.tan(np.pi / n) + 0.0008
    for i in range(n):
        a = 2 * np.pi * i / n
        rr = d.r + t / 2
        s += f'<geom name="drum{i}" class="wall" type="box" size="{t/2} {w:.6g} {(z1-z0)/2:.6g}" pos="{rr*np.cos(a):.6g} {rr*np.sin(a):.6g} {(z0+z1)/2:.6g}" quat="{f(quat_z(a))}" rgba="{rgba}"/>'
    s += f'<geom name="drum_end" class="wall" type="box" size="{d.r+t} {d.r+t} {t/2}" pos="0 0 {z0-t/2:.6g}" rgba="0 0 0 0"/>'
    s += f'<geom type="cylinder" size="{d.r+t} {t/2}" pos="0 0 {z0-t/2:.6g}" rgba="{rgba}" contype="0" conaffinity="0" mass="0"/>'
    if casing:                  # front face of the casing around the mouth: food can lie on it or run down it
        k = 16
        rm, hw = (d.r + t + d.casing_r) / 2, (d.casing_r - d.r - t) / 2
        for i in range(k):
            a = 2 * np.pi * i / k
            s += (f'<geom name="casing{i}" class="wall" type="box" size="{hw+0.002:.6g} {d.casing_r*np.tan(np.pi/k):.6g} 0.010" '
                  f'pos="{rm*np.cos(a):.6g} {rm*np.sin(a):.6g} {z1-0.010:.6g}" quat="{f(quat_z(a))}" rgba="0.75 0.77 0.80 0.35"/>')
    rl = rib_len or (d.length - 0.06)
    for i in range(ribs):
        a = 2 * np.pi * i / ribs + np.pi / n
        rr = d.r - rib_h / 2
        s += f'<geom name="rib{i}" class="wall" type="box" size="{rib_h/2} {rib_w/2} {rl/2}" pos="{rr*np.cos(a):.6g} {rr*np.sin(a):.6g} {z0+rl/2+0.002:.6g}" quat="{f(quat_z(a))}" rgba="0.8 0.45 0.2 1"/>'
    return s


def kin_joint(name, typ, axis, dof_arm=ARM):
    return f'<joint name="{name}" type="{typ}" axis="{axis}" armature="{dof_arm}"/>'


def cup_body(cup, collar=0.0, fixed=False, name="cup", tool=False):
    """the cup alone (fixed, for filling) or cup + cup tool: the tool body slides in x, y, z, the cup turns in it"""
    inert = '<inertial pos="0 0 0" mass="0.3" diaginertia="0.001 0.001 0.001"/>'
    if fixed:
        return f'<body name="{name}" gravcomp="1">{inert}{cup_geoms(cup, collar=collar, name=name)}</body>'
    sl = (kin_joint(name + "_x", "slide", "1 0 0") + kin_joint(name + "_y", "slide", "0 1 0") + kin_joint(name + "_z", "slide", "0 0 1"))
    pad = ""
    if tool:
        for sg in (1, -1):
            pad += (f'<geom name="paddle{sg}" class="wall" type="box" size="0.002 0.0225 {(cup.axis_above_rim+0.016)/2:.6g}" '
                    f'pos="{sg*0.056} 0 {-(cup.axis_above_rim+0.006)/2+0.005:.6g}" rgba="0.35 0.45 0.60 1"/>')
    return (f'<body name="tool" gravcomp="1">{sl}{inert}{tool_geoms() if tool else ""}'
            f'<body name="{name}" gravcomp="1">{kin_joint(name + "_t", "hinge", "1 0 0")}{inert}{cup_geoms(cup, name=name)}{pad}</body></body>')


def tool_geoms(t: Tool = Tool(), rgba="0.35 0.45 0.60 1"):
    """rev B cup tool, the parts that do not turn: two side arms and the block behind them"""
    s = ""
    w, xm = (t.arm_out - t.arm_in) / 2, (t.arm_out + t.arm_in) / 2
    rise = t.back_up + t.arm_r
    L = np.hypot(t.back_from, rise)
    for sg in (1, -1):
        s += f'<geom name="arm{sg}a" class="wall" type="cylinder" size="{t.arm_r} {w}" pos="{sg*xm} 0 0" euler="0 90 0" rgba="{rgba}"/>'
        s += (f'<geom name="arm{sg}b" class="wall" type="box" size="{w} {L/2:.6g} {t.arm_r*0.8}" pos="{sg*xm} {t.back_from/2} {rise/2}" '
              f'quat="{f(quat_x(np.arctan2(rise, t.back_from)))}" rgba="{rgba}"/>')
    s += (f'<geom name="armblock" class="wall" type="box" size="{t.back_half} {(t.back_to-t.back_from)/2} {(t.back_top-t.back_up)/2}" '
          f'pos="0 {(t.back_to+t.back_from)/2} {(t.back_top+t.back_up)/2}" rgba="{rgba}"/>')
    return s


def post_geoms(posts):
    return "".join(f'<geom name="post{i}" class="wall" type="cylinder" size="{p.r} {p.h/2}" pos="{p.x:.6g} {p.y} {p.z+p.h/2:.6g}" rgba="0.55 0.55 0.6 1"/>'
                   for i, p in enumerate(posts))


def drum_body(d: Drum, **kw):
    return (f'<body name="drumtilt" pos="0 {d.pivot_y} {d.pivot_z}" gravcomp="1">{kin_joint("drum_t", "hinge", "1 0 0")}'
            f'<inertial pos="0 0 0" mass="5" diaginertia="0.1 0.1 0.1"/>'
            f'<body name="drum" gravcomp="1">{kin_joint("drum_s", "hinge", "0 0 1")}'
            f'<inertial pos="0 0 0" mass="5" diaginertia="0.1 0.1 0.1"/>{drum_geoms(d, **kw)}</body></body>')


def unstable(d):
    """the engine silently restarts a run that blew up; every test calls this and counts such a run as an error"""
    return any(d.warning[int(w)].number for w in (mujoco.mjtWarning.mjWARN_BADQPOS, mujoco.mjtWarning.mjWARN_BADQVEL, mujoco.mjtWarning.mjWARN_BADQACC))


# ------------------------------------------------------------------ surfaces
def set_surfaces(m, mu_ff, a_ff, walls):
    """mu_ff, a_ff: food on food friction and stick force per contact (N).
    walls: {name prefix: (friction, stick force per contact N)}"""
    foodmask = m.geom_contype == 1
    m.geom_friction[foodmask, 0] = mu_ff
    m.geom_adhesion[foodmask] = a_ff / 2
    for g in range(m.ngeom):
        nm = m.geom(g).name
        for p, (mu, a) in walls.items():
            if nm.startswith(p):
                m.geom_friction[g, 0] = mu
                m.geom_adhesion[g] = a


# ------------------------------------------------------------------ fills (cached)
def food_state(m, d, n):
    """pose of every food piece root (n x 7)"""
    out = np.zeros((n, 7))
    for i in range(n):
        j = m.body_jntadr[m.body(f"f{i}").id]
        a = m.jnt_qposadr[j]
        out[i] = d.qpos[a:a + 7]
    return out


def fill_cup(load, seed, cup: Cup = KIT, dt=0.002, verbose=False):
    """Drop the pieces into an upright cup and let them settle.  Returns kinds, qpos of the food in the cup frame
    (origin at the tilt axis)."""
    key = hashlib.md5(repr((load, seed, cup, CHAIN, LOADS[load], [piece(k)[0:2] for k in set(food_list(load)) if k != "chain"], "v9" if load == "long" else "v7", FILL_MU)).encode()).hexdigest()[:16]
    fn = os.path.join(CACHE, f"fill_{load}_{seed}_{key}.npz")
    kinds = food_list(load)
    if os.path.exists(fn):
        return kinds, np.load(fn)["q"]
    rng = np.random.default_rng(1000 + seed)
    order = rng.permutation(len(kinds))
    kinds_o = [kinds[i] for i in order]
    pos, quat, turns = [], [], []
    z = -cup.axis_above_rim - cup.depth + 0.012
    step = {"penne": 0.0125, "ravioli": 0.016, "gnocchi": 0.011, "mushroom": 0.009, "tomato": 0.013, "ragu": 0.006,
            "chain": 0.0065, "mozz": 0.0016, "parm": 0.0014}
    small = load.startswith("cheese")
    for k in kinds_o:
        ex, ey = cup.half(cup.depth)
        if k == "chain":        # two nests side by side
            p, q, turn = coil((rng.uniform(-0.001, 0.001), (0.036 if len(pos) % 2 else -0.036) + rng.uniform(-0.002, 0.002)), rng.uniform(0, 6.28), z)
            pos.append(p)
            quat.append(q)
            turns.append(turn)
        else:
            mx = {"penne": 0.018, "ravioli": 0.030, "gnocchi": 0.014, "mushroom": 0.014, "tomato": 0.013, "ragu": 0.0075, "mozz": 0.012, "parm": 0.003}[k]
            pos.append([rng.uniform(-1, 1) * max(ex - mx, 0.001), rng.uniform(-1, 1) * max(ey - mx - (0.006 if k == "penne" else 0), 0.001), z])
            yaw = rng.uniform(0, 2 * np.pi)
            if k == "ravioli":
                yaw = rng.uniform(-0.2, 0.2)
                q = quat_z(yaw)
            elif k in ("penne", "gnocchi", "mozz"):      # lie flat, random heading, a few degrees of slope
                tilt = np.pi / 2 + rng.normal(0, 0.15)
                q = quat_mul(quat_z(yaw), np.array([np.cos(tilt / 2), 0, np.sin(tilt / 2), 0]))
            else:
                q = quat_z(yaw)
            quat.append(q)
        z += step[k]
    collar = z + cup.axis_above_rim + 0.08
    xml = header(dt=dt, solref=0.005) + "<worldbody>" + cup_body(cup, collar=collar, fixed=True) + food_xml(kinds_o, pos, quat, FOOD_ATTR) + "</worldbody></mujoco>"
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    if turns:
        w = 7 + 4 * (CHAIN["n"] - 1)
        for i, tq in enumerate(turns):
            d.qpos[i * w + 7:(i + 1) * w] = np.tile(tq, CHAIN["n"] - 1)
    # cooked pasta is soft and slippery and packs closer than hard rods: fill with low friction and tap the cup
    set_surfaces(m, FILL_MU, 0.0, {"cup": (FILL_MU, 0.0)})
    T = 2.0 if load != "long" else 2.6
    vmax = 1.0
    for i in range(int(T / dt)):
        t = i * dt
        # tapping: short extra pulls of gravity while the pieces come to rest
        m.opt.gravity[2] = -9.81 * (1 + (2.0 if (1.0 < t < T - 0.35 and (t * 8) % 1 < 0.3) else 0.0))
        mujoco.mj_step(m, d)
        if i % 5 == 0:
            for b in range(len(kinds_o)):
                a = m.jnt_dofadr[m.body_jntadr[m.body(f"f{b}").id]]
                v = np.linalg.norm(d.qvel[a:a + 3])
                if v > vmax:
                    d.qvel[a:a + 3] *= vmax / v
    q = d.qpos.copy()
    # back to the original piece order
    if "chain" in kinds:
        np.savez(fn, q=q)
        return kinds, q
    qq = q.reshape(-1, 7)
    out = np.zeros_like(qq)
    out[order] = qq
    np.savez(fn, q=out)
    return kinds, out


def to_world(q, rot_deg, trans):
    """rotate piece poses (n x 7) about x by rot_deg, then shift"""
    q = np.asarray(q).reshape(-1, 7)
    a = np.radians(rot_deg)
    R = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    out = q.copy()
    out[:, :3] = q[:, :3] @ R.T + np.asarray(trans)
    qa = quat_x(a)
    for i in range(len(q)):
        out[i, 3:] = quat_mul(qa, q[i, 3:])
    return out
