# Pasta Cell: machine specification, rev C

One dish at a time, from chilled, pre-portioned cups to a hot dish in a paper bowl, with no person
touching the food in between. People load cups, sauces and bowls, take the finished bowl, put the lid on,
and do the end-of-day clean.

Status of this document: design intent. Nothing has been built yet. Numbers marked (assumed) must be
measured on the real part before metal is cut.

## 0. What changed, and which test forced it

| Rev | Change | Why |
|---|---|---|
| A to B | Cup held by two small turning paddles, tips to the BACK; drum loaded at +60 deg | In rev A the gripper hung in the path of the falling food and the cup touched the drum lip |
| B to C | **Pasta is heated in a 96 C water bath first, in its own perforated basket**, and goes HOT into the drum. The drum heats only sauce and extras | Rev B heated cold pasta in the drum: too slow (6 to 8 dishes an hour), cold cores in ravioli and gnocchi, or ruined pasta. Boiling water also loosens clumps; cold sticky pasta stayed in the cup in about half of the trials |
| B to C | **Sauces are pumped into a jug on a scale**, close to the chilled counter, and the loader tips the jug into the drum | Thick sauces hardly flowed through long hoses, doses of paste were 15 % off, and sauce stood warm in the hoses. Dosing by weight does not care about any of that |
| B to C | **Two motor-driven insulated half lids** over the cup rack | Open cups stayed below 5 C for only about 50 minutes, cheese for less than 20 |
| B to C | Four pumps instead of five; they stand low, inside the counter's cabinet | Truffle oil goes on the cheese when the cheese cup is prepared; pumps must be close to the containers |
| B to C | Larger funnel, moved to where the food really falls; trough parks at the back; no sauce nozzles over the drum | The rev B funnel caught about half of the food; the wash nozzle was in the way of the travelling cup |
| B to C | Cook side moves 360 mm to the right | Room for the bath and the dosing place |

## 1. What it does, step by step

1. Staff load the chilled counter with **baskets** (pre-cooked, chilled pasta for one dish), where a dish needs them **pans** with extras
   (meat, vegetables, pesto; pieces 8 mm or smaller), and **small cups** (grated and shredded cheese, truffle oil on it if the recipe has any).
   They fill the sauce containers and put paper bowls on the wheel.
2. An order arrives (touch screen or network call).
3. The loader weighs the basket and sets it into the water bath (96 C). It leaves it there for the time in the recipe.
4. Meanwhile the pumps fill the jug on its scale: cream, tomato, spice paste, salt water, one after the other, by weight.
5. The loader tips the extras (if any) and the jug into the washed drum. The drum turns and heats by induction until the sauce is at 90 C.
6. The loader lifts the basket, lets it drain, tips the hot pasta into the drum and right after it the small cup with cheese. Heat off or low. The drum mixes.
7. The dish is checked (at least 78 C at the surface; the bath already made the inside of the pasta hot). The wash trough slides away, the drum tips,
   the food goes through a funnel into the bowl on a scale.
8. The wheel turns and presents the bowl at the hand-off window. A light and a beep call the staff.
9. The trough is back under the funnel. Hot water is sprayed into the drum, the drum spins and tips the water into the trough. Ready for the next dish.

Steps overlap: while the drum works on one dish, the loader and the pumps already prepare the next one.

## 2. Main parts

