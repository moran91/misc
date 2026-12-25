# Building, wiring and starting the machine

This guide belongs to `spec.md` (rev C: positions and rules) and `mechanical-concept.md` (how the parts go together).
Everything so far exists only as a design and as computer tests. **Nothing has been built.** The limits below are what the
machine has to show on the real parts before the next stage is worth its money.

## 1. Who does what

| Person | Does |
|---|---|
| Owner | decides on dishes and layout, buys, makes the cup portions, runs the tasting tests |
| Technician (mechatronics) | assembles, sets up drives and sensors, runs the tests in section 6 |
| Machine shop | laser-cut and bent stainless parts, machined plates, holes in the pasta baskets |
| Licensed electrician | the circuits of cooker and water bath, residual-current protection, earthing, everything on 230 V |
| Plumber | hot-water tap with backflow protection, drain |
| Machine-safety engineer | written risk assessment, checks the stop circuit, signs off before staff use it |
| Food-safety adviser / health office | approves the way the portions are prepared, chilled and reheated, and the change of the kitchen layout |

## 2. Before buying anything

1. **Power.** Ask the electrician for two free circuits next to the place under the hood: single phase 32 A for the cooker (rated 5 kW, about 22 A)
   and single phase 16 A for the water bath (about 3 kW, 13 A), better on different phases.
