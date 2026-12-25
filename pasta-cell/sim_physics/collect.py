"""Builds results.json (final numbers per test) from the files in results/.   python3 collect.py"""
import json, os
from geom import HERE

R = lambda n: json.load(open(os.path.join(HERE, "results", n + ".json"))) if os.path.exists(os.path.join(HERE, "results", n + ".json")) else {}


def cases(stage, keys):
    return {k: {q: v[q] for q in keys if q in v} for k, v in stage.get("cases", {}).items()}


def main():
    A, B, C, D, E, F, G, H = (R(n) for n in ("a_tip", "b_tumble", "c_pour", "d_recipes", "e_cold", "f_pumps", "g_wheel", "h_queue"))
    a0, land, sauce, chk, chh = R("a0_clearance"), R("c_landing"), R("c_sauce"), R("check_model"), R("check_heat")
    KA = ("passed", "trials", "in_drum_mean", "cup_g_mean", "cup_g_p95", "spilled_trials", "hit_arm_trials", "errors")
    KC = ("passed", "trials", "solid_in_bowl_mean", "lost_g_mean", "lost_g_max", "spilled_trials", "solid_left_in_drum_trials", "drum_g_max", "piece_stuck_in_funnel_trials", "clearance_to_swinging_drum", "errors")
    KB = ("trials", "spilled", "mix_front_back", "mix_top_bottom", "t90_front_back_s", "t90_top_bottom_s", "turns_to_90", "front_reach_mm", "lift_deg", "force_p99", "force_p999", "errors")
    out = {
        "read_me": "Final numbers of the physics tests. Units in the names (g, s, mm, C = degrees Celsius). Food friction, stickiness and heat transfer are guessed ranges, see test-log.md.",
        "model_checks": {k: chk[k] for k in chk},
        "heat_model_checks": chh,
        "A0_clearance": a0.get("final", {}),
        "A_tipping": {k: dict(note=v["note"], cases=cases(v, KA)) for k, v in A.items()},
        "B_tumbling": {k: dict(note=v["note"], cases=cases(v, KB)) for k, v in B.items()},
        "C_pouring": {k: dict(note=v["note"], cases=cases(v, KC)) for k, v in C.items()},
        "C_where_the_food_falls": land, "C_sauce_estimates": sauce,
        "D_heating": dict(demo_recipes=D.get("demo_recipes"), safe_recipes={k: {**{q: v[q] for q in v if q != "check"}, **{q: v["check"][q] for q in ("core75_share", "core_p1", "time_total_s", "water_lost_g", "wall_max_c")}}
                                                                            for k, v in D.get("safe_recipes", {}).items()},
                          seconds_until_coldest_core_75C_for_50_90_99_percent={k: v["seconds"] for k, v in D.get("sides", {}).items() if isinstance(v, dict) and "seconds" in v},
                          sensor_error_share_safe=D.get("sides", {}).get("sensor_error"),
                          wall_limit={k: {q: v[q] for q in ("core75_share", "time_total_s", "wall_max_c", "scorch_index") if q in v} for k, v in D.get("sides", {}).get("wall_limit", {}).items()}),
        "E_cold_holding_minutes_below_5C_5_50_95_percent": {k: {q: v[q] for q in ("core_min_below_5C", "top10mm_min_below_5C", "core_ok5_at_120min") if q in v} for k, v in E.get("cases", {}).items()},
        "F_pumps": dict(spice_extras=F.get("spice_extras"), **{q: F[q] for q in ("recommended",) if q in F},
                        table={liq: {lay: [{q: r[q] for q in ("tube_id_mm", "pump_rpm", "starved_share", "dose_g", "dose_time_s", "dose_error_pct_95", "line_content_g")} for r in rows]
                                     for lay, rows in F[liq]["layouts"].items() if "stiff" in lay} for liq in ("cream", "tomato", "spice", "brine", "truffle_oil") if liq in F}),
        "G_wheel": {k: G[k] for k in ("slosh_hz", "config", "limits") if k in G},
        "H_orders_per_hour": H,
    }
    pour = R("rc_pour")
    for v in pour.values():                                      # single trials stay in results/
        for q in v.get("cases", {}).values():
            q.pop("single_trials", None)
    out = {"read_me": out.pop("read_me"), "revC": dict(dip=R("rc_dip"), basket_tipping=R("rc_tip"), drum=R("rc_drum"), pour=pour, pumps_and_jug=R("rc_pumps"), lids=R("rc_lids"), lid_opening_rule=R("rc_rule"), orders=R("rc_queue")), "revB_before": out}
    json.dump(out, open(os.path.join(HERE, "results.json"), "w"), indent=1)
    print("results.json:", os.path.getsize(os.path.join(HERE, "results.json")) // 1024, "kB")


if __name__ == "__main__":
    main()
