"""Rev C, question 1: how long must a cold portion hang in the hot water until the coldest 1 % of the pieces is above 75 C?

    python3 rc_dip.py             writes results/rc_dip.json (a few minutes)

What is modelled
  bath     one water temperature, heater with a coarse thermostat, losses to the room, one or two baskets at the same moment
  basket   the water between the pieces in 6 layers.  Cold water is heavier: with holes in the sides and the bottom it runs out at the
           bottom and hot water follows through the sides (friction of the bed: Ergun, loss in the holes included).  With holes only in the
           bottom, cold water must leave and hot water must enter through the same holes, which is far slower.
  pieces   real temperature profile inside every piece, 300 pieces per kitchen, 400 kitchens
  loose    every piece by itself, part of its surface covered by neighbours
  clump    the whole portion set to one block: about a third less space for the water, and 40-90 % of the pieces glued to one or two
           neighbours.  They come apart after a random time.  THAT TIME IS A GUESS (20-200 s when the basket hangs still, 5-40 s when
           it is moved up and down in the water).
"""
from __future__ import annotations
import json, os
import numpy as np
from numba import njit, prange
from geom import HERE
import revc

RHO, CP = 1080.0, 3450.0
KIND = {        # nu 0 = flat, 1 = round; L half thickness, m (penne: wall of the tube, wet from both sides); void share of the bed loose / clump, grain size
    "penne": dict(nu=0, L=(0.0020, 0.0028), kg=0.280 / 75, void=(0.50, 0.60), clump=(0.32, 0.45), d=0.0077, portion=0.280, two=True, half_width=None),
    "ravioli 12 mm": dict(nu=0, L=(0.0057, 0.0063), kg=0.0167, void=(0.42, 0.55), clump=(0.28, 0.40), d=0.017, portion=0.200, two=False, half_width=0.021),
    "ravioli 15 mm": dict(nu=0, L=(0.0071, 0.0079), kg=0.0205, void=(0.42, 0.55), clump=(0.28, 0.40), d=0.020, portion=0.200, two=False, half_width=0.021),
    "ravioli 8 mm": dict(nu=0, L=(0.0038, 0.0042), kg=0.0115, void=(0.42, 0.55), clump=(0.28, 0.40), d=0.012, portion=0.200, two=False, half_width=0.021),
    "gnocchi 12 mm": dict(nu=1, L=(0.0057, 0.0063), kg=0.0030, void=(0.40, 0.50), clump=(0.27, 0.36), d=0.012, portion=0.250, two=False, half_width=0.0135),
    "gnocchi 15 mm": dict(nu=1, L=(0.0071, 0.0079), kg=0.0045, void=(0.40, 0.50), clump=(0.27, 0.36), d=0.015, portion=0.250, two=False, half_width=0.0140),
    "gnocchi 19 mm": dict(nu=1, L=(0.0090, 0.0100), kg=0.0070, void=(0.40, 0.50), clump=(0.27, 0.36), d=0.018, portion=0.250, two=False, half_width=0.0150),
}
NW = 6
ABED = 0.0128                    # m2, basket at half filling height


@njit(cache=True)
def rho_w(T):
    return 1000.0 * (1 - (T - 4.0) ** 2 * (T + 283.0) / (503570.0 * (T + 67.26)))


@njit(cache=True)
def step_piece(T, m, opened, nu, two, L, k, h, fb, Tw, dt):
    """one time step of one piece (or half a stack of m pieces).  Returns heat taken up, J per m2 of face, for the modelled part"""
    n = 8 * m
    dx = L / 8
    if m == 1 and nu == 1:                                     # round piece
        q = 0.0
        flux_in = 0.0
        for i in range(8):
            if i < 7:
                fo = k * (T[i + 1] - T[i]) / dx * (i + 1) / 8.0
            else:
                fo = (Tw - T[7]) / (1 / h + 0.5 * dx / k)
                q = fo
            vol = ((i + 1) ** 2 - i ** 2) / 64.0 * L / 2
            dT = dt * (fo - flux_in) / (RHO * CP * vol)
            flux_in = fo
            T[i] += dT
        return q * dt
    q = 0.0
    left = 0.0
    if two or (m == 2 and opened):                             # inner face is wet as well
        hh = h * fb if two else h
        left = (Tw - T[0]) / (1 / hh + 0.5 * dx / k)
        q += left
    fl = left                                                   # heat flowing into cell i from the left
    for i in range(n):
        if i == n - 1:
            fr = -(Tw - T[i]) / (1 / h + 0.5 * dx / k)          # to the right (negative = heat comes in)
            q -= fr
            nxt = fr
        elif m == 3 and opened and i == 7:                      # the joint between the middle and the outer piece is open: water on both sides
            fr = -(Tw - T[i]) / (1 / h + 0.5 * dx / k)
            q -= fr
            nxt = (Tw - T[i + 1]) / (1 / h + 0.5 * dx / k)
            q += nxt
        else:
            fr = k * (T[i] - T[i + 1]) / dx
            nxt = fr
        T[i] += dt * (fl - fr) / (RHO * CP * dx)
        fl = nxt
    return q * dt


