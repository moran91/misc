# Test log: what failed, what was changed

Everything here was tested on a **simulated machine**: a program that behaves like the boiler, drum,
pumps, augers, scale and motors. No part has been bought and no food has been cooked. The simulator
checks the controller from outside: it notes every spill, crash, cold dish and burnt pan by itself,
whatever the controller believes.

| # | What went wrong | What was changed | Result |
|---|---|---|---|
| 1 | All 10 dishes failed with "no empty bowl" | Fault in the test itself: the bowl counted as full after the first drop | 10 of 10 dishes served |
| 2 | Sauce boiled at 96 C and the cheese went into a boiling pan | Sauce is held at 86 C while tossing, heat goes off before the cheese | Dishes come out at 88 to 95 C |
| 3 | Busy evening: 27 of 95 orders never came out, because one pasta type ran out | The screen now says what to load and when; carousel lid switch added | Every order served |
| 4 | One lane's fault crashed the whole program | A lane can stop without touching the rest | The other lane goes on cooking |
| 5 | Basket and shuttle waited for each other for ever | The basket asks for the space over the drum only once the sauce is in | No deadlock since |
| 6 | Pasta up to 30% overcooked when the sauce was late | The machine learns how long sauces take and starts the pasta later | See the table below |
| 7 | A stuck food thermometer let a bolognese out at 42 C | A thermometer that reads hot with cold sauce in the pan now stops the lane | Caught in the test |
| 8 | A dead scale kept adding cheese | A reading that never moves stops the lane | Caught in the test |
| 9 | A sauce tank ran dry unnoticed | Sensor on each of the 7 tubes | The dish waits for the refill |
| 10 | 1 in 10 guests waited over 16 minutes at 25 orders an hour | Toppings for the next dish are weighed while the drum is rinsed | 9 in 10 wait under 7 to 11 minutes |
| 11 | Pasta overcooked in the water while waiting | The basket now waits at 35 degrees, out of the water | No soft pasta in 16 evenings |
| 12 | "Reset" could be pressed on a healthy lane | Refused while cooking | |
| 13 | Slow waiters: only 35 of 138 dishes came out | No new pasta while a finished dish waits; a dish that got soft is thrown away and cooked again | 138 of 138, none of them soft |
| 14 | With real cable delays, up to 29% too much truffle oil and 19% too much spice paste. Earlier tests missed it because they checked the amount asked for, not the amount pumped | Pumps slow down near the end; the test now measures what left the tank | Pumps within 3%, toppings within about 1 to 2 g |
| 15 | The input module could not see a pasta portion fall (too fast) | Changed on the order list to a module that counts pulses | Needs checking on the real part |
| 16 | Motors forget where they are when an emergency stop cuts their power. Nothing in the program found the positions again, and the simulator had hidden that | Simulated motors now forget too; after every stop they look for their start position slowly, basket first | Works from any position |
| 17 | Releasing the emergency stop restarted a broken shuttle by itself | It stays off until someone presses reset | |
| 18 | A stuck lid switch let the pasta wheel turn with its lid open | The switch now cuts that motor's power directly, without the computer | |
| 19 | A dirty light sensor put two portions into one basket | After two "unseen" portions the lane stops; a doubtful dish is marked CHECK IT | No double portion served without a warning |
| 20 | "Reset" pressed while the emergency stop was being released left a lane silent for ever | Refused during a stop; a lane whose program has died now says so | |
| 21 | Both drum thermometers stuck together: drum at over 230 C | A reading that never changes while heating stops the lane | No overheating since |
| 22 | One stuck bowl sensor and a missing bowl: food on the drawer | Two sensors must agree before pouring, and must notice the food afterwards | No spill since |
| 23 | The 3D model's pasta test: a slow flip threw half the pasta beside the drum | A guide plate; the basket tips in 1.4 s, and a slow tip stops the lane | 48 of 48 loose pieces land |
| 24 | The 3D model's pouring test: with the drum standing still, up to half the pasta stayed inside | The drum turns at 20 rpm while it pours | 47 of 48 pieces come out |
| 25 | The topping cup became smaller in the 3D model: 180 g of cheddar would heap over the rim | Big toppings now come in two trips | Nothing over the rim |
| 26 | Sauce rose to 96 C, a full boil, just before the cheese went in | The drum wall cools down as the food gets close to 86 C; the pasta leaves the water by its own cooking time | Peaks at 87 to 90 C, all pasta within 8% of perfect in normal evenings |

