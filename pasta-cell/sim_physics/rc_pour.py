"""Rev C, question 3: funnel shape and pour programme.  Same model as c_pour.py; every stage adds its table to results/rc_pour.json.

    python3 rc_pour.py landing        where the food falls when nothing is under the drum, for several drum speeds
    python3 rc_pour.py base design final ...
"""
from __future__ import annotations
import json, os, sys, time
import numpy as np
import c_pour as c
from c_campaign import FAST
from geom import HERE, Funnel

OUT = os.path.join(HERE, "results", "rc_pour.json")
PCT = (0.2, 5, 50, 95, 99.8)
DISHES = ("d_penne", "d_ravioli", "d_gnocchi", "d_dry", "d_big")


def shape(y=0.245, y_front=0.060, y_rear=0.345, front=0.985, rear=0.890, out=0.855, d=0.140, square=True, lx=0.300, lip=0.0, rear_lx=None, ear=0.0, ear_w=0.090):
    return dict(y=y, front=round(y - y_front, 4), back=round(y_rear - y, 4), top_z=front, rear_top_z=rear, out_z=out, out_d=d, lx=lx, square=square, lip=lip, rear_lx=rear_lx, ear=ear, ear_w=ear_w)


SPEC = shape()                       # rev C spec: inlet X +-150, Y 60..345, Z 985 in front and 890 at the back, outlet 140 x 140 at Y 245, Z 855


def save(stage, table, note):
    d = json.load(open(OUT)) if os.path.exists(OUT) else {}
    d[stage] = dict(note=note, cases=table)
    json.dump(d, open(OUT, "w"), indent=1)


def _land(a):
    tag, over = a
    try:
        r = c.landing(over)
        return tag, r["R"], r["masses"]
    except Exception as e:
        print("   landing run failed:", repr(e), flush=True)
        return tag, None, None


def stage_landing(n=8):
    from multiprocessing import Pool
    cases = {}
    for rpm in (0, 8, 18):
        for i in range(n):
            p = c.sample(200 + i)
            for k in ("dx", "dy", "bowl_dx", "bowl_dy"):
                p[k] = 0.0
            p.update(load=("d_penne", "d_ravioli", "d_gnocchi", "d_penne")[i % 4], rpm=float(rpm) * (1 if i % 8 < 4 else -1), hold=3.0, **FAST)
            cases.setdefault(f"drum turns at {rpm} rpm", []).append(p)
    jobs = [(k, p) for k, v in cases.items() for p in v]
    got = {k: [] for k in cases}
    t = {}
    with Pool(4) as pool:
        for tag, R, m in pool.imap_unordered(_land, jobs, chunksize=1):
            got[tag].append((R, m))
            if len(got[tag]) == n:
                ok = [(R, m) for R, m in got[tag] if R is not None]
                R = np.concatenate([R for R, _ in ok])
                w = np.concatenate([m for _, m in ok])
                row = {}
                for k, z in enumerate(c.PLANES):
                    g = ~np.isnan(R[:, k, 0])
                    def pc(v, ww):
                        o = np.argsort(v)
                        q = np.cumsum(ww[o]) / ww.sum() * 100
                        return [round(float(np.interp(p, q, v[o])) * 1000) for p in PCT]
                    row[f"Z{z*1000:.0f}"] = dict(Y_mm=pc(R[g, k, 1], w[g]), X_abs_mm=pc(np.abs(R[g, k, 0]), w[g]), fell_through_share=round(float(w[g].sum() / w.sum()), 3))
                row["drum_angle_when_food_leaves"] = [round(float(np.nanpercentile(R[:, 1, 2], p))) for p in PCT]
                t[tag] = row
                print(tag, json.dumps(row), flush=True)
                save("landing", t, f"mass percentiles {PCT} of all pieces and sauce balls, {n} pours each (penne, ravioli, gnocchi), nothing under the drum")


STOP_THEN_TURN = dict(rpm=0.0, rpm_after=20.0, hold=8.0)               # drum stands still while it tips, then turns
KEEP_TURNING = dict(rpm=18.0, rpm_after=18.0, hold=8.0)
ROUND = shape(d=0.150, square=False)


