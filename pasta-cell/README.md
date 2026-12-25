# Pasta Cell

Design, control software and computer tests for a machine that turns chilled, cooked pasta and sauces into a hot dish in a bowl:
a hot-water bath heats the pasta, pumps weigh the sauces into a jug, an induction drum cooks and mixes, a three-axis loader moves the cups.

**Nothing has been built yet.** Everything here was tested on the computer only. Before anybody uses such a machine, a licensed electrician, a
machine-safety engineer, a machine builder and a food-safety adviser have to check it. The recipes in `config/recipes.demo.yaml` are made-up examples.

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
| `config/` | `machine.yaml` positions, speeds, limits; `recipes.demo.yaml` example recipes; `control.yaml` times and tolerances; `messages.yaml` screen texts; `devices/` register maps of the bought modules |
| `pasta_cell/` | control software, and in `pasta_cell/sim/` a simulated machine: every bought device answers on a virtual serial line, as the real one would |
| `tests/` | tests of the software, with injected faults and an independent watcher that checks the rules in `docs/spec.md` |
| `sim_physics/` | tests of the process: heating, tipping, pouring, pumping, cold holding, orders per hour |
| `docs/` | specification, build guide, reasons for the design, fault table, letter to the cooker maker |
| `tools/` | small helpers, such as the wiring drawing |

## Run it

SOFTWARE_COMMANDS

The physics tests have their own instructions in `sim_physics/README.md`.
