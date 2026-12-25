# Test log: what was simulated, what failed, what was changed

Computer models only. Nothing here was tested with real food or real metal. Stickiness, friction and heat-transfer numbers are guesses with wide
ranges; each test says which kitchen experiment would replace the guess. Random trials: "355 of 360" means 360 simulated tips with different random
position errors, friction and stickiness.

## Part 1. Rev B (cold pasta heated in the drum): the "before" result

| Test | Result | Verdict |
|---|---|---|
| Path of the cup | the cup would have hit the wash nozzle (overlap 10 mm) | FAIL, fixed in rev C |
| Tipping the cup | oiled pasta 355 of 360; pasta without oil 160 of 360; no shaking, knocking or vibration repaired that; cheese cup 11 of 24 (vibration 5 g at 50 Hz: 15 of 24) | FAIL without oil |
| Pour into the bowl | 0 of 16; the funnel caught half of the food, and the swinging coil box hit it | FAIL |
| Heating | demo recipes: only 27-60 % of portions had a safe core, ravioli and gnocchi 0 %. Safe recipes needed 380 s (penne) to 770 s (ravioli) | FAIL |
| Cold holding, open cups | core below 5 C for 54 min (median), cheese 17 min, top layer 3-9 min | FAIL |
| Pumps | tomato and spice starved in the long suction hoses | FAIL |
| Bowl wheel | 40 deg/s and 60 deg/s2 spill nothing (liquid rises 4 of 18 mm) | PASS |
| Orders | safe recipes: 5-7 dishes an hour, 95 % of guests served within 20 min only up to 1-2 orders an hour | FAIL |

Model checks that passed: slope at which a block starts to slide, free fall, energy only falls, heat conduction within 1 s of the exact solution, tube flow
against direct integration, queue against the textbook formula, no piece passes through a wall at the speeds that occur.
Errors I made and corrected: solver effort too low (sticky food behaved wrongly); a too narrow stickiness range for the drum wall (made the pour test easier,
put back); wrong explanation of the spice dose error.

## Part 2. Rev C (hot water bath, jug on a scale, half lids)

### 1. Dip in the hot water
Case: 3-5 C at the start, 8 l at 96 C, 3 kW, thermostat lets it drop 3 C, basket 5 mm holes, 20 % open. Seconds until the coldest 1 % of the pieces has a
75 C core, in 99 % of 400 simulated kitchens:

| Pasta | loose, hangs still | set to a clump, hangs still | clump, moved up and down | loose, holes in the bottom only |
|---|---|---|---|---|
| Penne 280 g | 32 | 80 | 54 | 119 |
| Ravioli 8 mm | 177 | 454 | 189 | 243 |
| Ravioli 12 mm | 348 | 606 | 322 | 424 |
| Ravioli 15 mm | 495 | 728 | 449 | 576 |
| Gnocchi 12 mm | 170 | 361 | 171 | 249 |
| Gnocchi 15 mm | 252 | 427 | 243 | 334 |

* The demo recipes (penne 60, ravioli 210, gnocchi 200 s) FAIL for clumped penne, for ravioli of 12 mm and for gnocchi of 15 mm.
* Holes in the walls are needed. With holes in the bottom only everything takes 60-90 s longer.
* The water drops to 92-93 C with one basket, to 90-91 C with two at once (then 20-60 s below 92 C).
* A lump without water inside is never safe: 20 mm across needs 170 s, 30 mm 380 s.
* A ravioli that swims with its top dry needs about 1160 s. It must be held under water.

### 2. Drum with sauce and extras only
Drum just washed (45-65 C), sauce 5-10 C, 2000 random kitchens. Power = electric power of the cooker, 78-88 % reaches the wall.
* Sauce at 90 C after 115-145 s (median) at 3500 W, 135-170 s at 2900 W; slowest 5 % of kitchens 165-205 s and 200-240 s. Most of the heat goes into the
  drum itself (its heat capacity is assumed, 1.8-4.2 kJ/K).
* Demo recipes FAIL for extras: with 10 s (tomatoes) and 30 s (meat sauce) hold only 88 % and 95 % of kitchens have every 8 mm piece at 75 C in the core when
  mixing ends. 60 s (tomatoes) and 70 s (meat sauce) reach 99 %.
