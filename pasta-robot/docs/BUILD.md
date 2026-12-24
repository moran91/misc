# Building it, step by step

Never skip a stage. Each one ends with a test that decides whether to spend the next amount.

## Before spending anything
1. Send the questions in `QUOTES.md` to the drum maker and to the two makers of ready-made machines.
   If a ready-made one does the job at a good price with a CE certificate and service, buy it.
2. Weigh one real portion of each: fettuccine, ravioli, gnocchi, macaroni. Time each in boiling water.
   Put the numbers in `morano/machine.toml` under `[pasta]`.
3. Weigh your teaspoon of salt, paprika, spice and pesto. Put them under `[grams]`.
4. Fill in the amounts the recipes lack (marked `?` in `morano/recipes.toml`): mushrooms, bolognese
   meat, cheddar slices, chestnuts in the gnocchi rosa.
5. Cook alfredo once with 25% salt water instead of salt, and once with paprika steeped in oil. If it
   tastes wrong, stop here and tell me: the dosing has to change.

## Stage 1: bench test, about 6,200 ILS
One topping feeder, one sauce pump, one small pump, the scale and the computer, on a table.

| Test | Pass | If it fails |
|---|---|---|
| Parmesan, mozzarella, cheddar, mushrooms, tomato, meat, chestnut: 30 doses each at fridge temperature | 27 of 30 within 10% or 2 g, no more than 1 jam in 100 | Other spiral, a stirrer in the hopper, or that topping stays by hand |
| Same again after 3 hours in the hopper | The same | Smaller hopper fills |
| Cream, tomato, pesto: 20 doses each | Within 5% | Wider tube, slower speed |
| Spice paste, 5 g and 20 g | Within 0.5 g, no clogging by onion bits | Blend it finer |
| Brine 2.4 g, truffle oil 0.6 g | Within 0.2 g | Smaller tube |
| Rinse and take apart one feeder | Clean in under 5 minutes, nothing left in corners | Redesign before making seven |

Do not order stage 2 until this passes. Most robot kitchens fail at exactly this step.

## Stage 2: pantry and lane A, about 39,800 ILS plus steel and trades
1. **Drum and boiler first.** Order one drum cooker once the four answers are in writing. Cook all ten dishes in it
   by hand: heat-up time, tossing, pouring at -30 degrees, rinsing after cheese.
2. **Measure what arrived.** Boiler, drum and fridges are drawn from sellers' pages. Correct the 3D
   model before the steel is cut. Their mounts are slotted for that reason.
3. **Steel frame.** Level on its feet, check both diagonals (within 2 mm), bolt to the wall or floor.
4. **Heavy parts, bottom up.** Fridge, boiler, drum, then the bowl drawer and the shuttle rail.
5. **Basket arm.** Fit the two hard stops before the motor. Turn it by hand through the full swing:
   at least 8 mm clear of everything, and it must never touch. In the 3D model the closest places are the drum
   mouth and the boiler rim (14 mm) and the boiler floor (15 mm). Leave 5 mm of slack in the chain.
6. **Pasta carousel** and gate, then the seven feeders, the pumps and the tubes. No tube may dip below
   its own tank and rise again: it could not drain.
7. **Electrician and plumber** connect power, water, drain, steam fan.
8. **Wire the signals** as in the table below. Then commissioning.

## Stage 3: lane B, about 17,400 ILS plus steel
Only after lane A has cooked for at least a month. Same parts, same order.

## Wiring
- **Three separate data cables** (RS485, twisted pair with shield, 120 ohm at both ends): motion, dosing,
  sensors. Which device sits on which one, and its number, is in `morano/wiring.toml`.
- **The safety chain does not go through the computer.** Emergency stops and door switches go to the
  safety relay on two wires each. The safety relay switches two contactors in series. Those carry motor
  power, induction, boiler heating and the main water valve.
- **The lid of the pasta wheel** has its own safety switch. One contact cuts that motor's power, the other tells
  the computer.
- **The watchdog relay sits in the same chain.** The computer sends it a pulse on every round. Mode WD,
  2 seconds: no pulse, no power.
- The computer only *reads* the safety chain, to know why it stopped.
- 24 V: motors on one supply, computer side and sensors on the other, each branch with its own fuse.
- Every steel part, table and hood in reach on the same earth bond.

## Commissioning, in this order
1. **Cold and empty, one device at a time.** Compare its registers with the manual, correct
   `morano/wiring.toml`, set `checked = true`. The program will not start before all are done.
2. **Safety chain.** Press each stop and open each door while something moves. Everything must stop and
   stay stopped until someone presses reset. Pull the USB cable: power must drop within 2 seconds.
3. **Motion at 10% speed, no food.** First set each drive's homing: a motor forgets where it is when its power
   is cut, so it must find its start switch again. The shuttle's switch sits on the pantry (x = +300) with a
   long flag, so that it knows which way to go. Press the emergency stop in ten different positions and check
   that everything finds itself again without touching. Limit the basket motor's current to 45%: it is
   stronger than its gearbox. Then full speed, 200 cycles of each axis. The basket must tip in under 2.2 seconds
   but dip into the water slowly.
4. **Water only.** Boiler, pumps, rinse, drawer. Look for leaks and for water near the cabinet.
5. **Dosing.** Repeat the bench-test table with all channels.
6. **Food nobody eats.** Each dish 5 times. Probe thermometer: 75 C or more in the middle.
7. **Tasting.** You against the machine, blind, each dish. Correct `machine.toml`, not the program.
8. **Quiet hours**, with staff beside it, for two weeks. Then a busy evening.

Record every test with date, result and signature.

## Daily and weekly
| When | What |
|---|---|
| Before opening | Fill hoppers and pans from the fridge, load the carousel, put in two frozen cold plates, change the boiler water, check fridge temperatures on the screen |
| During service | Do what the screen asks: refill, reload, take the bowl. Swap the cold plates after about 3 hours |
| Closing | Empty and wash hoppers, spirals, cup and basket; flush all sauce tubes with hot water, then sanitiser, then rinse; clean the drum by hand |
| Weekly | Press each emergency stop, open each door while running; wipe the light sensors; clean steam channel and fan |
| Every 200 hours | New pump tubes |