def stage_base(n=16):
    """the rev C spec as it is written, and one change at a time"""
    t = {}
    for nm, F, kw in (("spec funnel, drum keeps turning at 18 rpm while it tips", SPEC, KEEP_TURNING),
                      ("spec funnel, drum stands still while it tips, then 20 rpm for 8 s", SPEC, STOP_THEN_TURN),
                      ("spec funnel, still, then 20 rpm, curved plate behind the bowl (half tube 160 mm on the trough slide)", SPEC, dict(STOP_THEN_TURN, sleeve=0.160, sleeve_part="rear", sleeve_gap=0.008)),
                      ("round outlet 150 mm, still, then 20 rpm, full tube 160 mm on the trough slide", ROUND, dict(STOP_THEN_TURN, sleeve=0.160, sleeve_gap=0.008))):
        s, _ = c.campaign({nm: dict(load="d_penne", _funnel=F, **kw, **FAST)}, n)
        t.update(s)
        save("base", t, f"rev C funnel: inlet X +-150, Y 60..345, Z 985 in front, 890 at the back, outlet at Y 245 Z 855; bowl rim Z 750; {n} random pours of penne each")


TUBE = dict(sleeve=0.160, sleeve_gap=0.008)
LIP = shape(d=0.150, square=False, rear=0.884, lip=0.035)
WIDE = shape(d=0.150, square=False, rear=0.884, lip=0.035, lx=0.340, y_front=0.040)


def clearance(F):
    g, b = c.funnel_clearance(Funnel(**F))
    return dict(gap_to_swinging_cook_head_mm=float(g), at_drum_deg=float(b))


def stage_lip(n=24):
    """sauce lumps slide down the long front slope, shoot across the outlet and climb over the low rear edge: bend that edge inwards"""
    t = {}
    for nm, F, kw in (("round outlet, rear edge bent in 35 mm, full tube", LIP, TUBE), ("the same, inlet X +-170 and Y 40..345", WIDE, TUBE),
                      ("the same wide inlet, no tube", WIDE, {}), ("the same wide inlet, only the rear half of the tube", WIDE, dict(TUBE, sleeve_part="rear"))):
        s, _ = c.campaign({nm: dict(load="d_penne", _funnel=F, **STOP_THEN_TURN, **kw, **FAST)}, n)
        s[nm].update(clearance(F))
        t.update(s)
        save("lip", t, f"drum stands still while it tips, then 20 rpm for 8 s; {n} random pours of penne each")
    print({k: (v["passed"], v["gap_to_swinging_cook_head_mm"]) for k, v in t.items()})


PAUSE = dict(rpm=0.0, turn_delay=3.0, rpm_after=20.0, hold=13.0)        # still while tipping, 3 s pause, then 10 s at 20 rpm
LEAN = shape(d=0.150, square=False, y_front=0.030, front=1.030, y_rear=0.295, rear=0.888, lx=0.340, rear_lx=0.280)      # rear wall leans forward over the outlet: nothing to climb, nothing to lie on
LEAN_WIDE = dict(LEAN, rear_lx=0.340)
LONGER = dict(STOP_THEN_TURN, hold=14.0)


def stage_hold(n=40):
    t = {}
    for nm, F in (("inlet X +-150, Y 60..345", LIP), ("inlet X +-170, Y 40..345", WIDE)):
        s, _ = c.campaign({nm: dict(load="d_penne", _funnel=F, **LONGER, **TUBE, **FAST)}, n, first=100)
        t.update(s)
        save("hold", t, f"as before, but the drum turns 14 s after tipping; {n} new random pours of penne each")


FINAL = dict(_funnel=LEAN_WIDE, sleeve=0.160, sleeve_gap=0.005, **PAUSE)


def record_tracks():
    """where the lost pieces of stage "final" pass the height of the bowl rim, tracked once per lost piece (12 pieces, 10 positions stored); bowl centre X 1680, Y 245"""
    save("tracks", {}, "lost pieces of stage final, X and Y in mm at Z 710-745: 1454/317 1424/450 1457/463 1873/302 1415/338 1370/401 1423/453 1486/462 1473/377 1415/473. "
         "They leave over the rear corners and sides of the funnel at Z about 890. Wheel bowl two stations after the pour point: centre X 1392, Y 392, radius 92.")