| Part | Bought or made | What it is |
|---|---|---|
| Chilled counter | bought | "S900" 2-door saladette, 900 x 700 mm, top opening for 2x GN 1/1 + 3x GN 1/6 (826 x 530 mm). Sauce containers and pumps stand in the right half of its cabinet, spare cups in the left half |
| Half lids | made | two light insulated lids (16 mm twin-wall polycarbonate in a stainless or aluminium edge), hinged at the left and right side of the counter, each turned by a small self-locking 24 V worm gear motor on its hinge shaft |
| Water bath | bought | countertop pasta cooker, 230 V one phase, about 3 kW, shallow tank, drain tap, own thermostat and overheat cut-out. Design basis 325 x 450 x 225 mm. A laser-cut grid plate on top holds two baskets |
| Dosing place | made from bought parts | small platform on a load cell with the jug on it, nozzle block for four hoses above its front half |
| Cook head | bought | Lestov LT-TGS30 in the version with ELECTRIC tilt (or the touch-screen LT-TGQ-30J): 630 x 500 x 550 mm, drum 300 dia x 300 mm, non-stick, rated 5 kW 220 V single phase (brochure: power knob covers 700 to 3500 W), power knob 0-9, drum speed knob 1-5, buttons wok up / wok down, stirring blades fixed in the drum |
| Loader | bought modules + made brackets | 3-axis: two X rails at the back (one driven, one guide only), vertical module (Z) riding on them, forward arm (Y) on the Z slide |
| Cup tool | made from bought parts | Two side arms that close in X on one left/right-hand screw (self-locking, so a power cut never drops a cup). At the front end of each arm a small paddle with a hook under the cup's long flange and a tab above it. The paddles turn and tip the cup; screw, motors and cables stay behind the cup and never turn |
| Pan, jug | bought | GN 1/9 stainless pan, 176 x 108 mm rim, 100 mm deep, about 0.9 l |
| Basket | bought + worked | the same pan with 5 mm holes in the bottom and the lower 60 mm of the walls (metal shop), edges smoothed and cleaned; or a bought GN 1/9 pasta basket if its rim fits the tool |
| Small cup | made | same 108 mm rim width, 72 mm long, with a welded round cup, about 0.18 l |
| Cup rack | made | laser-cut stainless plate in two halves that drops into the counter opening, rims 40 mm below the counter top, with a drip tray under it |
| Bowl wheel | made | 5 pockets, 170 mm pitch radius, slides round paper bowls (184 mm dia, 1300 ml) over a fixed steel deck |
| Funnel | made | stainless, under the drum lip, pulls out to the front like a drawer |
| Wash trough | made | slides 203 mm BACK from under the funnel (the full stroke of an 8 inch pusher, so it stops itself at both ends); default position is UNDER the funnel, so drips and wash water can never reach a bowl |
| Pumps | bought | four peristaltic pumps with stepper motors: cream, tomato, spice paste (thinned 1:1), salt water |
| Frame and guard | made / profile | aluminium profile, polycarbonate panels, three interlocked doors (loading, wet, cleaning), one small hand-off window |
| Controls | bought | small Linux controller, three RS485 Modbus RTU buses, touch screen, safety relay chain in hardware |

## 3. Coordinates and geometry (mm)

World frame: X right, Y to the back, Z up. X = 0 at the left edge of the chilled counter, Y = 0 at the front (staff side), Z = 0 floor.
Everything on the cook side is rev B plus 360 mm in X.

* Chilled counter: X 0..900, Y 0..700, top at Z 870. Opening X 37..863, Y 130..660.
* Cup columns: X = 125, 255, 385, 515, 645, 775 (pitch 130).
* Small slots: Y = 172 (row F1), 250 (row F2). Big slots: Y = 380 (row K1), 562 (row K2).
  Slot names: column letter A..F + row, for example `A-K1`, `F-F2`. 12 big slots (basket or pan) and 12 small slots.
* Cup rim plane when sitting in the rack: Z 830.
* Tool point (TCP) = paddle axis, parallel to X, 35 mm above the rim plane of a gripped cup, centred on the cup in X and Y.
  Pick height Z 865. "Hover" height above the rack Z 1050. Travel height (clears cook head and open lids) Z 1570.
* The cup tips towards the BACK (+Y). A point (y, z) measured from the axis moves to (y cos t + z sin t, -y sin t + z cos t).
  At 145 deg the rear rim (the pouring edge) is 92 mm in front of the axis and 22 mm below it.
