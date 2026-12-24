# Pasta robot: machine specification (rev B)

Single source of truth for the 3D model, the control software and the order list.
Axes: X = operator's right, Y = towards the back wall, Z = up. Front of the machine is -Y. Units mm.

## What it does
Order in -> robot boils a pasta portion, builds the sauce in a heated tumbling drum, tosses, adds
cheese off the heat, pours into a bowl, slides the bowl out, rinses the drum. Staff only load
chilled ingredients, put an empty bowl in the drawer when they take a full one, and garnish
(fresh basil, schnitzel, shrimp and chicken stay by hand).

## Layout: three bolt-together modules, 2000 W x about 1240 D x 1900 H
| Module | X range | Contents |
|---|---|---|
| Lane A | -1000..-320 | boiler, flip basket, tumbling drum, pasta carousel, bowl drawer |
| Pantry | -320..+320 | 7 auger dispensers (chilled), 7 pumps, fridge for liquids, controls |
| Lane B | +320..+1000 | identical to Lane A (not a mirror) |

Lanes are centred on x = -660 and +660, 680 mm wide each: the drum cooker is 610 wide. Each module passes an 800 mm door. Stage 1 is Pantry + Lane A only. Lane B is a later bolt-on, so
the lanes share nothing but the pantry shuttle; one lane can be down while the other cooks.

## Lane (coordinates relative to the lane centre line, x=0; y=0 at the drum tilt axis)
| Part | Position / size |
|---|---|
| Bowl drawer | tray top z=800; pour position y=-80, pickup position y=-480; front AND rear plates so the guard opening is closed at both ends of travel; open sink below the pour position catches drum rinse water when the drawer is out |
| Bowl | dia 200 x 70 |
| Drum (bought: Lestov LT-TGQ30J, 610 x 500 x 550, 5 kW) | drum dia 300 x 300 deep, tilt axis along X at y=0 z=1120, spins 0-40 rpm. Mouth size and exact axis height are NOT published: mounts are slotted, measure before cutting steel |
| Drum angles (mouth axis above horizontal, facing front) | pasta load +80, cook +35, pour -30, rinse-out -30 (the lowest the drum cooker tilts) |
| Boiler (bought: Bartscher 132260, 305 x 410 x 315, 3.4 kW) | rim z=1140, tank 240 x 300 x 200 deep, water line z=1040 |
| Flip basket | dia 150 x 150 deep with a dia 190 flared collar, on an arm turning about X on a stub axle at the lane side wall, y=+223 z=1210; 0 deg = in water (centre y=470 z=1030), 180 deg = upside down over the upright drum (centre y=-24 z=1390). Waits and drains at 35 deg: out of the water and clear of the shuttle. Two hard stops |
| Pasta carousel | 12 open-bottom cells on a fixed floor, ring centre y=270, mean radius 200, outer radius 260, floor z=1660, cells 120 high; one hole at y=470 with a slide gate; hinged lid with a safety switch that cuts the wheel motor's power directly, not through the computer; light sensor that counts each falling portion |
| Steam | slot extraction along the rear of the boiler, so steam is pulled away from the carousel |

## Pantry
| Part | Position / size |
|---|---|
| Fridge for liquids (bought: Dellware UR-24SS) | 600 x 597 x 860, on the floor |
| Fridge for toppings (bought: Dellware UR-15SS) | 375 x 597 x 860, stands BESIDE the machine: holds spare filled hoppers between services |
| Pumps P1-P7 | panel at the rear, z 1000..1350; a sensor on each tube sees when it runs empty |
| Augers S1-S7 | one identical module x7, pitch 85 along X, hopper 2 L, coil auger dia 50, discharge at the front, z about 1480, in an insulated box cooled by two frozen GN 1/3 cold plates (325 x 176 x 30, -3 C, 375 kJ each; about 45 W of heat gain, so about 4.5 h by calculation), swapped halfway |
| Waste tub | under the shuttle at x=-300, for toppings that can no longer be used |
| Shuttle | X rail at y=-230 z=1450, travel +/-660; carries the 7 pump nozzles and one weighed solids cup (1 L); outlet spout at y=-120 z=1330 |
| Controls | IP65 cabinet at the rear, touch screen at the front |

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
