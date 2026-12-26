# Physics tests for the pasta machine

These scripts test the shape and the process of the machine before metal is bought. All numbers for sizes and speeds come from
`config/machine.yaml` and `docs/spec.md`. The first design (rev B: cold pasta heated in the drum) is frozen in `revb/`, so its tests can
still be repeated. The files that start with `rc_` test the present design (rev C: hot water bath, jug on a scale, half lids).

* What we found, round by round: [`test-log.md`](test-log.md)
* Final numbers: [`results.json`](results.json) (made by `collect.py` from the files in `results/`)
* Pictures: `pictures/`

## Install

Python 3.13:

    pip install mujoco scipy matplotlib numba pyyaml pillow

Pictures of the 3D scenes also need the software renderer OSMesa (`apt install libosmesa6`).
Fillings of cups and drum are stored in a temporary folder. Set `SIM_CACHE=/some/folder` to choose where.

## Run the tests of the present design (rev C)

| Test | Command | Time on 4 cores | Writes to `results/` |
|---|---|---|---|
| 1. Dip in the hot water | `python3 rc_dip.py` | 10 min | `rc_dip.json` |
| 1b. Hot wet pasta out of the basket | `python3 rc_tip.py 8` | 6 min | `rc_tip.json` |
| 2. Drum with sauce and extras | `python3 rc_drum.py` | 3 min | `rc_drum.json` |
| 3. Funnel and pour | `python3 rc_pour.py` (or one stage: `landing`, `base`, `lip`, `hold`, `final`, `halt`, `collar`, `low`, `low_final`, `second_turn`, `second_turn_sticky`) | 1 h | `rc_pour.json` |
| 4. and 6. Jug, pumps, hoses, dose error | `python3 rc_pumps.py` | 2 min | `rc_pumps.json` |
| 5. Cold holding under the half lids | `python3 rc_lids.py` | 15 min | `rc_lids.json` |
| 5b. How many lid openings a cup may see | `python3 rc_rule.py` | 5 min | `rc_rule.json` |
| 7. Orders per hour | `python3 rc_queue.py` | 1 min | `rc_queue.json` |
| Pictures | `python3 rc_pictures.py` | seconds | `pictures/rc_*.png` |
| One summary file | `python3 collect.py` | seconds | `results.json` |

The times are rough. Other work on the same computer makes them longer.

## Run the tests of the first design (rev B)

| Test | Command | Time on 4 cores | Writes |
|---|---|---|---|
| Is the simulation itself right? | `python3 check_model.py quick`, `python3 check_model.py`, `python3 check_heat.py` | 1 min, 20 min, 1 min | `check_model.json`, `check_heat.json` |
| A0. Do the parts fit past each other? | `python3 a0_clearance.py` | 2 min | `a0_clearance.json` |
| A. Tipping the cup | `python3 a_campaign.py` (or one stage: `final`, `sticky`, `clump`, ...) | 2 h | `a_tip.json` |
| B. Tumbling | `python3 b_campaign.py` | 40 min | `b_tumble.json` |
| C. Pouring | `python3 c_campaign.py` (or one stage: `spec`, `sleeve`, `final`, ...) | 3 h | `c_pour.json` |
| C. Running sauce, film, splashes | `python3 c_sauce.py` | 1 min | `c_sauce.json` |
| D. Heating | `python3 d_recipes.py` | 10 min | `d_recipes.json` |
| E. Cold holding | `python3 e_cold.py` | 3 min | `e_cold.json` |
| F. Pumps and hoses | `python3 f_pumps.py` | 2 min | `f_pumps.json` |
| G. Bowl wheel | `python3 g_wheel.py` | 1 min | `g_wheel.json` |
| H. Orders per hour | `python3 h_queue.py` (after D) | 1 min | `h_queue.json` |
| Pictures | `python3 make_pictures.py` | 5 min | `pictures/` |
| One summary file | `python3 collect.py` | seconds | `results.json` |

One single trial with every setting changed by hand:

    python3 -c "import a_tip; print(a_tip.run_tip(dict(load='ravioli', dy=0.02, a_cup=0.05)))"
    python3 -c "import c_pour; print(c_pour.run_pour(dict(load='d_ravioli', pour_deg=-60)))"

## Files

* `geom.py`: sizes and positions. `granular.py`: food pieces, cup, drum, funnel as 3D bodies.
* `a_tip.py`, `b_tumble.py`, `c_pour.py`: one trial each. The `*_campaign.py` files run many random trials.
* `d_heat.py`: heat model. `d_recipes.py`: recipes and side cases.

## How a trial is judged

* **Tipping:** at least 98 % of the mass in the drum, nothing outside it, no piece touched the side arms or the nozzles, at most 8 g left in the cup.
* **Pouring:** at least 98 % of the pieces in the bowl, nothing outside it, no piece hanging in the funnel.
* A test passes if at least 95 % of the random trials pass. A run that crashes counts as failed.
* Random from trial to trial: friction, stickiness, how the food lies, position errors of +-10 mm, tilt error, drum speed.

## What the model is not

Food pieces are rigid bodies. Sauce is not a liquid here: thick sauce is shown as 2 g balls, thin sauce, film and splashes are separate estimates.
Friction and stickiness of cold cooked pasta are guesses, because we found no published values. `test-log.md` says which results hang on them and
which kitchen test settles each one.

## Example recipes

The amounts in `config/recipes.demo.yaml` and `revb/recipes.demo.yaml` are invented. They were changed on 26 December 2026, after the results
in `results/` and `test-log.md` had been calculated. The portions are up to 14 % smaller now, so a repeat gives slightly different numbers.
