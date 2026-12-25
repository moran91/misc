"""Test A, part 0: does the cup or the cup tool hit anything on the way in, while tipping, and on the way out?
Pure geometry in 3D, no physics.  Moving points (cup skin, side arms, tool block) against solid shapes
(drum casing ring, coil box, motor end, nozzle posts).  Negative = the parts overlap = crash.
"""
import json, os, sys
import numpy as np
from geom import (Drum, Tool, KIT, FINISH, NOZZLES, WASH, INFRARED, machine, HERE, REVB)

D, T = Drum(), Tool()


# ------------------------------------------------------------------ moving parts as point clouds (origin = tilt axis)
def cup_points(cup, step=0.004):
    pts = []

    def ring(hx, hy, r, z):
        r = min(r, hx, hy)
        n = lambda L: max(2, int(L / step) + 1)
        xs = np.linspace(-hx + r, hx - r, n(2 * (hx - r)))
        ys = np.linspace(-hy + r, hy - r, n(2 * (hy - r)))
        an = np.linspace(0, np.pi / 2, max(3, n(r * np.pi / 2)))
        out = [np.c_[xs, np.full_like(xs, hy)], np.c_[xs, np.full_like(xs, -hy)],
               np.c_[np.full_like(ys, hx), ys], np.c_[np.full_like(ys, -hx), ys]]
        for sx in (1, -1):
            for sy in (1, -1):
                out.append(np.c_[sx * (hx - r + r * np.cos(an)), sy * (hy - r + r * np.sin(an))])
        o = np.vstack(out)
        return np.c_[o, np.full(len(o), z)]

    for z in (0.0, -0.002):                                     # rim flange, 2 mm thick
        pts.append(ring(cup.lx_rim / 2, cup.ly_rim / 2, cup.corner_r + cup.flange, z))
    for dd in np.arange(0.003, cup.depth + 1e-9, step):         # body
        hx, hy = cup.half(dd)
        over = dd - (cup.depth - cup.bottom_r)
        inset = cup.bottom_r - np.sqrt(max(cup.bottom_r ** 2 - over ** 2, 0)) if over > 0 else 0.0
        pts.append(ring(hx + cup.wall - inset, hy + cup.wall - inset, max(cup.corner_r - inset, 0.004), -dd))
    hx, hy = cup.half(cup.depth)
    g = np.stack(np.meshgrid(np.linspace(-hx + cup.bottom_r, hx - cup.bottom_r, 16),
                             np.linspace(-hy + cup.bottom_r, hy - cup.bottom_r, 30)), -1).reshape(-1, 2)
    pts.append(np.c_[g, np.full(len(g), -cup.depth)])
    p = np.vstack(pts)
    p[:, 2] -= cup.axis_above_rim
    return p


def paddle_points(cup):
    """thin paddles that turn with the cup: 45 mm long, from the axis down to just under the flange"""
    y, z = np.meshgrid(np.linspace(-0.0225, 0.0225, 12), np.linspace(-cup.axis_above_rim - 0.006, 0.010, 12))
    p = [np.c_[np.full(y.size, sg * x), y.ravel(), z.ravel()] for sg in (1, -1) for x in (0.054, 0.058)]
    return np.vstack(p)


def tool_points():
    """parts of the tool that do not turn: side arms and the block behind"""
    out = []
    an = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    for sg in (1, -1):
        for x in np.linspace(T.arm_in, T.arm_out, 6):
            for u in np.linspace(0, 1, 28):                     # arm rises from the axis to the block
                cy, cz = u * T.back_from, u * (T.back_up + T.arm_r)
                rr = T.arm_r
                out.append(np.c_[np.full(24, sg * x), cy + rr * np.cos(an) * (0.6 if u else 1), cz + rr * np.sin(an)])
    xs = np.linspace(-T.back_half, T.back_half, 41)
    ys = np.linspace(T.back_from, T.back_to, 50)
    zs = np.linspace(T.back_up, T.back_top, 32)
    X, Y = np.meshgrid(xs, ys)
    out.append(np.c_[X.ravel(), Y.ravel(), np.full(X.size, T.back_up)])
    X, Z = np.meshgrid(xs, zs)
    out.append(np.c_[X.ravel(), np.full(X.size, T.back_from), Z.ravel()])
    Y, Z = np.meshgrid(ys, zs)
    for sg in (1, -1):
        out.append(np.c_[np.full(Y.size, sg * T.back_half), Y.ravel(), Z.ravel()])
    return np.vstack(out)


def turn(p, tilt):
    t = -np.radians(tilt)
    y, z = p[:, 1], p[:, 2]
    return np.c_[p[:, 0], y * np.cos(t) - z * np.sin(t), y * np.sin(t) + z * np.cos(t)]