* Space the tool needs around the TCP: side arms at 60..74 mm left and right of the centre (11 mm more when open), 16 mm around the axis at the front,
  rising towards the back. Everything else of the tool starts 105 mm behind the axis and at least 25 mm above it, 112 mm to the right, 100 mm to the left.
* Fingers go down in the 22 mm gap between two cups: 3 mm thick, 11 mm travel per side, 45 mm long hook, so they fit all cup types.
* **Half lids:** left lid covers columns A to C, hinge shaft along Y at X 11, Z 895; right lid covers D to F, hinge shaft at X 910. Closed they lie at Z 890..910 and
  their stiff ends stop at X 425 and 475; two soft silicone lips, 25 mm long, close the seam, because the open side arm of the tool reaches X 470 in column C and X 430 in column D.
  Open they stand upright, up to Z about 1350. The right lid has a corner cut-out at the front for the sauce hoses.
* **Water bath** (assumed 270 x 420 x 370 with its control head): tank edge Z 850, head at most 60 mm above the tank edge, on a shelf that adjusts by +-60 mm and also takes units up to 330 x 580 x 300.
  Usable tank opening needed: at least 235 (X) x 170 (Y), 120 to 160 deep. Two basket places in the grid plate: `B1` X 1033, `B2` X 1163, both Y 440.
  Basket rim plane Z 865, pick height Z 900, water level Z 840, at least 35 mm between basket and heating element.
* **Dosing place** `J`: jug centre X 1163, Y 140, rim plane Z 1005, pick height Z 1040. The nozzles stand above the front half of the jug
  (X 1141..1185, Y 65..110, outlets at Z 1025), so the jug leaves like this: lift 6 mm, back to Y 240, then up. The empty tool may come and go straight up and down at Y 140.
* **Place for used baskets** `E`: X 1005, Y 216, in the wet bay. A hot, wet, empty basket never goes back into the cup rack (it would warm the cups beside it).
  Used baskets nest into each other, up to 8: tool point Z 1015 for the first one, 20 mm more for each further one (measure the real step), Z 1155 for the eighth.
  Arrive and leave straight down and up from travel height. Sideways moves over the stack only at Z 1305 or higher. The right lid must be confirmed closed.
  The water runs back into the bath. Staff take the stack out through the wet door.
* **Wet baskets never pass over the jug:** between X 1055 and X 1285 the tool stays at Y 440 with any basket that was in the water, full or empty.
  It changes between Y 440 and Y 245 at X 1300..1400, over the drip shield.
* **Drip shield** between bath and drum, top Z 1325..1352: right of X 1211 the jug is carried at Z 1490 or higher.
* **Cold air under the lids:** two 24 V fans, 80 x 80 x 25 mm, IP67, at X 255 and X 645, Y 595, Z 627..652, blow cold air from inside the counter up along the back edge of
  the cup rack; it returns through the slots at the front. The duct unhooks without tools. The air flow has not been tested.
* Cook head: drum axis at X 1680, tilt pivot at Y 330, Z 1225. The stand is adjustable by +-60 mm so that the pivot always ends up
  at Z 1225, whatever the real cooker measures (base plate then sits at about Z 855, assumed).
  Drum: inner dia 300, length 300, pivot 130 from the closed end, outer casing 390 dia, coil box 80 mm below the casing,
  motor end 150 mm long and 220 dia behind the closed end (all five assumed).
  Drum angle = elevation of the drum axis: LOAD +60 deg (mouth up and to the front), COOK +25 deg, POUR -45 deg.
* Cup pour position: X 1680, Y 250, Z 1520, tilt to 145 deg. Smallest gap to the drum on the whole path 41 mm.
* Cook-head zone = TCP X above 1360. The loader may be inside it only while the drum stands at LOAD (the drum corner swings up to Z 1510).
* Over the drum there is only the wash spray nozzle, X 1564, Y 130, Z 1465, leaning 20 deg to the back, and the infrared sensor, X 1796, Y 130, Z 1480, looking into the drum at COOK.
  While the loader travels in the cook-head zone, the TCP stays between Y 245 and Y 270 (wash nozzle in front, cook head behind).