2. **Hood.** Water bath and drum make steam and grease vapour. Both have to stand under an existing hood or get one (about 1.1 m wide area).
3. **Room.** 2.3 m wide, 1.0 m deep, 1.9 m high. The control cabinet is the last 0.27 m on the right; it can also hang on a wall close by, then 2.0 m are enough.
   1 m free in front, 35 to 50 cm free behind the cooker (maker's manual), a floor that carries about 600 kg on eight feet.
4. **Water.** A hot-water tap (not above 65 C) and a floor drain or sink within 3 m.
5. **Food rules.** See section 5. Ask about chilled and frozen cooked pasta before the first cup is filled.
6. **Cooker.** Written answers from the maker to `cooker-enquiry.md`. No electric tilt, no order.

## 3. Stages, with a stop after each one

Each stage only starts when the one before has passed.

### Stage 0: the cooker alone, everything by hand
Buy one cooker with electric tilt. Set it on a strong table under the hood, connected by the electrician. Use the pasta boiler or pot you already have.
By hand: chilled cooked pasta into boiling water in a basket, sauce into the drum, heat to 90 C, drain the pasta, tip it in, cheese, mix, pour into a bowl.

| Test | Pass if |
|---|---|
| 0.1 Ten portions each of a cream dish, a tomato dish and a filled pasta. Core temperature in three pieces, right in the bowl | every piece at 75 C or more |
| 0.2 Time from cold sauce in the washed drum to the bowl | less than 4 minutes |
| 0.3 What stays in the drum after pouring | less than 6 % of the dish (weigh the bowl) |
| 0.4 Taste, blind, against the pan version | at least 4 of 5 tasters cannot pick the machine version as worse |
| 0.5 Filled pasta | at most 1 piece in 12 torn |
| 0.6 Rinse with 2 x 0.7 l hot water, 8 s spin each, then a white cloth | no food pieces, no smell of the last dish. Try once with one rinse only: it would save about 35 s per dish |
| 0.7 Fill in the measuring sheet in `cooker-enquiry.md` | all values known, all clearances in `spec.md` still hold |

If 0.1 to 0.5 fail, stop here. The cooker can still be used by hand or sold. Nothing else has been bought.

### Stage 1: half automatic
Stand, funnel, wash trough, water bath, sauce pumps with the jug on its scale, control cabinet with stop button. A person moves the cups; the machine doses the
sauce, says when the pasta is done, heats, mixes, pours, rinses.

| Test | Pass if |
|---|---|
| 1.1 Stop button, thermostat, bath level (section 6, S1 to S4 and S11) | all pass |
| 1.2 Each pump, 20 doses into the jug, checked on a second scale | cream and tomato within 5 g, spice paste within 1.5 g, salt water within 1 g |
| 1.3 Bath: 10 baskets one after the other, every 4 minutes | water never below 92 C, coldest piece of each basket 75 C or more after the set time |
| 1.4 30 dishes in a row with water-based dummy food, then 30 real ones | no stop that needs a tool, every dish at 75 C or more, every bowl within 5 % of its target weight |
| 1.5 Drips | trough in place: 0 g in the bowl below during a rinse |

This stage already removes the standing-and-stirring work. If money or space is tight, it can stay like this.

### Stage 2: the loader
Frame, rails, mast, arm, cup tool, chilled counter with cup rack and the two half lids.

| Test | Pass if |
|---|---|
| 2.1 Frame | diagonals equal within 1 mm, rails parallel within 0.1 mm over the full length |
| 2.2 Arm sag with a 0.9 kg cup in front | less than 2 mm more than with an empty tool |
| 2.3 Pick and return, every slot, both bath places and the jug, 20 times each, empty, then with 650 g of rice | no miss, no touch of a neighbour cup |
| 2.4 Tip real portions: hot pasta from the basket, extras, sauce from the jug, cheese | less than 8 g of solids or 20 g of sauce left after at most 3 shakes, nothing beside the drum |
| 2.5 Lids | open and close 200 times, closed: no gap wider than 3 mm; loggers in the middle and in the top layer of a cup of cheese, meat sauce, ravioli and penne, 3 hours in the warm kitchen, lids opened as in a busy hour: note after how many openings each passes 5 C, and set the limits in `machine.yaml` below that |
| 2.6 Power cut with a full cup in the air | arm does not drop, cup stays in the tool |

### Stage 3: bowls, guards, service
Bowl wheel, window with hand sensor, guards, door switches, touch screen.

| Test | Pass if |
|---|---|
| 3.1 All of section 6 | all pass, signed by the safety engineer |
| 3.2 100 dishes in a row over several days with a person watching | no dish below 75 C handed out, no wrong dish, at most 2 stops, each solved in under 2 minutes |
| 3.3 Evening clean by two different people | under 35 minutes, white-cloth test passes |

Only then does it work without someone standing beside it. "Without someone beside it" still means: a trained person is in the kitchen.

## 4. Wiring

![Wiring overview: power, stop circuit and data lines](img/wiring-overview.svg)

This is an overview for planning. The licensed electrician draws the final circuit diagram.

### 4.1 Supplies

| Load | Feed | Rating | Notes |
|---|---|---|---|
| Cooker | own 230 V circuit | 5 kW, 22 A | 32 A breaker, 30 mA residual-current device of a type suited to power electronics (the electrician chooses), always earthed. The maker asks for a leakage breaker above 32 A |
| Water bath | own 230 V circuit | about 3 kW, 13 A | 16 A breaker, 30 mA, through contactor K6 |
| Chilled counter | own socket on another circuit | about 0.3 kW | never switched off by the stop circuit: food has to stay cold |
| Control cabinet | 230 V, 10 A, 30 mA | about 0.6 kW | feeds the two supplies below |
| 48 V DC, 480 W | in the cabinet | motors X, Y, Z, wheel | through contactors K3 and K4 |
| 24 V DC, 240 W | in the cabinet | controller, modules, pumps, trough, lids, valves, brake, lights, and the two small motors for cup tilt and grip | the tilt, grip, trough, lid and valve branch passes K5, the brake passes K3 and K4 (section 4.2). **Tilt and grip motors take 36 V at most. On 48 V they burn out.** The water meter takes 15 V at most and gets its own small converter |

### 4.2 Stop circuit (hardware, no software in it)

* Two red stop buttons (front right, rear left) and the switches of the three doors (loading, wet, cleaning), two contacts each, wired as two separate channels into one safety relay.
* Blue reset button outside the guard, where the whole machine can be seen. Closing a door never restarts anything by itself.
* The safety relay switches five contactors: **K1 and K2 in series** for the cooker's 230 V, **K3 and K4 in series** for the 48 V motor supply,
  **K5** for the 24 V branch of tilt, grip, trough, lids and water valves. Each contactor for direct current uses its three poles in series.
  One closed (feedback) contact of each goes in series into the reset loop, so a stuck contactor prevents the next start.
  The safety engineer decides whether the 24 V branch needs a second contactor as well.
* **Water bath:** contactor K6 switches its 230 V. The coil of K6 is fed from the K5 branch and runs through the level switch in the bath: no water or stop pressed, no heat.
  The bath's own thermostat and overheat cut-out stay in use.
* 230 V and extra-low voltage never share a contactor.
* The four sauce pumps keep their 24 V after a stop: their rollers are enclosed and the software stops them. If the safety engineer wants them off as well, put them behind K5.
* **Overheat cut-out at the drum** (own sensor, reset by hand only) opens K1. The bought one cuts at about 234 C; the software already stops at 190 C, and non-stick coatings start to break down at about 260 C.
  The drum turns, so the sensor can only sit on the fixed housing: ask the cooker maker for the place, and test it (S4).
* **Vertical axis brake:** needs current to open. The current passes the software's relay AND one closing contact each of K3 and K4. So the brake closes
  whenever the lift motor has no power, whatever the software or K5 does. A protection diode sits across the brake coil.
* **Wash water valve** (closed without current): its coil current runs through the "trough at wash" switch and K5.
* **Light grid at the bowl window** (160 mm high): its own safety relay cuts 48 V of the wheel drive and 24 V of the trough drive while a hand is in the window.
* **Door switches with lock:** the software unlocks them only when everything stands still. They need an emergency release with a key.

What the software may do on top of that: stop earlier, more gently, and tell people why. What it can never do: override any of these.

### 4.3 Data lines

* Three RS485 pairs from an isolated 4-port converter: A motion, B pumps and switches, C sensors. Addresses are in `spec.md` section 5.
* Shielded twisted pair, device to device in one line (no star), 120 ohm at both ends, common 0 V carried along, shield earthed at the cabinet.
* The bought modules arrive set to 9600 baud. All devices on one line must be set to the same speed. If one pump drive only knows 9600 baud, set the whole line to 9600 in `config/machine.yaml`.
* Weighing cell cables: shielded, away from motor cables, at least 200 mm away from the cooker's coil. Check the weight reading with full heat on.

### 4.4 Connecting the cooker

The machine needs six functions of the cooker: tilt up, tilt down, drum run, drum speed, heat on, heat power.
Best: the maker supplies them as terminals (dry contacts and 0-10 V). Otherwise a technician adds relays in parallel to the buttons and an
isolated signal converter in place of each knob. This ends the maker's warranty on the control box, so ask first.
The tilt angle is always measured by our own inclinometer, never guessed from time.

### 4.5 Connecting the water bath

Nothing inside the bought cooker is changed. Its plug goes into a socket behind K6. Its thermostat stays at 96 C (or a little higher; the software reads its own probe).
The drain tap stays open into a hose that rises to an open overflow pipe at the wanted water level, then runs to the drain. So the bath cannot overflow, and every small shot of fresh water
pushes starchy water out. For the evening, the hose is laid flat and the bath empties.
The level switch and the probe hang in from above on the grid plate.

### 4.6 Earthing

Every metal part a person can touch (frame, rack, funnel, trough, arm, counter, cooker, bath, shelf) gets its own earth strap to one bar. The electrician measures each.

## 5. Food

Temperatures and times below follow the Israeli rules for restaurants as far as they could be read in search extracts of the official texts
(regulations for eating places 1983, numbers 50 and 51, and the uniform specification for licence item 4.2). **The full texts could not be opened from here, and
they were updated in 2026: have your food-safety adviser confirm them.**

| Step | Limit used by the machine |
|---|---|
| Cooked pasta, cooling | 20 C or less after 1 hour, 5 C or less after 2 hours |
| Cups in the fridge and in the counter | 5 C or less, measured in a dummy cup; above that all open cups are refused |
| Time of a cup in the counter | at most 180 minutes under working lids, and only for a counted number of lid openings (cheese 12, meat sauce 10, ravioli and gnocchi 22, penne 50; fewer if the counter air is above 1 C); 40 minutes from the moment a lid stays open |
| Pasta | full time in water of at least 92 C, so the inside is well above 75 C |
| Sauce and extras | 90 C in the drum, extras in pieces of 8 mm or smaller |
| Serving | surface of every dish 78 C or more, measured in the drum before pouring |
| Finished bowl waiting | hand over at once; after 15 minutes the machine tells staff to throw it away (hot food must stay at 65 C or more) |
| Jug | a clean one at least every 2 hours |
| Reheating | once only. A heated dish never goes back into a cup |

**Same-day pasta is the simplest way.** The official text calls food made 24 hours or more before serving "prepared ahead" and puts chilled and frozen
ready-to-eat food under special conditions (blast chilling, trained staff, 0 to 3 C, separate fridge for thawing). One version allows it only for certain types of business.
So plan on cooking the pasta in the morning for the same day. The water bath can also cook raw fresh or frozen filled pasta from the start, with a longer time in the recipe;
if you want to work that way, or with frozen portions, ask the health office first.

**Filling the baskets.** Boil the pasta one to two minutes shorter than for the pan. Rinse with cold drinking water, drain well, a few drops of oil. Weigh into the basket, lid on, date and time on the label,
into the fridge. The hot water loosens it again, so clumps are no problem. Small pieces that would fall through the holes (basil, spices) do not belong in the basket.

**Pump liquids.** Cream, tomato sauce and spice paste have to run through a 1 mm sieve first. The spice paste is mixed 1:1 with cream, because stiff paste hardly flows; the recipe file already
counts that. Cream and tomato stand in clear food-grade plastic containers, because the "nearly empty" sensor looks through the wall. Containers and pumps stand in the counter's cabinet at 5 C.
Only the last 30 cm of the hoses are outside; the pumps draw them empty after every dose.

**Allergens.** One drum and one water bath cook everything. A hot rinse is not an allergen clean. Dishes from the machine can always contain traces of gluten, milk, egg and nuts; dishes for allergic guests are made elsewhere.
Meat never goes into the water bath, only into the drum.

**Raw meat, raw fish and raw eggs never go into the machine.** Only cooked or ready-to-eat ingredients.

### Cleaning

| When | What |
|---|---|
| After every dish | machine rinses the drum with hot water by itself |
| Every 2 hours and before a longer pause | clean jug; look into the drum; if a film is left, start "extra wash"; skim the bath |
| End of day | empty the bath and wipe it. Take out: stirring blades, funnel, trough, sauce nozzles and platform, grid plate, cup rack and its tray, paddles, bowl wheel, drip tray: dishwasher. Wipe the lids and the drum (soft sponge, no metal), wipe the guards. Pump program "clean lines": warm water, cleaner, water, until clear |
| Never | hose down the cooker's casing, the bath's electric head or the control cabinet (the maker allows water only on the drum) |
| Weekly | descale the bath, grease on rails (food-grade), belts, hose check, thermostat test, weigh a 500 g test weight on all three scales |
| Every 3 months or 150 hours of pumping | new pump hoses (150 hours is what the pump maker states) |

## 6. Tests of the protections (repeat after every change, and every month)

| No. | Do | Pass if |
|---|---|---|
| S1 | press each stop button during fast movement, during heating, while a cup is tipped | everything still within 0.5 s, heat off, arm does not sink more than 3 mm, no cup falls |
| S2 | open each door during movement (use the service key if it is locked) | as S1; closing the door does not restart anything |
| S3 | hold K1 to K5 closed one at a time by hand (electrician, power off side) and try to reset | reset refused each time |
| S4 | warm the thermostat's sensor in oil | cuts at its set value, stays off until reset by hand |
| S5 | hand into the window while the wheel turns, while the trough moves; measure the time from hand to standstill | stops before the hand can reach a moving part. Calculated from the drawing with a hand speed of 2 m/s, for light grid, relay and motor together: trough and pour tube 0.074 s, wheel 0.097 s, rim of the bowl 0.105 s |
| S6 | switch the wash water valve on by software with the trough parked | no water |
| S7 | pull the plug at ten different moments of a dish | nothing falls, restart asks a person whenever it cannot know what is in the drum, the bath or the jug |
| S8 | pull each data line and each sensor plug while cooking | heat off within 3 s, clear message |
| S9 | lean on the machine with 25 kg at 1.5 m height, front and sides | feet stay on the floor, wall brackets firm |
| S10 | try to reach moving or hot parts through every opening with a test finger and a 40 mm rod | not reachable |
| S11 | lift the bath's level switch out of the water, then press stop with the bath heating | heater off both times, K6 open |

## 7. A day with the machine

* **Morning:** cook and chill the pasta, fill baskets, extras and cheese cups, sieve and fill sauces, fit the cleaned parts, fill the bath and start. The bath needs about 15 minutes to get hot. The machine homes itself, runs a rinse, primes the hoses into the jug and weighs a bowl.
* **Before service:** baskets, extras and cheese for about eight dishes into the counter: the ones you sell most. Scan or tap which cup went into which place. Clean jug on the platform. Bowls on the wheel.
* **Service:** orders come from the screen (or the till). Green light and beep: take the bowl, lid on, next bowl onto the empty place.
* **Refill:** the screen says which cup it needs and where to put it. In a busy hour cheese and meat cups are used up after about 30 minutes, so load only as many as you need. Take the stack of used baskets out through the wet door (gloves, they are hot). It finishes the current dish, opens the lids, unlocks the door, waits.
* **Night:** the list on the screen, 30 to 35 minutes.

What staff do when something goes wrong is in `fault-table.md`.