* Meat sauce in lumps of 12 mm needs 240 s hold, 20 mm 470 s: it must go into the pan loose.
* Then hot pasta (83-89 C) and cold cheese go in with the heat OFF: lowest mix temperature 80-83 C in the coldest 5 % of kitchens, sensor 84-86 C or more at the
  end, about 80-82 C in the bowl. PASS against 78 C; no mixing power needed.

### 3. Funnel and pour
Random pours of penne with sauce lumps. A pour passes only if 98 % of the pasta is in the bowl, NOTHING lies outside and nothing hangs in the funnel.

| Round | Change | Passed | What went wrong |
|---|---|---|---|
| 0 | spec rev C, drum turns at 18 rpm while it tips | 0 of 16 | food is thrown 125 mm further to the front and 65 mm further to the side, 36 g lost |
| 1 | drum stands still while it tips, then 20 rpm for 8 s | 3 of 16 | pieces fly over the bowl through the 105 mm gap under the funnel |
| 2 | half tube behind the bowl / full tube 160 mm | 9 / 8 of 16 | sauce lumps run up the low rear wall and over it |
| 3 | rear edge bent inwards 35 mm, full tube | 22 of 24; without tube 0 of 24, half tube 15 of 24 | |
| 4 | the same with 40 NEW random draws, 14 s turning | 23 of 40 | round 3 was partly luck. Lumps are thrown when the drum starts to turn too early; pieces lie on the bent edge |
| 5 | rear wall leans forward over the outlet, front edge up to Z 1030, 3 s pause before turning | 18 of 24 (round 4 funnel on the same draws: 11 of 24) | single lumps between tube and bowl; 2-5 pieces stay on a very sticky drum wall |
| 6 | tube 5 mm above the bowl, full contact model, 44 new draws | penne 14 of 20, ravioli 8 of 12, gnocchi 11 of 12 | 8 trials lost 2-8 g of sauce lumps; 6 penne trials left pasta on the drum wall |
| 7 | drum also stops for 3 s at -12 deg | penne 12 of 16, ravioli 7 of 12 | no better |
| 8 | flat ring of 230 mm on the tube; then also turning to and fro | 15 of 24 and 15 of 24 | no better. My guess that lumps leave between tube and bowl was wrong |
| 9 | outlet, tube, bowl and deck 60 mm lower, same draws as round 8 | 21 of 24 | one lump of 2 g; pasta on the drum wall |
| 10 | the same, 44 NEW draws | penne 17 of 20, ravioli 11 of 12, gnocchi 12 of 12 | one lump of 2 g; 3 penne trials with 7-64 g left on the drum wall |

**Result: rev C funnel at the drawn height FAILS (33 of 44). 60 mm lower it is much better (40 of 44 = 91 %), but still below the limit of 95 %.**

* **Where the misses lie (round 6).** I tracked the lost pieces. They slide down the front slope, shoot across the outlet and leave over the rear corners and
  sides of the funnel, because the rear wall is only 33 mm high. They pass the bowl rim height at X 1370..1486 and Y 317..473 (one at X 1873, Y 302).
  That is not next to the bowl but over the wheel: 6 of the 10 stored positions are INSIDE the bowl two stations further on (centre X 1392, Y 392), 1 inside the bowl after that.
* **A tray under the bowl deck does not catch them**, because they land on the wheel and in clean bowls first. For allergens this matters.
  The side depends on the turning direction of the drum in the model; with the other direction they would probably go to the other side (not run).
* **Raised rear corners** would need 40 mm or more. The swinging drum leaves room for less than 30 mm. So the outlet has to go down, or the cook head and the
  top of the funnel have to go up by 60 mm (same shape, not run separately).
* **Pasta that stays in the drum** (up to 123 g in round 6, 64 g in round 10) appears only when a touching point holds more than about 16 mN. No tray helps. The bowl scale has
  to find it: if the bowl is more than 2 % light, turn again, and call staff if it stays light.
* What this hangs on: the stickiness of the drum wall is a guess (2-30 mN per point). Sauce lumps are hard 2 g balls that roll and bounce more than real sauce,
  so the spills are probably overstated. I did not change the limit for that.