* Bowl deck at Z 620, bowl rim Z 690 (60 mm lower than first drawn: result of the pouring tests). A removable cover lies 8 mm above the rims of all bowls except the one at the window, with a 15 mm turned-up edge and a slot open to the front at X 1590..1780 for the moving pour tube. Wheel centre X 1560, Y 365, pour point X 1680, Y 245.
  Wheel stations every 72 deg; the next station after the pour point (one step clockwise seen from above) is X 1483, Y 213,
  right behind the hand-off window in the front guard (about X 1351..1592, Z 630..790). The window has a clear flap, hinged at its left side, with a guard-locking switch (see section 5).
  Above that station nothing may be lower than Z 780, so that the bowl can be lifted out over the wheel.
* Funnel: side edges X 1510 and 1850; front edge Y 30, Z 1030; rear edge Y 295, Z 888, the rear wall leans forward over the outlet; outlet 150 round at X 1680, Y 245, Z 795.
  Pour tube 160 inside, Z 695..792, fixed to the front of the trough: trough parked = tube under the funnel, trough at wash = tube waits in front.
  Trough zone Z 705..795. Trough: wash position X 1680, Y 245, parked 203 mm further back.
* Pouring: the drum stands still while it tips to POUR, waits 3 s, then turns 10 s at 20 rpm. If the bowl is more than 2 % light it waits 3 s and turns 10 s more. If the bowl is still light, the dish is not served and staff are called.
* Frame: 40 mm posts centred at X -25, 925, 1285 and 2000, Y -20 and 910, top at Z about 1890. Control column on the right, X 2040..2290.
* Travel: X 1610 (world 100..1710), Y 450 (world 140..590), Z 750 (world 850..1600), tilt -5..165 deg.

## 4. Loads

* Pan, basket or jug empty 260 g, food up to 650 g (a wet basket carries 15..40 g of water). Small cup empty 120 g, food 10..60 g.
* Tool on the arm (side arms, screw, two small motors, load cell, covers) about 3.5 kg.
* Everything that rides on the X rails about 25 to 30 kg.
* Cook head about 60 kg. Bath about 10 kg + 10 kg water.

## 5. Control architecture

Three RS485 Modbus RTU buses from one Linux controller:

| Bus | Addr | Device |
|---|---|---|
| A motion | 1 | X stepper (closed loop, integrated drive) |
| A | 2 | Y stepper |
| A | 3 | Z stepper with holding brake |
| A | 4 | tilt stepper, 20:1 gear |
| A | 5 | bowl wheel stepper, 5:1 gear |
| A | 9 | cup grip drive (small stepper on the left/right-hand screw) |
| B process | 11..14 | pump drives: cream, tomato, spice, brine |
| B | 21, 22, 24 | relay + digital input modules (8 relays + 8 inputs each) |
| B | 23 | analog output module (8 x 0-10 V) |
| C sensors | 31 | wrist weight transmitter |
| C | 32 | bowl weight transmitter |
| C | 33 | infrared food temperature (looks into the drum mouth) |
| C | 34 | inclinometer on the tilting drum head |
| C | 35 | 4-channel temperature module: counter air, counter product dummy, wash water, bath water |
| C | 36 | counter module for the water meter (about 660 pulses per litre, too fast for the switch modules) |
| C | 37 | jug weight transmitter |

