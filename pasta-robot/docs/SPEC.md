# Pasta robot: machine specification (rev D)

Single source of truth for the 3D model, the control software and the order list.
Axes: X = operator's right, Y = towards the back wall, Z = up. Front of the machine is -Y. Units mm.

## What it does
Order in -> robot boils a pasta portion, builds the sauce in a heated tumbling drum, tosses, adds
cheese off the heat, pours into a bowl, slides the bowl out, rinses the drum. Staff only load
chilled ingredients, put an empty bowl in the drawer when they take a full one, and garnish
(fresh basil, schnitzel, shrimp and chicken stay by hand).

## Layout: three bolt-together modules, 2003 W x 1200 D x 1965 H with wall brackets (1103 D without handles and steam spigot)
| Module | X range | Contents |
|---|---|---|
| Lane A | -1001..-319 | boiler, flip basket, tumbling drum, pasta carousel, bowl drawer |
| Pantry | -319..+319 | 7 auger dispensers (chilled), 7 pumps, fridge for liquids, controls |
| Lane B | +319..+1001 | identical to Lane A (not a mirror) |

Lanes are centred on x = -660 and +660, 680 mm wide each: the drum cooker is 610 wide. Each module passes an 800 mm door. Stage 1 is Pantry + Lane A only. Lane B is a later bolt-on, so
the lanes share nothing but the pantry shuttle; one lane can be down while the other cooks. The pantry has no
legs: Lane B's empty frame, doors and covers go up in stage 1 too, to carry it and close that side.

Frame: 40 x 40 x 3 mm stainless tube. About 841 kg before water and food. Four 8 mm wall brackets, two per lane.
Guard panes: 5 mm polycarbonate behind the door sheets, 12 screws each. The top is closed over basket, shuttle and drum.

## Lane (coordinates relative to the lane centre line, x=0; y=0 at the drum tilt axis)
| Part | Position / size |
|---|---|
| Bowl button | lit green push button beside the drawer, 22 mm hole, not in the 3D model yet. The drawer goes in only after a press. The two bowl sensors look at the pour position, so a missing or full bowl is seen there before the drum tips |
| Bowl drawer | tray top z=785; pour position y=-110, pickup position y=-510 (400 mm travel); front AND rear plates so the guard opening is closed at both ends of travel; open sink below the pour position catches drum rinse water when the drawer is out |
| Bowl | dia 200 x 70 |
| Drum (bought: Lestov LT-TGQ30J, 610 x 500 x 550, 5 kW) | drum dia 300 x 300 deep, tilt axis along X at y=0 z=1120, spins 0-40 rpm. Mouth size and exact axis height are NOT published: mounts are slotted, measure before cutting steel |
| Drum angles (mouth axis above horizontal, facing front) | pasta load +90 (+80 also works), cook +35, pour -30 while turning at 20 rpm, rinse-out -30 (the lowest the drum cooker tilts) |
| Boiler (bought: Bartscher 132260, 305 x 410 x 315, 3.4 kW) | rim z=1140, tank 240 x 300 x 200 deep, water line z=1040. Uses about 5 L an hour (steam and what the pasta soaks up): topped up by a float and a valve, at most 1 L at a time; a second float 25 mm lower cuts the heating |
| Flip basket | dia 150 x 150 deep with a dia 190 flared collar, on an arm turning about X on a stub axle at the lane side wall, y=+223 z=1218, arm radius 299; 0 deg = in water (centre y=455), 170 deg = upside down over the upright drum, hard stop just behind. Driven by the worm gearbox through a 1:1 chain (two 20-tooth 06B wheels, 48 links). Waits and drains at 35 deg: 68 mm above the water and clear of the shuttle. Tips from 35 to 170 deg in about 1.4 s, never slower than 2.2 s, or pasta falls beside the drum; moves in and out of the water at 45 deg/s so that it does not splash. A sheet-metal guide leads the pasta into the drum mouth |
| Pasta carousel | 12 open-bottom cells on a fixed floor, ring centre y=255, mean radius 200, outer radius 260, floor z=1660, cells 120 high; one hole at y=455 with a 75 deg swing gate on a 2 inch actuator; hinged lid with a safety switch that cuts the wheel motor's power through its own safety relay and contactor, not through the computer; light sensor that counts each falling portion |
| Steam | slot extraction along the rear of the boiler, so steam is pulled away from the carousel |

## Pantry
| Part | Position / size |
|---|---|
| Fridge for liquids (bought: Dellware UR-24SS) | 600 x 597 x 860, on the floor |
| Fridge for toppings (bought: Dellware UR-15SS) | 375 x 597 x 860, stands BESIDE the machine: holds spare filled hoppers between services |
| Pumps P1-P7 | panel at the rear, z 1000..1350; a sensor on each tube sees when it runs empty |
| Augers S1-S7 | one identical module x7, pitch 85 along X, hopper 2 L, coil auger dia 50, discharge at the front, z=1466, in an insulated box cooled by two frozen GN 1/3 cold plates (325 x 176 x 30, -3 C, 375 kJ each; about 45 W of heat gain, so about 4.5 h by calculation), swapped halfway |
| Waste tub | under the shuttle at x=-300, for toppings that can no longer be used |
| Shuttle | X rail at y=-268 z=1450, travel +/-660; carries the 7 pump nozzles and one weighed solids cup (0.55 L; the program fills it to 0.38 L and makes a second trip if needed); outlet spout at y=-135 z=1370 |
| Controls | touch screen at the front. The model shows a 500 x 450 x 145 cabinet at the rear; the one on the order list is 800 x 600 x 250 and hangs on the wall beside the machine |
| Upper door | the seven hoppers are behind it and opening it stops everything, so the program has a refill break: finish what is cooking, then open |

## Ingredient channels
| Pump | Fluid | Dose range |
|---|---|---|
| P1 | whipping cream | 30-300 g |
| P2 | tomato sauce (blended) | 210-300 g |
| P3 | pesto | 45-90 g |
| P4 | pasta spice paste | 5-20 g |
| P5 | 25% salt brine (replaces dry salt, which cakes in steam) | 2.4-19 g |
| P6 | truffle oil | 0.6-2.3 g |
| P7 | paprika oil (replaces dry paprika) | 3-6 g |

| Auger | Solid | Dose range |
|---|---|---|
| S1 | grated parmesan | 7.5-22.5 g |
| S2 | shredded mozzarella | 20-80 g |
| S3 | sliced mushrooms | 40 g |
| S4 | diced tomato, drained | 45 g |
| S5 | chestnut pieces | 35 g |
| S6 | cooked bolognese meat, crumbled | 120 g |
| S7 | shredded cheddar (replaces 9 slices) | 180 g |

## Collision zones (must be interlocked in hardware as well as software)
1. Shuttle over a lane <-> that lane's basket above 45 deg.
2. Basket above 60 deg <-> drum not at the load angle.
3. Drawer in <-> drum rinse; drum pour <-> drawer in AND bowl present.
4. Any guard door open <-> all motion, induction, steam-side heater off (safety relay, not software).

## Buy, don't build
Boiler, induction drum unit and fridge are bought as finished certified appliances. A home-made
3.5 kW induction heater or water heater in a wet kitchen is not acceptable. Everything custom is
sheet metal, brackets, augers and motion.