@njit(cache=True, parallel=True)
def simulate(K, L, hf, lay, stack, topen, cl, nu, two, kg, dgr, side, dunk_q, dhole, openb, opens, hside, tdip, tair, tsauce, tmax, dt, nup):
    """K: kitchens x parameters.  Returns per kitchen: 0 time when the coldest 1 % passes 75 C, 1 lowest bath temperature, 2 time back within
    1 C of the start, 3 mean pasta temperature at the end, 4 best core temperature of the coldest 1 %, 5 share of pieces above 75, 6 seconds
    of bath below 92 C, 7 cooking minutes at 98 C of the average piece, 8 the same for the softest 5 %, 9 bath at the end"""
    nk, npc = L.shape
    OUT = np.zeros((nk, 10))
    nsec = int(tmax) + 1
    CUR = np.full((nk, nsec), np.nan)
    BAT = np.full((nk, nsec), np.nan)
    PUP = np.full((nk, nup), np.nan)
    for j in prange(nk):
        Tset, M, P, loss, portion, steel, T0, k, void, cex, qmix, nload, Tsauce, hsauce, hair, Tstart = K[j]
        T = np.full((npc, 24), T0)
        Lk = np.empty(npc)
        opened = np.zeros(npc, np.bool_)
        for p in range(npc):
            opened[p] = stack[j, p] == 1 and cl[j, p] <= 1.0
            Lk[p] = L[j, p] * (cl[j, p] if not opened[p] else 1.0)
        H = portion / RHO / (1 - void) / ABED
        Vw = H * ABED * void / NW
        Tw = np.full(NW, Tstart)
        Tb, Ts = Tstart, T0
        heating = True
        scale = portion / kg / npc
        t75, Tmin, trec, low = -1.0, Tb, -1.0, 0.0
        coremax = np.full(npc, -99.0)
        core = np.empty(npc)
        cookm = np.zeros(npc)
        for it in range(int(tmax / dt)):
            t = it * dt
            phase = 0 if t < tdip else 1 if t < tdip + tair else 2 if t < tdip + tair + tsauce else 3
            if phase == 3:
                break
            Q = np.zeros(NW)
            q, u = 0.0, 0.0
            if phase == 0:                                      # ---- water moving through the bed
                mean = Tw.mean()
                dr = 0.0
                for i in range(NW):
                    dr += (rho_w(Tw[i]) - rho_w(Tb)) * 9.81 * H / NW
                mu = 3.4e-4 * np.exp(0.013 * (85.0 - mean))
                if side:
                    hs = min(H, hside)
                    a = 150 * mu * (1 - void) ** 2 / (void ** 3 * dgr ** 2) * 0.6 * H
                    b = 1.75 * 965 * (1 - void) / (void ** 3 * dgr) * 0.6 * H + 0.5 * 965 * ((1 / (openb * 0.6)) ** 2 + (ABED / (0.46 * hs * opens * 0.6)) ** 2)
                    u = (-a + np.sqrt(a * a + 4 * b * max(dr, 0.0))) / (2 * b)
                    q = u * ABED
                else:
                    gp = 9.81 * max(rho_w(Tw[NW - 1]) - rho_w(Tb), 0.0) / 965.0
                    q = cex * openb * ABED / (0.7854 * dhole ** 2) * dhole ** 2.5 * np.sqrt(gp)
                    u = q / ABED
                q += dunk_q
            Re = max(u + dunk_q / ABED, 0.002) * dgr * 965 / 3.4e-4
            hbed = 0.67 / dgr * (2 + 1.1 * Re ** 0.6 * 1.29)
            for p in range(npc):
                if not opened[p] and t >= topen[j, p]:
                    opened[p] = True
                    Lk[p] = L[j, p]
                i = lay[j, p]
                if phase == 0:
                    Te, h = Tw[i], hbed * hf[j, p]
                elif phase == 1:                                # hanging in the air: the wet surface cools by evaporation
                    Te, h = 30.0, hair * hf[j, p]
                else:
                    Te, h = Tsauce, hsauce * hf[j, p]
                m = stack[j, p]
                e = step_piece(T[p], m, opened[p], nu, two, Lk[p], k, h, 0.7, Te, dt)
                part = 1.0 if m == 1 else 2.0 if m == 2 else 3.0              # modelled thickness in units of L
                if nu == 0:
                    e *= kg / (RHO * Lk[p] * part)
                else:
                    e *= kg / (RHO * Lk[p] / 2)
                Q[i] += e * scale
                c = T[p, 0]
                for q_ in range(1, 8 * m):
                    if T[p, q_] < c:
                        c = T[p, q_]
                core[p] = c
                if c > coremax[p]:
                    coremax[p] = c
                if it % 10 == 0:                                # cooking goes on in the hot part of the piece: minutes as if at 98 C, 10 times slower at 20 C less
                    s = 0.0
                    for q_ in range(8 * m):
                        s += 10 ** ((T[p, q_] - 98.0) / 20.0)
                    cookm[p] += s / (8 * m) * dt * 10 / 60
            if phase == 0:                                      # ---- water in the bed and in the bath
                CV = 965 * 4200.0
                nsub = 1 + int(dt * (2 * qmix + q) / Vw / 0.3)
                ds = dt / nsub
                give = 0.0
                for _ in range(nsub):
                    Tn = Tw.copy()
                    for i in range(NW):
                        if side:
                            inn = q * i / NW
                            Tn[i] += ds * (inn * (Tw[i - 1] if i else 0.0) + q / NW * Tb - q * (i + 1) / NW * Tw[i]) / Vw
                        else:
                            fl = 0.0
                            if i:
                                fl += qmix * (Tw[i - 1] - Tw[i])
                            if i < NW - 1:
                                fl += qmix * (Tw[i + 1] - Tw[i])
                            else:
                                fl += q * (Tb - Tw[i])
                            Tn[i] += ds * fl / Vw
                        Tn[i] -= Q[i] / nsub / (CV * Vw)
                    give += CV * q * (Tw[NW - 1] - Tb) * ds
                    Tw = Tn
                qs = 150.0 * (Tb - Ts)
                Ts += dt * qs / (steel * 500)
                if Tb < Tset - 1.0:
                    heating = True
                elif Tb > Tset:
                    heating = False
                Tb += (give * nload - qs * nload * dt + dt * ((P if heating else 0.0) - loss)) / (M * 4200)
                if Tb < Tmin:
                    Tmin = Tb
                if Tb < 92.0:
                    low += dt
                if trec < 0 and t > 5 and Tb > Tstart - 1.0:
                    trec = t
            if it % int(round(1.0 / dt)) == 0:
                srt = np.sort(core)
                c1 = srt[max(0, int(0.01 * npc) - 1)]
                CUR[j, int(round(t))] = c1
                BAT[j, int(round(t))] = Tb
                if t75 < 0 and c1 >= 75.0:
                    t75 = t
                if phase == 0 and tdip > 1e8 and t75 > 0 and t > t75 + 1:
                    break
        tm = 0.0
        w = 0.0
        for p in range(npc):
            s, wp = 0.0, 0.0
            for q_ in range(8 * stack[j, p]):
                f = 1.0 if nu == 0 else ((q_ + 1) ** 2 - q_ ** 2) / 8.0
                s += T[p, q_] * f
                wp += f
            tm += s
            w += wp
            if p < nup:
                PUP[j, p] = s / wp
        srt = np.sort(coremax)
        ck = np.sort(cookm)
        OUT[j] = np.array([t75, Tmin, trec, tm / w, srt[max(0, int(0.01 * npc) - 1)], (coremax >= 75).mean(), low, cookm.mean(), ck[int(0.95 * npc)], Tb])
    return OUT, CUR, BAT, PUP