## Latest results

123 automatic checks, all passing: `./run_tests.sh`

| Simulated evening of 3 hours | Dishes an hour | 9 in 10 wait under |
|---|---|---|
| One lane, 15 orders an hour | 14 to 16 | 11 to 13 min |
| One lane, more orders than it can cook | **18 to 19** (its limit) | 25 to 33 min |
| Two lanes, 25 orders an hour | 26 to 29 | 7 to 9 min |
| Two lanes, more orders than they can cook | **35 to 36** (their limit) | 26 to 36 min |

16 evenings with two lanes at 25 orders an hour: 1,212 dishes, all served, none overcooked,
undercooked or scorched, no crash and no spill.

## Bad nights

`python3 tests/chaos.py 150`: 150 simulated evenings of 90 minutes, each with about 23 random faults on top
of each other: stuck motors, frozen sensors, emergency stops, open lids, borrowed bowls, empty tanks, jammed
toppings, low water. One person repairs what breaks a minute after the screen says so.

| Faults | Orders | Came out | Spills, crashes, overheating | Bad dishes served without a warning | Pasta portions wasted |
|---|---|---|---|---|---|
| 3,406 | 4,593 | 4,593 | 0 | 0 | 34 |

The same test found numbers 16 to 22 in the list above.

## How wrong can the assumptions be?

One lane, 12 orders an hour, four evenings for each line (`python3 tests/what_if.py`).

| What if | dishes served | bad dishes served | thrown away, cooked again | toppings added by hand | lane stops | spills or crashes | wait, 9 in 10 under |
|---|---|---|---|---|---|---|---|
| as designed | 138 of 138 | 0 | 0 | 0 | 0 | 0 | 12.2 min |
| heat reaches the food 40% slower | 138 of 138 | 0 | 0 | 0 | 0 | 0 | 13.5 min |
| heat reaches the food 60% slower | 138 of 138 | 0 | 0 | 0 | 0 | 0 | 15.9 min |
| toppings jam 10x more often | 138 of 138 | 0 | 0 | 2 | 0 | 0 | 12.4 min |
| toppings jam 50x more often | 138 of 138 | 0 | 0 | 50 | 0 | 0 | 12.7 min |
| augers feed at half speed | 138 of 138 | 0 | 0 | 0 | 0 | 0 | 13.0 min |
| augers feed at a quarter speed | 138 of 138 | 0 | 0 | 52 | 0 | 0 | 20.9 min |
| pumps give 10% too little | 138 of 138 | 0 | 0 | 0 | 0 | 0 | 12.1 min |
| staff take 2 min to collect a dish | 138 of 138 | 0 | 8 | 0 | 0 | 0 | 23.5 min |
| staff take 5 min to refill anything | 138 of 138 | 0 | 0 | 0 | 0 | 0 | 12.2 min |

"Bad" means overcooked, undercooked or scorched. When a topping jams, the dish still comes out and the
screen tells staff what to add by hand.

## What a simulation cannot tell you

- Whether wet mozzarella, cream-coated mushrooms or crumbled meat really run through a spiral.
- Whether the drum comes clean with a rinse between dishes, above all after cheese.
- Whether pasta falls out of the basket without sticking.
- How it tastes with brine in place of salt and paprika oil in place of paprika.
- Whether the parts on the order list speak the registers in `morano/wiring.toml`. Those numbers are
  typical values. The program refuses to start until each one has been checked against its manual.

The bench test in `BUILD.md` is there to answer these first, for about a tenth of the money.