Relay module 21: 1 drum tilt up, 2 drum tilt down, 3 drum run, 4 drum reverse, 5 heat enable, 6 wash water valve,
7 trough to park, 8 trough to wash. Relay module 22: 1 ready light, 2 beeper, 3 alarm light, 4 door unlock, 5 brake release (Z), 6 heat permit (in series with the coils of K1/K2),
7 motion permit (in series with the coils of K3/K4/K5/K7), 8 window flap unlock.
Relay module 24: 1 left lid open, 2 left lid close, 3 right lid open, 4 right lid close, 5 bath heater, 6 bath water valve, 7..8 spare.
Inputs 21: 1 safety chain OK, 2 doors closed, 3 trough at wash, 4 trough at park, 5 wheel home, 6 both overheat cut-outs and the lens air OK,
7 spare, 8 window flap closed and locked. Inputs 22: 1 cream low, 2 tomato low, 3 reset button, 4 stop-after-dish button, 5 drain high level,
6 drum turning (4 marks), 7 cooker takes heating current (current sensor around its supply, set to about 2 A), 8 spare.
Inputs 24: 1 left lid is open, 2 left lid is closed, 3 right lid is open, 4 right lid is closed, 5 bath water above minimum, 6 window flap closed, 7 pump door closed, 8 bath water too high.
Analog 23: 1 heat power 0-10 V, 2 drum speed 0-10 V.

Supplies: X, Y, Z and wheel motors 48 V. Tilt and grip motors 24 V (their built-in drives take 36 V at most: never connect them to 48 V).
The lift (Z) motor has a brake and a separate drive with the same bus address. The water meter takes 15 V at most: it gets a small 24-to-15 V converter.
Extra sensor: one sensor that sees four marks on the turning drum (input 22.6). Cream and tomato stand in clear food-grade polycarbonate containers,
because their level sensors look through the wall.
The bath keeps its own thermostat (set to 96 C) and its own overheat cut-out. Its water level is set by a hose from the drain tap that rises to an open overflow; the valve adds a
little fresh hot water after every basket, so starch leaves through the overflow.

### Hard-wired protection that does NOT depend on software

* Emergency stop and the door switches (loading door, wet door and cleaning door, all with lock) open the safety relay. A stop has two steps: at once the heat goes off (K1, K2, K5, K7, K6)
  and the drives of X, Y, Z and the wheel brake by their own quick-stop input; 0.5 s later a delayed safety contact cuts their 48 V (K3, K4). Without this the loader, about 31 kg at up to 600 mm/s, would coast 1 to 2 s.
  The six contactors: K1 and K2 in series for the cook head's 230 V,
  K3 and K4 in series for the 48 V motor supply, K5 and K7 in series for the 24 V branch (sauce pumps, tilt motor, grip motor, trough, half lids, both water valves, coil of K6).
  The lift brake gets its current only through an extra closing contact of K3 AND of K4: no 48 V, no open brake, even if K5 sticks.
* Bath heater: contactor K6. Its coil current runs through the bath's level switch (no water, no heat) and comes from the K5 branch.
* **Two overheat cut-outs for the drum, both hard-wired in the coil circuit of K1 and K2, both with manual reset:** (a) a second infrared sensor that looks at the inner wall of the pot above the food,
  with its own limit relay set to 230 C (a broken wire or no signal also cuts). A greasy lens would read too cold, so a small pump blows clean air past both infrared lenses,
  and a pressure switch with a lower and an upper limit near the lenses sits in the same coil circuit: no air, no heat. A restrictor in each collar makes a lost or kinked hose visible as a wrong pressure. The sensor sees the pot wall only while the drum axis is 25 degrees or more above horizontal, so the software heats only there; (b) the thermostat bulb on the fixed housing. The bulb alone is too slow: it sits behind an air gap, because the pot turns.
* The heat permit and motion permit relays are not optional. The software opens the heat permit whenever the cooker takes current although heat should be off, or the drum stands still while heating.
* The closed (feedback) contacts of K1 to K7, K6 included, are all in the reset loop: one stuck contactor and the machine cannot be reset.
* One lockable main switch cuts cooker, water bath and control cabinet together. The chilled counter stays on.
* The wash-water valve coil is wired through the "trough at wash" switch: no trough, no water.
* **Window flap** with a guard-locking switch (locked by a spring, unlocked by power) and its own safety relay: the flap not closed and locked = no drive power for the wheel and the trough.
  The software unlocks it only when both stand still. In a power cut it stays locked. (This replaces a light grid: a hand would have reached the pour tube 0.074 s after passing it, sooner than ordinary drives stop.)
