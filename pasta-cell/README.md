# Pasta Cell

Design, control software and computer tests for a machine that turns chilled, cooked pasta and sauces into a hot dish in a bowl:
a hot-water bath heats the pasta, pumps weigh the sauces into a jug, an induction drum cooks and mixes, a three-axis loader moves the cups.

**Nothing has been built yet.** Everything here was tested on the computer only. Before anybody uses such a machine, a licensed electrician, a
machine-safety engineer, a machine builder and a food-safety adviser have to check it. The recipes in `config/recipes.demo.yaml` and `config/recipes.demo12.yaml` are made up.

## Where to start

| You are | Read |
|---|---|
| Owner | `docs/build-guide.md` sections 1 to 3 and 7, `docs/arm-or-machine.md` |
| Machine builder | `docs/spec.md`, `docs/mechanical-concept.md`, the 3D model |
| Electrician, safety engineer | `docs/build-guide.md` sections 4 and 6, `docs/img/wiring-overview.svg` |
| Food-safety adviser | `docs/build-guide.md` section 5 |
| Programmer | this file, `pasta_cell/`, `tests/`, `docs/fault-table.md` |

## Folders

| Folder | What is in it |
|---|---|
| `config/` | `machine.yaml` positions, speeds, limits; `recipes.demo.yaml` example recipes, `recipes.demo12.yaml` a longer menu for the long runs; `control.yaml` times and tolerances; `messages.yaml` screen texts; `devices/` register maps of the bought modules |
| `pasta_cell/` | control software, and in `pasta_cell/sim/` a simulated machine: every bought device answers on a virtual serial line, as the real one would |
| `tests/` | tests of the software, with injected faults and an independent watcher that checks the rules in `docs/spec.md` |
| `sim_physics/` | tests of the process: heating, tipping, pouring, pumping, cold holding, orders per hour |
| `docs/` | specification, build guide, reasons for the design, fault table, letter to the cooker maker |
| `tools/` | small helpers, such as the wiring drawing |

## Run it

Python 3.11 or newer on Linux. All commands are given in this folder.

**Install**

```
python -m pip install -r requirements.txt
python -m pasta_cell check
```

**Run the simulated machine** (no hardware needed)

```
python -m pasta_cell sim --person
```

Open <http://127.0.0.1:8080/> for the touch screen and <http://127.0.0.1:8080/hands> to open the window, take bowls, open the door, press the red button,
press the lens air button, read and reset the limit relay, or break something. `--person` adds a simulated helper who takes the bowls and loads cups; leave it out to do everything yourself.
`--speed 1` is real time, the default is 5 times faster. Your own recipes: `python -m pasta_cell --recipes FILE check`, then
`python -m pasta_cell --recipes FILE sim --person` (the option stands before `check` or `sim`). The file has the shape of `config/recipes.demo.yaml`.

**Run the tests**

```
python -m pytest -n 4                                                      # unit tests, all demo dishes, deliberate bugs
PASTA_FAST=1 python -m pasta_cell.sim.soak --runs 12 --dishes 25 --jobs 4  # 300 dishes in a random mix, menu of 12 dishes
PASTA_FAST=1 python -m pasta_cell.sim.matrix run --jobs 4                  # every fault at every stage (hours)
python -m pasta_cell.sim.matrix table                                      # writes docs/fault-table.md
PASTA_FAST=1 python -m pasta_cell.sim.chaos --runs 8 --dishes 25 --jobs 4  # random faults at random moments
PASTA_FAST=1 python tools/timeline.py                                      # cycle time, dishes per hour, out/timeline_*.json
PASTA_FAST=1 python tools/doses.py                                         # how exact the sauces are weighed on 40 machines
```

The long run takes the menu in `config/recipes.demo12.yaml`, or any other: `python -m pasta_cell.sim.soak --recipes FILE`, for example the six
dishes of `config/recipes.demo.yaml`, which everything else uses.
`PASTA_FAST=1` replaces the pseudo-terminals by socket pairs. One of the unit tests proves that a dish runs identically on both.
What was found and what is still open: `docs/software-test-log.md` and `docs/fault-table.md`.

**On the real machine**

`python -m pasta_cell run` refuses to start while a file in `config/devices/` says `verified: false`. All of them do: the register
numbers were written without the manuals. For each bought part: compare the map with its manual, try the part alone on the bench, then
set `verified: true`. `python -m pasta_cell probe` asks every device whether it is there; it writes nothing and moves nothing.
Serial ports, relay numbers, times and tolerances are in `config/control.yaml`, positions and food limits in `config/machine.yaml`.
The screen is served on port 8080 for the machine itself only. The interface for a till system (`web: till:` in `control.yaml`) is off;
it needs a key of at least 16 characters in the environment variable `PASTA_TILL_KEY`, and it can only place and read orders.