# ------------------------------------------------------------------ solid shapes: signed distance
def box_sd(*pairs):
    """pairs of (coordinate array, lo, hi): signed distance to an axis-aligned box in those coordinates"""
    o = [np.maximum(lo - c, c - hi) for c, lo, hi in pairs]
    o = np.stack(o)
    out = np.linalg.norm(np.maximum(o, 0), axis=0)
    ins = np.minimum(o.max(0), 0)
    return out + ins


def head_gap(p, deg, d=D):
    """to casing ring + closed end + coil box + motor end"""
    s, q, x = d.frame(p, deg)
    r = np.hypot(q, x)
    g = box_sd((s, 0.0, d.length), (r, d.r, d.casing_r))
    g = np.minimum(g, box_sd((s, -0.004, 0.0), (r, -1, d.casing_r)))
    g = np.minimum(g, box_sd((s, 0.0, d.length), (q, d.casing_r * 0.8, d.casing_r + d.coil_below), (x, -d.coil_halfwidth, d.coil_halfwidth)))
    g = np.minimum(g, box_sd((s, -d.motor_len, 0.0), (r, -1, d.motor_r)))
    return g


def post_gap(p, post):
    r = np.hypot(p[:, 0] - post.x, p[:, 1] - post.y)
    return box_sd((r, -1, post.r), (p[:, 2], post.z, post.z + post.h))


POSTS = (NOZZLES, WASH, INFRARED)


def gaps(cup, x, y, z, tilt, deg, parts=None):
    """smallest gap of each moving part to each obstacle, metres"""
    c, pd, tl = parts or (cup_points(cup), paddle_points(cup), tool_points())
    out = {}
    for nm, pts in (("cup", turn(c, tilt)), ("paddles", turn(pd, tilt)), ("tool", tl)):
        w = pts + np.array([x, y, z])
        out[f"{nm}-cook head"] = head_gap(w, deg).min()
        for po in POSTS:
            out[f"{nm}-{po.name}"] = post_gap(w, po).min()
    return out


def worst(rows):
    k = min(rows, key=lambda r: min(r[1].values()))
    nm = min(k[1], key=k[1].get)
    return k[1][nm], nm, k[0]


def travel(cup, y, z, deg, tilt=0.0, x_from=-0.32):
    parts = (cup_points(cup), paddle_points(cup), tool_points())
    return worst([(round(x * 1000), gaps(cup, x, y, z, tilt, deg, parts)) for x in np.arange(x_from, 0.0005, 0.005)])


def lower(cup, y, z0, z1, deg):
    parts = (cup_points(cup), paddle_points(cup), tool_points())
    return worst([(round(z * 1000), gaps(cup, 0, y, z, 0, deg, parts)) for z in np.linspace(z0, z1, 12)])


def tipping(cup, y, z, deg, t1):
    parts = (cup_points(cup), paddle_points(cup), tool_points())
    return worst([(float(t), gaps(cup, 0, y, z, t, deg, parts)) for t in np.arange(0, t1 + 0.1, 2.5)])


def stream_margin(x, y, deg, bundle=0.018, d=D):
    """vertical sauce stream at (x, y): distance from the edge of the drum mouth, m. Centre of the bundle and its worst tube."""
    ym, sb = d.mouth(deg)[0], np.sin(np.radians(deg))
    m = lambda a, b: d.r - np.hypot(a, (b - ym) / sb)
    an = np.linspace(0, 2 * np.pi, 48)
    return float(m(x, y)), float(m(x + bundle * np.cos(an), y + bundle * np.sin(an)).min())


def aimed_margin(x, y, z, deg, lean, d=D):
    """spray that leaves (x, y, z) leaning `lean` deg to the back and inwards to the drum axis plane: margin at the drum mouth"""
    a, m = d.axis(deg), d.mouth(deg)
    v = np.array([-np.sign(x) * np.sin(np.radians(8)), np.sin(np.radians(lean)), -np.cos(np.radians(lean))])
    t = ((m[0] - y) * a[0] + (m[1] - z) * a[1]) / (v[1] * a[0] + v[2] * a[1])
    p = np.array([[x, y, z]]) + t * v
    s, r = d.local(p, deg)
    return float(d.r - r[0])


def report(name, v):
    g, what, where = v
    print(f"  {name:46s} {g*1000:6.1f} mm   {what} at {where}")
    return dict(gap_mm=round(float(g) * 1000, 1), between=what, at=where)