* **Nobody is inside while a drive has power.** Positions are taught with all doors and the flap closed, looking through the panes, at 10 % speed at most; to measure inside, the main switch is off and padlocked.
  (An earlier version allowed an open door with an enabling switch. Its low speed was only a software limit, so it was dropped.)
* **Unlocking the doors:** the lock magnets get current only through a hardware timer that starts when K3 and K4 have dropped and closes 2 s later, **and only while** the software reports standstill of all drives. Both are needed, one after the other in the same wire.
  Each lock also opens from outside without any power, by a red pull handle beside its door with a cable to the lock.
* **Lens check every morning:** 300 g of water boil in the drum; the food thermometer and the display of the limit relay must both show 93 to 104 C. The limit relay sits in its own small box with a clear door outside the control cabinet, 24 V only,
  so that staff read and reset it without opening the cabinet. A spring-return button beside it cuts the lens air for the daily test.
* **Overheat test S4(a):** a service function of its own, because the normal program refuses to heat an empty drum: two confirmations, 240 s at most, ends as soon as input 21.6 drops.
* **Pump doors:** both doors of the chilled counter have a coded switch, in series, that cut the 24 V of the four pump drives through two relays in series. The rest of the machine goes on.
* A second level switch in the bath reports water above the overflow rim (blocked drain): no more fresh water, no new basket.
* The Z brake closes when motor power is lost (see K3 and K4 above). The normal resting position of the trough is under the funnel.

### Rules the software must keep (checked by an independent monitor in the simulation)

1. No motion and no heat while the safety chain is open.
2. No wash water unless the trough is at wash. No food pour unless the trough is parked AND an empty bowl was weighed at the pour point.
3. A dish is presented as ready only if all of this is true: the basket had its full time in water of at least 92 C, the sauce with extras had its full time at temperature,
   the last surface reading is at least 78 C, all weights fit. Anything else is presented as "do not serve" with the alarm light.
4. Drum heat is never on with an empty drum for more than 15 s, or with the drum not turning for more than 3 s. Bath heat is never on below the minimum water level.
5. X and Y never move by more than 3 mm while a tool or cup is lower than the hover height over the rack, or lower than its rim allows at the bath and at the dosing place.
6. Neither the wheel nor the trough moves unless the window flap is closed and locked, and the flap is unlocked only while both stand still. With a "do not serve" bowl behind it, it stays locked until staff confirm on the screen that they will throw the bowl away.
7. The drum is washed after every dish before new food goes in.
8. A cup is used for 180 min at most AND only until its half lid was opened N times since the cup went in. N = 50 for penne, 22 for ravioli and gnocchi, 10 for meat sauce
   and other extras, 12 for cheese, as long as the counter air stayed at 0 to 1 C; with air of 1 to 2 C it is 28, 6, 6 and 4. A cup from a counter whose product temperature went above
   5 C is never used. A lid that stays open for more than 60 s counts as open cups: from then on 40 min.
   (From the cold tests: the core stays at 5 C or below in 99 % of cases. The top 10 mm can get warmer: check with a logger and ask the food-safety adviser.)
9. After a power cut the machine works out what is in the drum, the bath and the jug before doing anything else. If it cannot know, it asks a person.
10. Every dish leaves a record: cups, weights, doses, dip time and water temperature, highest and final temperature, times, result.
11. The loader enters the cook-head zone only when the drum stands at LOAD, and the drum leaves LOAD only when the loader is out of the zone.
12. A lid moves only while the TCP is above Z 1500 or the tool is clear of that half. The loader goes below Z 1500 over a half only when its lid is confirmed open. Lids close right after the pick.
13. A basket never stays in the bath longer than its maximum time. If it does (for example after a stop), it is not used.
14. The jug is weighed empty before every dose. Each liquid must be inside its tolerance. A jug that is older than 120 min is not used; the screen asks for a clean one.