def record_trace24():
    """24 of the 40 "hold" draws, repeated while looking for the places where food got out (see test-log.md)"""
    save("causes", {"inlet X +-170, Y 40..345, rear edge bent in, tube, turns 14 s at once": dict(trials=24, passed=11, spilled_trials=8, piece_stuck_in_funnel_trials=3, pasta_left_in_drum_trials=3),
                    "rear wall leans forward, front edge 1030, 3 s pause before the drum turns, tube 8 mm above the bowl": dict(trials=24, passed=18, spilled_trials=3, piece_stuck_in_funnel_trials=1, pasta_left_in_drum_trials=3)},
         "same 24 random draws for both; fast contact model")


def stage_final(n=(("d_penne", 20), ("d_ravioli", 12), ("d_gnocchi", 12)), stage="final", first=1000, prog=None, extra="", shape_=None):
    """full contact model, random draws that were not used for any decision"""
    t = {}
    for l, k in n:
        s, raw = c.campaign({l: dict(load=l, **{**FINAL, **(dict(_funnel=shape_) if shape_ else {}), **(prog or {})})}, k, first=first)
        rows = [dict(ok=r["ok"], lost_g=round(r["lost_g"], 1), pasta_left_in_drum_g=round(r["drum_solid_g"], 1), stuck_in_funnel_g=round(r["funnel_solid_g"], 1), wall_mN=round(p["a_drum"] * 1000, 1), funnel_mN=round(p["a_fun"] * 1000, 1), tilt_deg_s=round(p["tilt_dps"], 1)) for p, r in raw[l]]
        s[l]["single_trials"] = rows
        s[l].update(clearance(shape_ or LEAN_WIDE))
        t.update(s)
        save(stage, t, "funnel inlet X +-170, front edge Y 30 Z 1030, rear edge Y 295 Z 888, outlet 150 mm round at Y 245 Z 855; tube 160 mm inside from Z 852 to 5 mm above the bowl rim; drum still while tipping, 3 s pause, 10 s at 20 rpm" + extra)
        print(l, [r for r in rows if not r["ok"]], flush=True)


def stage_halt():
    """all failures of stage final with a wall below 17 mN had a tilt speed of 19-20 deg/s: stop once on the way, at -12 deg for 3 s"""
    stage_final((("d_penne", 16), ("d_ravioli", 12)), "final_with_stop", 2000, dict(halt_deg=-12.0, halt_s=3.0), "; the drum stops at -12 deg for 3 s on the way")


def stage_collar():
    """guess, proved WRONG by this stage: lost lumps leave between tube and bowl rim -> flat ring on the tube.  Second case: turn to and fro for pasta that sticks to the wall.  Neither helps"""
    stage_final((("d_penne", 24),), "collar", 3000, dict(collar=0.230), "; flat ring of 230 mm on the lower end of the tube")
    stage_final((("d_penne", 24),), "collar_to_and_fro", 3000, dict(collar=0.230, flip_s=1.0), "; flat ring of 230 mm; the drum turns to and fro, 1 s each way, reversed in 0.25 s")


LOW = dict(LEAN_WIDE, out_z=0.795)                                        # outlet 60 mm lower: the rear wall is 93 mm high instead of 33 mm


def stage_low():
    """tracks of the lost lumps (stage tracks) show: they slide across the funnel and leave over the rear corners, X +-100..175, Z 890.  A higher rear wall needs a lower outlet and a lower bowl"""
    stage_final((("d_penne", 24),), "outlet_and_bowl_60_mm_lower", 3000, dict(deck_drop=0.060), "; BUT outlet, tube, bowl and deck 60 mm lower (outlet Z 795, bowl rim Z 690); same draws as stage collar", LOW)


def stage_low_final():
    stage_final((("d_penne", 20), ("d_ravioli", 12), ("d_gnocchi", 12)), "outlet_and_bowl_60_mm_lower_new_draws", 4000, dict(deck_drop=0.060), "; BUT outlet, tube, bowl and deck 60 mm lower (outlet Z 795, bowl rim Z 690)", LOW)