def draw(kind, nk, seed=0, state="loose", moved=False, both=False, npc=300, bath=None, start_bath=None):
    b = dict(revc.BATH, **(bath or {}))
    kd = KIND[kind]
    r = np.random.default_rng(seed)
    U = lambda a, c, s=nk: r.uniform(a, c, s)
    LU = lambda a, c, s=nk: np.exp(r.uniform(np.log(a), np.log(c), s))
    Tset = np.full(nk, b["temp_c"])
    Tst = Tset - U(0, revc.ASSUMED["thermostat_low_k"]) if start_bath is None else np.full(nk, float(start_bath))
    k = U(0.42, 0.56)
    if kd["half_width"]:                                       # heat also enters through the short sides
        Lm = np.mean(kd["L"])
        k = k * (1 + 2 * (Lm / kd["half_width"]) ** 2 if kd["nu"] == 0 else 1 + 0.427 * (Lm / kd["half_width"]) ** 2)
    K = np.column_stack([Tset, np.full(nk, b["litres"] * 0.963) * U(0.9, 1.0), b["heater_w"] * U(0.9, 1.0), U(250, 700), np.full(nk, kd["portion"]), np.full(nk, revc.BASKET["steel_kg"]),
                         U(*revc.START_C), k, U(*kd["clump" if state in ("clump", "clump that stays") else "void"]), U(0.05, 0.10), U(5e-5, 3e-4), np.full(nk, 2.0 if both else 1.0), U(82, 90), LU(150, 700), LU(10, 40), Tst])
    s2 = (nk, npc)
    L = U(*kd["L"])[:, None] * r.normal(1.0, 0.05, s2).clip(0.85, 1.15)
    hf = LU(0.35, 1.2, s2)                                     # part of the surface is covered by neighbours
    lay = r.integers(0, NW, s2)
    stack, cl = np.ones(s2, np.int64), np.ones(s2)
    typical = LU(5, 40) if moved else LU(20, 200)              # GUESS: time until glued pieces come apart
    topen = typical[:, None] * LU(0.5, 2.0, s2)
    if state.startswith("clump"):
        share = U(0.4, 0.9)[:, None]
        glued = r.random(s2) < share
        if kd["nu"] == 0 and not kd["two"]:
            three = r.random(s2) < 0.3
            stack[glued] = 2
            stack[glued & three] = 3
        else:
            cl[glued] = r.uniform(1.3, 1.9, s2)[glued]
        if state == "clump that stays":
            topen[:] = 1e9
    elif state == "floats":                                    # some pieces swim with the top face out of the water: heated from one side only
        dry = r.random(s2) < U(0.1, 0.5)[:, None]
        cl[dry] = 2.0
        topen[:] = 1e9
    return K, L, hf, lay, stack, topen, cl


