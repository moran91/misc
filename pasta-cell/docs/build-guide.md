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
3. **Room.** 2.5 m wide, 1.1 m deep, 1.9 m high, and at least 150 mm to the wall behind it (plug box, cables). The control cabinet is the last 0.27 m on the right; it can also hang on a wall close by, then about 2.2 m are enough.
   1 m free in front, 35 to 50 cm free behind the cooker itself (maker's manual; count the space inside the machine and ask the maker), a floor that carries about 800 kg on its feet, food and water included.
   **Read the type plate of the chilled counter:** many small counters are filled with R290 or R600a, which burn. Never drill, pierce or glue near its pipes, keep its air openings free, and ask its maker before anything is fixed to it.
4. **Water.** A hot-water tap (not above 65 C) and a floor drain or sink within 3 m.
5. **Food rules.** See section 5. Ask about chilled and frozen cooked pasta before the first cup is filled.
6. **Cooker.** Written answers from the maker to `cooker-enquiry.md`. No electric tilt, no order.

## 3. Stages, with a stop after each one

Each stage only starts when the one before has passed.

### Stage 0: the cooker alone, everything by hand
Buy one cooker with electric tilt. Set it on a strong table under the hood, connected by the electrician. Never leave it alone while it is on. Use the pasta boiler or pot you already have.
By hand: chilled cooked pasta into boiling water in a basket, sauce into the drum, heat to 90 C, drain the pasta, tip it in, cheese, mix, pour into a bowl.

| Test | Pass if |
|---|---|
| 0.1 Ten portions each of a cream dish, a tomato dish and a filled pasta. Core temperature in three pieces, right in the bowl | every piece at 75 C or more |
| 0.2 Time from cold sauce in the washed drum to the bowl | less than 4 minutes |
| 0.3 What stays in the drum after pouring | less than 6 % of the dish (weigh the bowl) |
| 0.4 Taste, blind, against the pan version | at least 4 of 5 tasters cannot pick the machine version as worse |
| 0.5 Filled pasta | at most 1 piece in 12 torn |
| 0.6 Rinse with 2 x 0.7 l hot water, 8 s spin each, then a white cloth | no food pieces, no smell of the last dish. Try once with one rinse only: it would save about 35 s per dish |
| 0.7 Overheating (electrician, fire extinguisher at hand, hood on, nobody else near): empty DRY drum, full power, a contact probe on the pot, stop by hand at 240 C at the latest | note how fast the pot heats and whether the cooker cuts by itself. The two overheat cut-outs of stage 1 must both be proven the same way before anyone cooks in the finished machine (S4) |
| 0.8 Fill in the measuring sheet in `cooker-enquiry.md` | all values known, all clearances in `spec.md` still hold |

If 0.1 to 0.5 fail, stop here. The cooker can still be used by hand or sold. Nothing else has been bought.

### Stage 1: the closed machine without its loader, a building stage and not for daily use
Whole frame, stand, funnel, wash trough, bowl wheel, window with its locked flap, water bath, chilled counter (empty), sauce pumps with the jug on its scale, control cabinet with stop button, both overheat cut-outs,
all panels also from below, and the three locked doors. Of the loader only the rails, carriages, belt motor and belt wheels go in now, because they cannot be reached later. The motor gets no power yet.
**Nothing moves by motor while a panel is missing or a door is open, not even slowly.** A single motor may turn on the bench without the part it drives. The technician moves the baskets for the tests, with the basket handle and long gloves, and only after the machine has stopped and the door has unlocked. The machine doses the sauce, heats, mixes, pours, rinses.
**Not for daily work in this state.** A person would have to lift dripping baskets from 96 C water over the drum mouth at chest height, and every opened door stops the machine.
That invites people to bypass the door switches. A half automatic machine for every day would need its own loading place outside the guard; it has not been designed.

| Test | Pass if |
|---|---|
| 1.1 Stop button, thermostat, bath level (section 6: S1 to S6, S8 to S14, S16 and S17) | all pass |
| 1.2 Each pump, 20 doses into the jug, checked on a second scale | cream and tomato within 5 g, spice paste within 1.5 g, salt water within 1 g |
| 1.3 Bath: 10 baskets one after the other, every 4 minutes | water never below 92 C, coldest piece of each basket 75 C or more after the set time |
| 1.4 30 dishes in a row with water-based dummy food, then 30 real ones | no stop that needs a tool, every dish at 75 C or more, every bowl within 5 % of its target weight |
| 1.5 Drips | trough in place: 0 g in the bowl below during a rinse |

If money or space is tight, stop after stage 0: the cooker alone already does the stirring, and it is a finished product with its maker's own protections.

### Stage 2: the loader
Mast, lift, arm, cup tool, cable chains, cup rack with its fans and the two half lids. Main switch off and padlocked while they go in; a few panels come off for it.
**Every panel, door, lock and the flap is back before the first motor of the loader gets power.** The lift pushes with an estimated 850 to 1,700 N, far more than a hand can stand.
Positions are taught with all doors and the flap closed, looking through the panes, at 10 % speed at most. To measure or adjust something inside: main switch off, padlock on, then open the door. Nobody is inside while a drive has power.

| Test | Pass if |
|---|---|
| 2.1 Frame | diagonals equal within 1 mm, rails parallel within 0.1 mm over the full length |
| 2.2 Arm sag with a 0.9 kg cup in front | less than 2 mm more than with an empty tool |
| 2.3 Pick and return, every slot, both bath places and the jug, 20 times each, empty, then with 650 g of rice | no miss, no touch of a neighbour cup |
| 2.4 Tip real portions: hot pasta from the basket, extras, sauce from the jug, cheese | less than 8 g of solids or 20 g of sauce left after at most 3 shakes, nothing beside the drum |
| 2.5 Lids | open and close 200 times, closed: no gap wider than 3 mm; loggers in the middle and in the top layer of a cup of cheese, meat sauce, ravioli and penne, 3 hours in the warm kitchen, lids opened as in a busy hour: note after how many seconds of open lid in total each passes 5 C, and set the limits (`max_open_s_total` in `machine.yaml`) below that |
| 2.6 Power cut with a full cup in the air | arm does not drop, cup stays in the tool |

### Stage 3: screen, all tests, first weeks
Touch screen and light tower. The order of the steps in the 3D model counts.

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
| Cooker | own 230 V circuit | 5 kW, 22 A | cable 3 x 6 mm2 (2.5 mm2 would carry less than the breaker allows), 32 A breaker, 30 mA residual-current device of a type suited to power electronics (the electrician chooses), always earthed. The maker asks for a leakage breaker above 32 A |
| Water bath | own 230 V circuit | about 3.4 kW, 15 A | cable 3 x 2.5 mm2, 16 A breaker, 30 mA, through contactor K6. Plug and socket in a waterproof box (IP66 or better) away from the steam |
| Main switch | on the cabinet | lockable, red and yellow | cuts cooker, water bath and control cabinet together, so that a technician can lock everything off with one padlock. A label says: "The chilled counter stays on, pull its plug" |
| Chilled counter | own socket on another circuit | about 0.3 kW | never switched off by the stop circuit: food has to stay cold |
| Control cabinet | 230 V, 10 A, 30 mA | about 0.6 kW | feeds the two supplies below |
| 48 V DC, 480 W | in the cabinet | motors X, Y, Z, wheel | through contactors K3 and K4 |
| 24 V DC, 240 W | in the cabinet | controller, modules, pumps, trough, lids, valves, brake, lights, and the two small motors for cup tilt and grip | the tilt, grip, trough, lid and valve branch passes K5, the brake passes K3 and K4 (section 4.2). **Tilt and grip motors take 36 V at most. On 48 V they burn out.** The water meter takes 15 V at most and gets its own small converter |

### 4.2 Stop circuit (hardware, no software in it)

* Two red stop buttons (front right, and on the left end near the front) and the switches of the three doors (loading, wet, cleaning), two contacts each, wired as two separate channels into one safety relay.
* Blue reset button outside the guard, where the whole machine can be seen. Closing a door never restarts anything by itself.
* **A stop has two steps.** At once: heat off, pumps off, and the drives of the loader and the wheel brake by their own quick-stop input. 0.5 s later a delayed safety contact cuts their 48 V.
  If the 48 V were simply cut, the loader (about 31 kg, up to 600 mm/s, brake only on the lift) would coast an estimated 1 to 2 s and 300 to 700 mm.
* The safety relay switches six contactors: **K1 and K2 in series** for the cooker's 230 V, **K3 and K4 in series** for the 48 V motor supply,
  **K5 and K7 in series** for the 24 V branch of sauce pumps, tilt, grip, trough, lids and water valves. Each contactor for direct current uses its three poles in series.
  One closed (feedback) contact of each, K6 of the water bath included, goes in series into the reset loop, so a stuck contactor prevents the next start.
* **Water bath:** contactor K6 switches its 230 V. The coil of K6 is fed from the branch behind K5 and K7 and runs through the level switch in the bath: no water or stop pressed, no heat.
  The bath's own thermostat and overheat cut-out stay in use.
* 230 V and extra-low voltage never share a contactor.
* The four sauce pumps lose their 24 V with every stop and every open door. Their rollers can crush a finger (about 200 N at the tomato pump, estimated), and staff reach past them to the sauce containers.
  So both counter doors get a coded magnetic switch, glued on (no holes in the counter), in series, with two relays that cut the pumps' 24 V whenever one of these doors is open. Two switches in one line can hide a fault in one of them: the electrician decides whether each needs its own input.
* **Two overheat cut-outs at the drum**, both wired into the coil circuit of K1 and K2, both reset by hand only:
  (a) a second infrared sensor that looks at the inner wall of the pot, with its own limit relay set to 230 C; a broken wire must also cut. The relay has a display and a reset button and sits in its own 24 V box with a clear door above the screen, so staff never open the control cabinet. Steam and grease on the lens would make it read too cold,
  so a small oil-free pump blows clean, dry air through collars at both infrared lenses the whole time, and a pressure switch near the lenses sits in the same coil circuit. Each collar has a small fixed restrictor (hole about 1.5 mm), so the switch can have a lower and an upper limit:
  pump stopped, hose kinked or a hose off its collar all leave this window. Set both limits on the real machine, with each of these faults made on purpose (S16); a half kinked hose may stay unnoticed. The switch is an ordinary one: its output has to be on only inside the window,
  through a relay, and the electrician has to judge what happens if this output sticks. That is why staff test it every morning (section 5);
  (b) a thermostat bulb on the fixed housing, set to about 234 C.
  Why two: the pot turns, so the bulb can only sit on the housing behind an air gap. Estimated, not measured: an empty pot at full power reaches 260 C after 2 to 2.5 minutes, when non-stick coatings start to break down,
  and could stand at 340 to 440 C before the bulb reacts. That is hot enough to light cooking oil. The software also stops at 190 C, but that is a wall temperature it calculates, not one it measures, and software is not a protection. Test S4 proves both on the real pot.
  Ask the cooker maker what protection against dry heating the cooker has itself.
* **Software release for heat and for motion:** two extra relays in series with the coils of K1/K2 and of K3/K4/K5/K7. The software opens them when the cooker takes current although heat should be off,
  when the drum stands still while heating, and when the program itself stops.
* **Vertical axis brake:** needs current to open. The current passes the software's relay AND one closing contact each of K3 and K4. So the brake closes
  whenever the lift motor has no power, whatever the software or K5 does. A protection diode sits across the brake coil.
* **Wash water valve** (closed without current): its coil current runs through the "trough at wash" switch and K5.
* **Flap at the bowl window** with a switch that locks it (locked by a spring, unlocked by power): its own safety relay cuts 48 V of the wheel drive and 24 V of the trough drive as long as the flap is not closed and locked.
  The software unlocks it only when both stand still. (The first design had a light grid instead. From the grid to the pour tube are only 148 mm: the drives would have had to stop within 0.074 s, which ordinary parts do not manage.)
* **Door switches with lock:** they unlock only when everything stands still: the software waits for all drives, and a hardware timer lets the lock magnets have current no earlier than 2 s after K3 and K4 have dropped.
* **Emergency release:** the locks are held by springs, so without power they stay shut. Beside each door, outside and behind a break seal, sits a red pull handle with a cable to its lock. It opens that door without any power, and it also opens the lock's safety contacts, so a running machine stops at the pull. Two of the handles sit on the same post: give each a sign with an arrow to its door. Test all three with the main switch off (S14). Keep at least 50 seals: a handle without a seal soon becomes the quick way in, and it goes round the timer.

* **No movement with an open door, not even slowly.** An earlier version had a teach mode with an enabling switch. Its 10 % speed was only a software limit, so it was dropped.

What the software may do on top of that: stop earlier, more gently, and tell people why. What it can never do: override any of these.

### 4.2b Fire

The likeliest serious accident is a dry or oily drum that overheats inside the closed machine while nobody is looking. The two cut-outs above are meant to prevent it. In case they fail:

* A **wet-chemical extinguisher (class F or K)** and a fire blanket hang within reach of the machine, not behind it. Staff know both, and know the red pull handles that open the doors.
* **A sign with the order of actions**, agreed with the fire contractor before the first cooking. Our proposal: press the stop button, call the others, keep the doors shut so that the fire gets little air, let the nozzle in the enclosure work;
  open a door only with the extinguisher ready. The contractor decides.
* Ask the **contractor of the kitchen hood's extinguishing system** before the order: the steel grille above the drum keeps most of a hood nozzle's jet away, so the drum needs its own nozzle inside the enclosure
  (the grille has a covered opening for it), and the system must also switch off K1 and K2.
* The clear panes near the drum are flame retardant (UL 94 V-0 **at 5 mm**: ask for the certificate at exactly this thickness, some types reach V-0 only when thicker).
* Never leave the machine heating in an empty restaurant. "Without someone beside it" means a trained person in the kitchen.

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
The drain tap stays open into a hose (at least 60 mm long, two clamps at each end) that leads to an open stainless overflow pipe, held by two clips on its own plate at the frame, its rim at the wanted water level, then runs to the drain. **Never use a plastic pipe or a hose without clamps here: 8 litres of 96 C water stand behind it.** So the bath cannot overflow, and every small shot of fresh water
pushes starchy water out. For the evening: heater off, wait until the water is below 50 C, only then pull the inner pipe and let the bath empty.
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
| Time of a cup in the counter | at most 180 minutes under working lids, and only for a limited total time under an open lid. The program adds up the seconds: with counter air of 0 to 1 C on average cheese 140 s, extras 204 s, ravioli and gnocchi 250 s, penne 520 s, less for older cups and much less when the air is warmer (`max_open_s_total` in `config/machine.yaml`). One opening takes about 20 to 24 s. 40 minutes from the moment a lid stays open |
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
About 70 to 75 cm of each hose are outside the cold cabinet (cream: about 34 ml). The pumps draw this part empty after every dose. A film stays behind, so the program "clean lines" has to run at least every 4 hours of use;
after that the machine takes no new orders. Heating the sauce later does not destroy every toxin that bacteria can make in warm cream. Ask the food-safety adviser whether 4 hours are short enough.

**Allergens.** One drum and one water bath cook everything. A hot rinse is not an allergen clean. Dishes from the machine can always contain traces of gluten, milk, egg and nuts; dishes for allergic guests are made elsewhere.
Meat never goes into the water bath, only into the drum.

**Raw meat, raw fish and raw eggs never go into the machine.** Only cooked or ready-to-eat ingredients.

### Cleaning

| When | What |
|---|---|
| After every dish | machine rinses the drum with hot water by itself |
| Every morning, before the heat goes on | wipe both infrared lenses with a soft cloth, check that air comes out of their collars. Hold the lens air button for 5 seconds: the machine must notice it. Then the program "lens check": 300 g of water boil in the drum, and both the food thermometer and the display of the limit relay (in the small box with the clear door) must show 93 to 104 C. Lower on the display means a dirty or broken lens: do not cook |
| Every 4 hours of use | pump program "clean lines" |
| Every 2 hours and before a longer pause | clean jug; look into the drum; if a film is left, start "extra wash"; skim the bath |
| 4 used baskets are in the wet bay | take the stack out in its carrier with gloves; do not let it grow to 8 |
| End of day | bath heater off, wait until the water is below 50 C, then empty the bath and wipe it. Take out: stirring blades, funnel, trough, sauce nozzles and platform, grid plate, cup rack and its tray, paddles, bowl wheel, drip tray: dishwasher. Wipe the lids and the drum (soft sponge, no metal), wipe the guards. Pump program "clean lines": warm water, cleaner, water, until clear |
| Never | hose down the cooker's casing, the bath's electric head or the control cabinet (the maker allows water only on the drum) |
| Weekly | descale the bath, grease on rails (food-grade), belts, hose check, thermostat test, weigh a 500 g test weight on all three scales |
| Every 3 months or 150 hours of pumping | new pump hoses (150 hours is what the pump maker states) |

## 6. Tests of the protections (repeat after every change, and every month)

**S4 is the exception:** it heats a dry coated pot to about 230 C, so it is done before the first cooking, after every change to cooker, sensors or wiring, and then as often as the safety engineer says, not every month.
Every month the electrician feeds the limit relay a simulated signal instead and sees K1 and K2 drop.

| No. | Do | Pass if |
|---|---|---|
| S1 | press each stop button during fast movement, during heating, while a cup is tipped | everything still within 0.5 s, heat off, arm does not sink more than 3 mm, no cup falls |
| S2 | open each door while the machine runs empty: pull its red release handle | as S1; closing the door does not restart anything |
| S3 | hold K1 to K7 closed one at a time by hand (electrician, power off side) and try to reset | reset refused each time |
| S4 | (a) electrician, fire extinguisher at hand, one person at the stop button, stop by hand at 260 C at the latest: empty dry drum, turning, full power, one contact probe on the pot and one beside the bulb on the housing. Only with the program's service function "overheat test": it asks for two confirmations, heats for 240 s at most and ends with the heat off; (b) bulb thermostat taken off the machine and warmed in a heat block with a reference thermometer; (c) pull the plug of the infrared sensor. **No protection is ever bridged for a test** | (a) heat off before the pot is above 250 C, stays off until reset by hand; (b) it switches at its set temperature. Compare with (a): if the place beside the bulb was still cooler than that when the pot reached 250 C, the bulb is too slow and does not count as a second protection: ask the safety engineer for another one; (c) heat off |
| S5 | try to open the window flap while the wheel turns and while the trough moves; open it and order a movement; pull the plug of its switch | flap stays locked during movement; with an open flap or no plug nothing behind it moves |
| S6 | switch the wash water valve on by software with the trough parked | no water |
| S7 | pull the plug at ten different moments of a dish | nothing falls, restart asks a person whenever it cannot know what is in the drum, the bath or the jug |
| S8 | pull each data line and each sensor plug while cooking | heat off within 3 s, clear message |
| S9 | lean on the machine with 25 kg at 1.5 m height, front and sides | feet stay on the floor, wall brackets firm |
| S10 | try to reach moving or hot parts through every opening with a test finger and a 40 mm rod, also from below and from the back | not reachable (from below: more than 850 mm of rod before the first moving part) |
| S11 | lift the bath's level switch out of the water, then press stop with the bath heating | heater off both times, K6 open |
| S12 | open each of the two counter doors in turn while a pump turns; order a dose with the door open; press "refilled" with the door open | pumps stop at once and stay off until the door is closed |
| S13 | turn the main switch off | cooker, water bath and cabinet are dead (electrician measures) |
| S14 | main switch off, all doors shut: pull the emergency release of each door. Then again with the machine running empty | the door opens by hand within a few seconds; the running machine stops at the pull, before the door is open |
| S15 | stop at full loader speed with 0.9 kg in the tool, several places | loader stands within 0.5 s; no door can be opened earlier than that; film it or measure it, do not judge by eye |
| S16 | one at a time: pull the hose off the first collar, off the second collar, kink each short hose, kink the long hose, switch the air pump off | heat off every time, and it stays off until reset by hand |
| S17 | block the overflow and add water by hand | the high-water switch reports before water reaches the rim of the tank; no fresh water flows |

## 7. A day with the machine

* **Morning:** cook and chill the pasta, fill baskets, extras and cheese cups, sieve and fill sauces, fit the cleaned parts, fill the bath and start. The bath needs about 15 minutes to get hot. The machine homes itself, runs a rinse, primes the hoses into the jug and weighs a bowl.
* **Before service:** baskets, extras and cheese for about eight dishes into the counter: the ones you sell most. Scan or tap which cup went into which place. Clean jug on the platform. Bowls on the wheel.
* **Service:** orders come from the screen (or the till). Green light and beep: take the bowl, lid on, next bowl onto the empty place.
* **Refill:** the screen says which cup it needs and where to put it. In a busy hour cheese and meat cups are used up after about 30 minutes, so load only as many as you need. Take the stack of used baskets out through the wet door (gloves, they are hot). It finishes the current dish, opens the lids, unlocks the door, waits.
* **Night:** the list on the screen, 30 to 35 minutes.

What staff do when something goes wrong is in `fault-table.md`.