if __name__ == "__main__":
    m = machine(REVB)
    P, R = m["pour"], m["rack"]
    y, z, load = P["y"] / 1000, P["z"] / 1000, m["drum"]["load_deg"]
    zt = R["travel_z"] / 1000
    tmax = P["tilt_deg"]
    out = {"spec": {}, "travel_grid": {}, "final": {}}
    print(f"spec rev B: pour Y{P['y']} Z{P['z']} tilt {tmax}, travel Z {R['travel_z']}, drum +{load}")
    for cup in (KIT, FINISH):
        o = out["spec"][cup.name] = {}
        o["travel in X"] = report(f"{cup.name}: travel in X at Y{P['y']} Z{R['travel_z']}", travel(cup, y, zt, load))
        o["lowering"] = report(f"{cup.name}: lowering to Z{P['z']}", lower(cup, y, zt, z, load))
        o["tipping"] = report(f"{cup.name}: tipping 0..{tmax}", tipping(cup, y, z, load, tmax))
    print("travel in X, kit cup: smallest gap over Y and Z, drum at +60")
    for zz in (1.570, 1.585, 1.600):
        row = {}
        for yy in (0.200, 0.220, 0.240, 0.250, 0.260, 0.280, 0.300, 0.330, 0.360, 0.400):
            g, what, where = travel(KIT, yy, zz, load)
            row[f"Y{int(round(yy*1000))}"] = [round(float(g) * 1000, 1), what]
        out["travel_grid"][f"Z{int(round(zz*1000))}"] = row
        print("   Z", int(round(zz * 1000)), {k: f"{v[0]} ({v[1]})" for k, v in row.items()})
    # ------------------------------------------------ proposal
    from dataclasses import replace
    print("sauce stream inside the drum mouth, mm (centre / worst of the tubes in a 36 mm circle)")
    def swept():
        """every point the cup, paddles and tool pass through on the way in, down and while tipping (up to 165 deg), at nozzle height"""
        c, pd, tl = cup_points(KIT, 0.006), paddle_points(KIT), tool_points()[::3]
        pts = []
        for q in np.arange(-0.32, 0.001, 0.008):
            pts += [v + np.array([q, y, zt]) for v in (c, pd, tl)]
        for q in np.linspace(z, zt, 8):
            pts += [v + np.array([0, y, q]) for v in (c, pd, tl)]
        for q in np.arange(0, 166, 4.0):
            pts += [turn(v, q) + np.array([0, y, z]) for v in (c, pd)]
        p = np.vstack(pts)
        return p[(p[:, 2] > NOZZLES.z - 0.022) & (p[:, 0] > 0.03) & (p[:, 1] < 0.30)]

    sw = swept()
    best = None
    for xx in np.arange(0.090, 0.131, 0.002):
        for yy in np.arange(0.160, 0.226, 0.003):
            g = np.hypot(np.hypot(sw[:, 0] - xx, sw[:, 1] - yy) - NOZZLES.r, np.maximum(NOZZLES.z - sw[:, 2], 0)).min()
            worst_m = min(stream_margin(xx, yy, b)[1] for b in (25, 60))
            if g >= 0.022 and (best is None or worst_m > best[0]):
                best = (worst_m, xx, yy, g)
    for nm, xx, yy in (("spec", NOZZLES.x, NOZZLES.y), ("proposed", best[1], best[2])):
        mm = {b: [round(1000 * v, 1) for v in stream_margin(xx, yy, b)] for b in (20, 25, 30, 45, 60)}
        out["final"][f"sauce block {nm}"] = dict(X=round((xx + 1.320) * 1000), Y=round(yy * 1000), margins_mm=mm)
        print("  ", nm, "X", round((xx + 1.320) * 1000), "Y", round(yy * 1000), mm)
    globals()["NOZZLES"] = replace(NOZZLES, x=best[1], y=best[2])
    for wy, lean in ((0.170, 0), (0.130, 20), (0.120, 25)):
        W = replace(WASH, y=wy)
        globals()["POSTS"] = (NOZZLES, W, INFRARED)
        for zz in (1.570, 1.585):
            tr = travel(KIT, y, zz, load)
            tf = travel(FINISH, y, zz, load)
            lo, ti = lower(KIT, y, zz, z, load), tipping(KIT, y, z, load, 165)
            k = f"wash nozzle Y{wy*1000:.0f} leaning {lean} deg, travel Z{zz*1000:.0f}"
            row = dict(travel_kit=[round(float(tr[0]) * 1000, 1), tr[1]], travel_finish=[round(float(tf[0]) * 1000, 1), tf[1]], lowering=[round(float(lo[0]) * 1000, 1), lo[1]], tipping=[round(float(ti[0]) * 1000, 1), ti[1]],
                       spray_margin_mm={b: round(1000 * aimed_margin(W.x, wy, W.z, b, lean), 1) for b in (25, 60)})
            out["final"][k] = row
            print("  ", k, row)
    with open(os.path.join(HERE, "results", "a0_clearance.json"), "w") as f:
        json.dump(out, f, indent=1)