def run(kind, holes="bottom + walls", moved=False, state="loose", nk=400, seed=0, tdip=1e9, tair=0.0, tsauce=0.0, tmax=1200.0, dt=0.1, both=False, nup=0, **kw):
    bk, st = revc.BASKET, revc.ASSUMED["strokes"]
    kd = KIND[kind]
    a = draw(kind, nk, seed, state, moved=moved, both=both, **kw)
    dq = 2 * st["mm"] / 1000 * ABED / st["s"] * 0.4 if moved else 0.0          # m3/s that really changes places
    return simulate(*a, kd["nu"], kd["two"], kd["kg"], kd["d"], holes == "bottom + walls", dq, bk["hole_mm"] / 1000, bk["open_share"], bk["open_share"], bk["side_mm"] / 1000, tdip, tair, tsauce, tmax, dt, nup)


def times(O):
    t = np.where(O[:, 0] < 0, np.inf, O[:, 0])
    q = lambda p: (lambda x: None if np.isinf(x) else round(float(x)))(np.percentile(t, p, method="higher"))
    return dict(seconds_50_90_99_percent_of_kitchens=[q(50), q(90), q(99)], bath_lowest_c_5_50=[round(float(np.percentile(O[:, 1], p)), 1) for p in (5, 50)],
                seconds_below_92C_50_95=[round(float(np.percentile(O[:, 6], p))) for p in (50, 95)], mean_pasta_c_then=round(float(np.median(O[:, 3])), 1))