- **Teach positions:** Service, "Move by hand". Jog in small steps, read the position from the page, write it into `config/machine.yaml`,
  restart. All doors and the window stay closed: look through the panes. Nothing goes faster than 10 % of its normal speed, and the
  interlocks stay active. To measure inside: main switch off and padlocked.
- **Pumps** need no calibration by hand: the jug scale weighs every dose, and the software learns the grams per revolution from it. The
  jug scale itself must be checked with a known weight. `machine.yaml` only needs a starting value within about 25 %. Measure what each hose holds
  (`hose_g`, and `warm_hose_g` for the part outside the cold cabinet): after every dose the pump draws that part empty.
- **Sauce hoses** have to be rinsed at least every 240 minutes of use: page "Clean", "Clean the sauce hoses". Without it the machine takes no new orders.
- **Every morning**, before the first dish, the machine checks its two infrared sensors (about 5 minutes). Somebody presses the lens air button beside
  the limit relay for 5 seconds; the software sees by itself whether the heat is blocked, and asks for the reset if the relay needs one. Then 300 g of
  water boil in the drum: the food thermometer has to show 93 to 104 C, and the person confirms that the display of the limit relay does, too
  (`lens_check` in `control.yaml`; above about 600 m altitude the lower value has to be adjusted). The relay sits in its own small box with a clear
  door outside the control cabinet; the staff never open the cabinet.
- **Overheat test** (S4(a) in the build guide; commissioning, after changes, and at the interval the safety engineer sets): Service, "Overheat test
  (electrician only)". It is the only way to heat an empty drum. It needs the input `heater_on`, "No new dishes", a till that is logged out, everything
  closed and two confirmations, takes at most 240 s, and writes the time to the records. Afterwards the doors stay locked until the drum is below 60 C;
  in the simulation that takes 30 to 45 minutes.
- **The loader and people:** before a message sends somebody into the machine, the loader drives aside, and only then the doors are unlocked. If it
  cannot, the doors stay locked and the screen says: do not reach under the arm, call the technician. The technician secures the arm and unlocks the doors
  on the service page.
- **Loading cups:** the page "Cups" says which cup goes where, and which half to open. It asks only for cups that will be used in time: what the next order
  needs, and what is likely to be sold while it lasts (`fill_chance` in `control.yaml`; 0 fills every free place, which is hardly faster and throws away many more cups).
  While cups are missing, the sauce of the next dish is already weighed, and one order that has everything may go ahead. Press "Load cups" when the message
  "The next dish waits for cups" appears, not for single cups; the doors are unlocked when the drum is empty. The full jug on its scale must not be touched: after the
  loading it is weighed again, and 3 g more or less mean that the sauce is thrown away. Nothing may fall into it; less than 3 g is not noticed.
- **How long a cup may stay in the counter** (`rack` in `machine.yaml`): at most 180 minutes, and only while its lid has not been open for too long
  altogether. The seconds depend on the food (`cold_class` in the recipes), the minutes in the counter and the average temperature of the counter air. In air above
  2 C on average it is over after 15 minutes at the latest, and the screen says that no cups may be loaded. The numbers come from the calculated cold tests in `sim_physics/`; before the first guest they have to be measured with loggers in real cups.
- **After the repair of a scale** the technician presses "Scale repaired (technician only)" on the alarm page: the machine then takes a new zero.
- **Assumed values** that have to be measured on the real cooker (tilt speed, drum speed, heat stored in the wall, steam) are marked
  "assumed" in `config/control.yaml`.
- **Required wiring:** `heat_permit` in series with the coils of K1/K2, `motion_permit` in series with K3/K4/K5/K7, `flap_unlock` at the
  magnet of the window lock, and both contacts of its switch: `flap_locked` and `flap_closed`. If one of them is `null`, the program refuses to start.
- **Inputs that must be connected as well:** `safety_ok`, `door_closed`, `thermostat_ok`, `pump_door_closed`, `bath_high`. The inputs for the drum
  turning and for the current of the cooker may be missing for a test on the bench; then the program warns at the start, and without the
  current sensor there is no overheat test.
- **Relays without a timed-on function:** the software switches motors, heat and water on for 2 s at a time and renews that, so everything
  goes off when the program or a cable dies. A relay module without this function needs a hardware watchdog in the permit circuit.

The physics tests have their own instructions in `sim_physics/README.md`.