**Round 11: last check with your decisions.** Outlet, tube, bowl, deck and trough 60 mm lower, cook head unchanged. Cover plate 8 mm above the rims of the other bowls, edges turned up
15 mm. If more than 2 % of the pasta is still in the drum, it waits 3 s and turns again for 10 s at 20 rpm. 48 new draws per pour angle (penne 20, ravioli 14, gnocchi 14), the same draws for both.

| Pour angle | Strict passes | Passes if lumps on the cover are allowed | Lost food | Left in the drum after the second turn |
|---|---|---|---|---|
| -45 deg | 47 of 48 (penne 19, ravioli 14, gnocchi 14) | 47 of 48 | one trial: 2.0 g, fell in front of the funnel at X 1627, Y -143 | two trials: 3.7 and 104.5 g |
| -55 deg | 46 of 48 (penne 18, ravioli 14, gnocchi 14) | 46 of 48 | two trials: 3.7 g on the cover; 2.0 g at X 1356, Y 662 beside the cover, and in the same trial 5.7 g hanging on the drum lip | two trials: 14.9 and 108.3 g |

* **-55 deg does not help.** Same failures, same draws. There is no reason to ask the maker for it. The funnel fits both angles (gap to the drum 16 mm).
* **The second turn helps little.** It rescued no trial in these 48. I repeated the 6 penne draws that had failed before at this height: at -45 deg it rescued 1 of 6. With a very sticky wall 127 g
  became 105 g, 142 became 75, 93 became 71, 64 became 49. At -55 deg it was no better (123 to 67, 112 to 101, 86 to 49). So the software has to call staff after the second turn.
* **These 48 draws were kinder than average:** 15 % had a wall stickier than 16 mN, 23 % is expected. Ravioli and gnocchi use the same draws as penne, so this is less than 48 independent kitchens.
  Together with the 44 draws of round 10 (one of them rescued by the second turn) it is 88 of 92 = 96 %, true value 89-98 %. **So 95 % is reached on average but not proven.** Penne is the weak dish: 37 of 40.
* **The cover plate** caught one piece in 96 pours, because the lower funnel spills so rarely. Nothing fell into another bowl. Two pieces fell outside the plate: one towards the front, where the guard (Y about -45, not in the model) would stop it, one behind the wheel.
* **The plate needs two openings.** (1) A slot to the front at the pour point, X 1580..1780, because the tube hangs lower (5 mm above the rims) than the plate and moves 203 mm to the front with the trough.
  (2) An opening of 200 mm at the hand-off station X 1483, Y 213, because the bowl is lifted out there. Both openings were in the model.
* One run first had no result because of a mistake in my table code, not in the physics. I repeated it; it is the failed trial with 108.3 g.

### 4. Jug (short check, formulas)
* The stream passes the drum mouth 90 mm or more inside the edge at 20 to 120 deg/s tilt speed: no spill at any speed; use 40-60 deg/s so that it does not splash.
  It hits the drum wall at 2.6-2.9 m/s, deep inside.
* Left in the jug after 8 s tipped: cream 3-13 g (PASS against 20 g), tomato sauce 23-58 g (FAIL). The film stays the same from dish to dish, so the dose
  on average is right, but tomato colour gets into the next cream dish. Weigh the jug after tipping; allow 60 g for tomato, or keep a second jug.

### 5. Cold holding under the half lids
Cups in at 3 C, kitchen 29-31 C, 4 picks per dish, each opens one half for 12 s. "Core" = middle of the cup, limit 5 C, target 180 min.
* Without a fan: FAIL. At 10 dishes an hour the core of cheese stays cold for 27 min, ravioli 47, meat sauce 45, penne 80 min (worst 5 % of cases).
* A hot wet basket that goes back into its slot is the biggest single heat source: even with a fan the cheese is then over 5 C after 21 min. FAIL.
* Strong fan (6-12 W/m2K at the food) with cold air under the lids, hot baskets parked OUTSIDE the rack, counter air 0-1 C (not 1-2 C):

| Core at or below 5 C after 180 min | 5 dishes/h | 10 dishes/h | 15 dishes/h |
|---|---|---|---|
| Penne | 100 % | 100 % | 99.8 % |
| Ravioli | 100 % | 98 % | 90 % |
| Meat sauce | 99.8 % | 93 % | 74 % |
| Cheese | 100 % | 98 % | 91 % |