def checks():
    """slab and cylinder in 95 C water with a huge heat transfer against the exact series, and halving the step"""
    from scipy.special import j1, jn_zeros
    a = 0.49 / (RHO * CP)
    th = (95 - 75) / (95 - 3)
    out = {}
    for nm, nu, L in (("slab 12 mm", 0, 0.006), ("cylinder 19 mm", 1, 0.0095)):
        for dt in (0.1, 0.05):
            T = np.full(24, 3.0)
            t = 0.0
            while T[0] < 75:
                step_piece(T, 1, True, nu, False, L, 0.49, 1e6, 1.0, 95.0, dt)
                t += dt
            out[f"{nm}, step {dt} s"] = round(t, 1)
        f = np.linspace(0.02, 3, 60000)
        if nu == 0:
            s = sum(4 / np.pi * (-1) ** n / (2 * n + 1) * np.exp(-((2 * n + 1) * np.pi / 2) ** 2 * f) for n in range(8))
        else:
            z = jn_zeros(0, 12)
            s = sum(2 / (q * j1(q)) * np.exp(-q * q * f) for q in z)
        out[f"{nm}, exact"] = round(float(f[np.argmax(s < th)] * L * L / a), 1)
    O1 = run("penne", state="clump", nk=200, dt=0.1)[0][:, 0]
    O2 = run("penne", state="clump", nk=200, dt=0.05)[0][:, 0]
    out["whole model, half the step: change of the 99 % time, s"] = round(float(np.percentile(O2, 99) - np.percentile(O1, 99)), 1)
    return out


def solid_lump():
    """a lump with no water inside (ball), 4 C into 95 C water: seconds until its centre is at 75 C"""
    a = 0.49 / (RHO * CP)
    f = np.linspace(0.02, 1.5, 40000)
    s = sum(2 * (-1) ** (n + 1) * np.exp(-(n * np.pi) ** 2 * f) for n in range(1, 30))
    fo = f[np.argmax(s < 20 / 91)]
    return {f"{d} mm across": round(float(fo * (d / 2000) ** 2 / a)) for d in (15, 20, 30, 40, 60)}


if __name__ == "__main__":
    res = dict(case="pasta in at 3-5 C; 8 l, set to 96 C, 3 kW, thermostat lets it drop up to 3 C; basket with 5 mm holes, 20 % open; seconds in the water until the coldest 1 % of the pieces has a core of 75 C",
               checks=checks(), solid_lump_s=solid_lump())
    print(res["checks"], res["solid_lump_s"], flush=True)
    t = res["until_coldest_1_percent_is_75C"] = {}
    for kind in KIND:
        for state, moved in (("loose", False), ("clump", False), ("clump", True)):
            for holes in ("bottom + walls", "bottom only"):
                if holes == "bottom only" and moved and kind != "penne":
                    continue
                O = run(kind, holes, moved, state)[0]
                n = f"{kind}, {state}, holes {holes}, {'moved up and down' if moved else 'hangs still'}"
                t[n] = times(O)
                print(f"{n:72s} {t[n]}", flush=True)
    s = res["worst_cases"] = {}
    for n, kw in (("ravioli 12 mm that swim with the top dry", dict(kind="ravioli 12 mm", state="floats")), ("ravioli 12 mm, glued pairs never come apart", dict(kind="ravioli 12 mm", state="clump that stays")),
                  ("penne, glued pieces never come apart", dict(kind="penne", state="clump that stays")), ("penne clump, two baskets at the same moment", dict(kind="penne", state="clump", both=True)),
                  ("penne clump, water only 90 C at the start", dict(kind="penne", state="clump", start_bath=90)), ("penne clump, water only 92 C at the start", dict(kind="penne", state="clump", start_bath=92)),
                  ("ravioli 12 mm loose, water only 90 C at the start", dict(kind="ravioli 12 mm", state="loose", start_bath=90))):
        s[n] = times(run(**kw)[0])
        print(f"{n:72s} {s[n]}", flush=True)
    b = res["bath"] = {}
    for both in (False, True):
        for litres, w in ((8, 3000), (8, 2000), (12, 3000)):
            O, _, B, _ = run("penne", both=both, bath=dict(litres=float(litres), heater_w=float(w)), tdip=150.0, tmax=151.0)
            back = np.where(O[:, 2] < 0, 999, O[:, 2])
            b[f"{litres} l, {w} W, {'two penne portions at once' if both else 'one penne portion'}"] = dict(lowest_c_5_50=[round(float(np.percentile(O[:, 1], p)), 1) for p in (5, 50)], seconds_below_92C_50_95=[round(float(np.percentile(O[:, 6], p))) for p in (50, 95)],
                                                                                                back_within_1C_after_s_50_95=[round(float(np.percentile(back, p))) for p in (50, 95)])
    print(json.dumps(b, indent=1))
    json.dump(res, open(os.path.join(HERE, "results", "rc_dip.json"), "w"), indent=1)