def stage_second_turn(degs=(-45.0, -55.0)):
    """outlet and bowl 60 mm lower, cover plate over the other bowls, second turn of 10 s if more than 2 % of the pasta is still in the drum; pour angle -45 or -55 deg, same draws"""
    t = json.load(open(OUT)).get("second_turn", {}).get("cases", {}) if os.path.exists(OUT) else {}
    for deg in degs:
        for l, k in (("d_penne", 20), ("d_ravioli", 14), ("d_gnocchi", 14)):
            nm = f"{deg:.0f} deg, {l}"
            s, raw = c.campaign({nm: dict(load=l, **{**FINAL, "_funnel": LOW}, deck_drop=0.060, pour_deg=deg, cover_up=0.008, second_turn=10.0)}, k, first=5000)
            R = lambda v: round(float(v), 1)
            crashed = [dict(ok=False, ok_cover=False, error=r["error"], wall_mN=R(p["a_drum"] * 1000), tilt_deg_s=R(p["tilt_dps"])) for p, r in raw[nm] if "error" in r]     # counts as failed
            for j, (p, r) in enumerate([q for q in raw[nm] if "error" in q[1]]):
                _, _, h = c._job((0, {**p, "dt": 0.001}))         # the same draw with half the time step
                crashed[j]["half_time_step"] = {k_: h.get(k_) for k_ in ("ok", "ok_cover", "error", "lost_g", "cover_g", "drum_solid_after_first_g", "drum_solid_g", "funnel_solid_g")}
            raw[nm] = [q for q in raw[nm] if "error" not in q[1]]
            s[nm]["passed_cover"] = sum(r["ok_cover"] for _, r in raw[nm])
            s[nm]["single_trials"] = [dict(ok=r["ok"], ok_cover=r["ok_cover"], lost_g=R(r["lost_g"]), on_cover_g=R(r["cover_g"]), handoff_bowl_g=R(r["handoff_bowl_g"]), beside_g=R(r["beside_g"]), beside_where=r["beside_where"],
                                           drum_after_first_turn_g=None if np.isnan(r["drum_solid_after_first_g"]) else R(r["drum_solid_after_first_g"]), drum_end_g=R(r["drum_solid_g"]), stuck_in_funnel_g=R(r["funnel_solid_g"]),
                                           wall_mN=R(p["a_drum"] * 1000), tilt_deg_s=R(p["tilt_dps"])) for p, r in raw[nm]] + crashed
            g, b = c.funnel_clearance(Funnel(**LOW), degs=np.arange(deg, 61, 1.0))
            s[nm].update(gap_to_swinging_cook_head_mm=float(g), at_drum_deg=float(b))
            t.update(s)
            save("second_turn", t, stage_second_turn.__doc__)


def stage_second_turn_sticky():
    """does the second turn help at all?  the 6 penne draws that left pasta in the drum in the two stages "60 mm lower", repeated with the second turn at -45 and -55 deg (chosen draws: no pass rate!)"""
    seeds = [k for f, n in ((3000, 24), (4000, 20)) for k in range(f, f + n) if round(c.sample(k)["a_drum"] * 1000, 1) in (28.5, 28.9, 28.6, 26.6, 16.5, 22.6)]
    jobs = []
    for deg in (-45.0, -55.0):
        for k in seeds:
            p = c.sample(k)
            p.update(load="d_penne", **{a: b for a, b in FINAL.items() if a != "_funnel"}, funnel=LOW, pour_y=LOW["y"], deck_drop=0.060, pour_deg=deg, cover_up=0.008, second_turn=10.0)
            jobs.append((f"{deg:.0f} deg", p))
    from multiprocessing import Pool
    t = {"-45 deg": [], "-55 deg": []}
    with Pool(4) as pool:
        for tag, p, r in pool.imap_unordered(c._job, jobs, chunksize=1):
            t[tag].append(dict(wall_mN=round(p["a_drum"] * 1000, 1), ok=r["ok"], ok_cover=r["ok_cover"], drum_after_first_turn_g=round(r["drum_solid_after_first_g"], 1), drum_end_g=round(r["drum_solid_g"], 1), lost_g=round(r["lost_g"], 1), on_cover_g=round(r["cover_g"], 1)))
            print(tag, t[tag][-1], flush=True)
    save("second_turn_sticky_wall", {k: dict(trials_chosen=v) for k, v in t.items()}, stage_second_turn_sticky.__doc__)


STAGES = dict(second_turn_55=lambda: stage_second_turn((-55.0,)), second_turn_sticky=stage_second_turn_sticky, second_turn=stage_second_turn, low=stage_low, low_final=stage_low_final, collar=stage_collar, landing=stage_landing, base=stage_base, lip=stage_lip, hold=stage_hold, final=stage_final, halt=stage_halt)
if __name__ == "__main__":
    for s in sys.argv[1:] or list(STAGES):
        t0 = time.time()
        print(f"--- {s}", flush=True)
        STAGES[s]()
        print(f"--- {s} done in {time.time()-t0:.0f} s", flush=True)