* The top 10 mm is worse: at 10 dishes an hour only 77-93 % of cases stay below 5 C for 180 min. So 180 min is NOT proven above 5 dishes an hour. 60 min holds
  (core, 99-100 %) up to 10 dishes an hour. My first run of the meat sauce was numerically unstable (step too long); it was repeated.

**Rule the software can count** (`rc_rule.py`, 600 cases per point). A cup may be used up to 180 min and at most N openings of ITS half lid, 12 s each. The core must be at 5 C or
below in 99 % of cases at every pace from 4 to 30 openings an hour. New here: weaker air flow, from a hand calculation for two 80 mm fans on a 50 cm2 duct (45-90 m3/h, air gets
0.2-1.0 K warmer on its way). These numbers replace the table above, which assumed a stronger air flow. One N is not enough:

| Cup | N, counter air 0-1 C | N, counter air 1-2 C | Top 10 mm also cold at that N (0-1 C) | N if the top must hold too (0-1 C) |
|---|---|---|---|---|
| Penne | 50 | 28 | 15 % of cases | 2 |
| Ravioli | 22 | 6 | 49 % | 4 |
| Meat sauce | 10 | 6 | 100 % | 10 |
| Cheese | 12 | 4 | 46 % | 2 |

* The top 10 mm does NOT hold, except for the meat sauce. At 10 dishes an hour each half opens about 20 times an hour: cheese is used up after 36 min, meat sauce after 30 min.
* So the lids are the weak point of the cold side. Fewer and shorter openings help most. An air flow test with a smoke stick and a logger in a cup is needed before the number is trusted.

### 6. Pumps, dosing by weight
Suction hose 0.4 m, 1.1 m to the nozzle, wall 2.4 mm or more. PASS with inner diameters: cream 7.9, tomato 12.7, thinned spice 7.9, salt water 3.2 mm.
Tomato at 9.5 mm starves in 10 % of cases: FAIL. Dose error (99 %): cream 0.5, tomato 0.8, spice 0.6, salt water 0.4 g, all inside the tolerance.
"Last 15 g slow" for every liquid costs 40-88 s per jug, because spice and salt water then run slowly almost all the time. Slow part of 10/10/3/2 g: 25-57 s, same error.

### 6b. Hot wet pasta out of the basket (short check, 8 trials per point)
10 and 20 mN per touching point: 48 of 48 pass. 40 mN: penne 7 of 8, ravioli 8 of 8, gnocchi 6 of 8. Passing depends on the stickiness of hot wet pasta, which is a guess.
Eight trials cannot prove 95 %.

### 7. Orders
Safe dip, heat and hold times, one drum, loader trips from machine.yaml, tilt of the cooker 10 deg/s (unknown).
* 9.0 dishes an hour with two wash cycles, 9.8 with one; 11.1 with one wash cycle, tomatoes in the basket and cheese tipped in before the pasta.
* One dish alone: 5 min 45 s (cream) to 8 min 20 s (ravioli 12 mm).
* Waiting (median / slowest 5 %): 5 orders an hour 8 / 22 min; 8 an hour 16 / 52 min. FAIL for 8 orders an hour or more.
* Bottleneck is the drum (98 % busy); the loader is busy 39 % of the time. One bath place instead of two costs only 0.3 dishes an hour.

## Final table

| Test | First design (rev B) | Rev C | Limit | Result |
|---|---|---|---|---|
| Core of the pasta at 75 C | 27-60 % of cases; ravioli, gnocchi 0 % | 99 % with the new dip times; demo recipes fail | 99 % | PASS with new times and strokes |
| Extras of 8 mm at 75 C | not tested separately | 99 % with 60 s (tomatoes), 70 s (meat sauce); 88 % and 95 % with the demo recipe | 99 % | PASS with new times |
| Dish leaves the drum hot | - | 79.6 C or more in 99 % | 78 C | PASS |
| Tipping cup or basket | oiled 355 of 360, not oiled 160 of 360 | 48 of 48 up to 20 mN; 21 of 24 at 40 mN | 95 % | short check only |
| Pour, drawn height | 0 of 16 | 33 of 44; 8 with spills | 95 %, nothing outside | FAIL |
| Pour, all 60 mm lower | - | 40 of 44 | 95 %, nothing outside | FAIL, close |
| The same with cover plate and second turn | - | 47 of 48 new draws; all draws 88 of 92 | 95 %, nothing outside | 95 % reached, not proven (89-98 %) |
| Core of cups at 5 C | open cups 54 min | 180 min only up to N openings, see section 5 | 99 % | PASS only with N per cup |
| Top 10 mm at 5 C | - | 15-49 % at those N, meat sauce 100 % | 99 % | FAIL |
| Dose error (99 %) | tomato and spice starved | 0.4-0.8 g | 1-5 g | PASS |
| Left in the jug | - | cream 4-13 g, tomato 29-58 g | 20 g | cream PASS, tomato FAIL |
| Dishes per hour | 5-7 | 9.0; 9.8 with one wash cycle | no limit given | 8 orders an hour: slowest 5 % wait 52 min |

## Values that should change

| File, key | Now | New | Why |
|---|---|---|---|
| recipes, penne `dip_s` | 60 | 90 | clumps |
| recipes, ravioli `dip_s` | 210 | 350 (12 mm), 190 (8 mm) | core 75 C; needs up-and-down strokes |
| recipes, gnocchi `dip_s` | 200 | 255 (15 mm), 175 (12 mm) | the same |
| recipes, `dip_max_s` | 180 / 420 / 360 | 180 / 420 / 330 | at most about 2 min of extra cooking; to be tasted |
| recipes, `sauce_hold_s` tomatoes, meat sauce | 10, 30 | 60, 70 | 8 mm pieces reach 75 C |
| recipes, power while mixing | - | 0 | hot enough without |
| machine, `slow_below_g` | 15 for all | cream 10, tomato 10, spice 3, brine 2 | 13-31 s faster per jug, same error |
| machine, `residue_ok_jug_g` | 20 | 60 for tomato | film in the jug |
| machine, `g_per_rev` | 3.0 / 7.0 / 3.0 / 0.6 | 3.8 / 10 / 3.9 / 0.96 | larger hoses 7.9 / 12.7 / 7.9 / 3.2 mm |
| machine, new: max openings per cup | - | penne 50, ravioli 22, meat sauce 10, cheese 12 | section 5, counter air 0-1 C |
| machine, pour | turns while tipping | 0 rpm while tipping to -45 deg, 3 s pause, 20 rpm for 10 s | food was thrown |
| machine, new: second turn | - | 3 s wait, 10 s at 20 rpm if the bowl is more than 2 % light; still light: call staff | pasta on the drum wall |
| machine, `drum.pour_deg` | -45 | -45 | -55 gives no gain |
| machine, `wash.cycles` | 2 | 1 only if the drum is proven clean | saves about 40 s; cleaning was not simulated |
| spec, funnel | see spec | see section 3 and `pictures/rc_funnel.png` | pour tests |

**Funnel for the drawing** (outlet centre X 1680, Y 245)

| Part | Drawn height | 60 mm lower (recommended) |
|---|---|---|
| Inlet, side edges | X 1510 and X 1850 | the same |
| Front edge | Y 30, Z 1030 | the same |
| Rear edge (wall leans to the front) | Y 295, Z 888 | the same |
| Outlet, round | 150 mm, Z 855 | 150 mm, Z 795 |
| Tube on the trough slide, inside diameter | 160 mm, Z 852 to 755 | 160 mm, Z 792 to 695 |
| Bowl rim / deck | Z 750 / 680 | Z 690 / 620 |
| Trough zone | Z 765..855 | Z 705..795 |
| Gap to the swinging drum | 13 mm | 16 mm |

## What a kitchen test has to settle

1. Probe in ravioli, gnocchi and a penne clump in 96 C water. Settles the dip times.
2. Pour a real dish from a non-stick pan at 45 deg through a cardboard funnel onto paper. Settles spills and pasta that sticks.
3. Weigh the basket after tipping hot wet pasta. Settles the basket.
4. Logger in a cup of cheese, ravioli and meat sauce, core and top, with the real lids and fans. Settles N.
5. Time until 300 g of sauce is at 90 C in the real cooker, and its tilt speed. Settles dishes per hour.
6. Weigh the jug after tomato sauce. Taste pasta after `dip_s` and after `dip_max_s`.
