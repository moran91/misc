# Pasta robot: machine specification (rev A)

Single source of truth for the 3D model, the control software and the order list.
Axes: X = operator's right, Y = towards the back wall, Z = up. Front of the machine is -Y. Units mm.

## What it does
Order in -> robot boils a pasta portion, builds the sauce in a heated tumbling drum, tosses, adds
cheese off the heat, pours into a bowl, slides the bowl out, rinses the drum. Staff only load
chilled ingredients, put an empty bowl in the drawer when they take a full one, and garnish
(fresh basil, schnitzel, shrimp and chicken stay by hand).

## Layout: three bolt-together modules, 1760 W x 1030 D x 1900 H
| Module | X range | Contents |
|---|---|---|
| Lane A | -880..-320 | boiler, flip basket, tumbling drum, pasta carousel, bowl drawer |
| Pantry | -320..+320 | 7 auger dispensers (chilled), 7 pumps, fridge for liquids, controls |
| Lane B | +320..+880 | identical to Lane A (not a mirror) |

Each module passes an 800 mm door. Stage 1 is Pantry + Lane A only. Lane B is a later bolt-on, so
the lanes share nothing but the pantry shuttle; one lane can be down while the other cooks.

## Lane (coordinates relative to the lane centre line, x=0; y=0 at the drum tilt axis)
| Part | Position / size |
|---|---|
| Bowl drawer | tray top z=800; pour position y=-80, pickup position y=-480; front AND rear plates so the guard opening is closed at both ends of travel; open sink below the pour position catches drum rinse water when the drawer is out |
| Bowl | dia 200 x 70 |
| Drum | belly dia 340, mouth dia 240, depth 260, tilt axis along X at y=0 z=1120, spins about its own axis 0-40 rpm; induction coil shell follows the tilt |
| Drum angles (mouth axis above horizontal, facing front) | pasta load +80, cook +35, pour -35, rinse-out -50 |
| Boiler (bought) | outer y 300..640, rim z=1140, well about 280 x 280 x 200 deep |
| Flip basket | dia 150 x 150 deep with a dia 190 flared collar, on an arm turning about X on a stub axle at the lane side wall, y=+223 z=1210; 0 deg = in water (centre y=470 z=1030), 180 deg = upside down over the upright drum (centre y=-24 z=1390) |
| Pasta carousel | 12 open-bottom cells on a fixed floor, ring centre y=270, mean radius 200, outer radius 260, floor z=1660, cells 120 high; one hole at y=470 with a slide gate; chilled lid |
| Steam | slot extraction along the rear of the boiler, so steam is pulled away from the carousel |

## Pantry
| Part | Position / size |
|---|---|
| Fridge for liquids (bought) | about 600 x 600 x 850, on the floor |
| Pumps P1-P7 | panel at the rear, z 1000..1350 |
| Augers S1-S7 | one identical module x7, pitch 85 along X, hopper 2 L, coil auger dia 50, discharge at the front, z about 1480, in a chilled insulated box |
| Shuttle | X rail at y=-230 z=1450, travel +/-600; carries the 7 pump nozzles and one weighed solids cup (1 L); outlet spout at y=-120 z=1330 |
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
1. Shuttle over a lane <-> that lane's basket above 20 deg.
2. Basket above 60 deg <-> drum not at the load angle.
3. Drawer in <-> drum rinse; drum pour <-> drawer in AND bowl present.
4. Any guard door open <-> all motion, induction, steam-side heater off (safety relay, not software).

## Buy, don't build
Boiler, induction drum unit and fridge are bought as finished certified appliances. A home-made
3.5 kW induction heater or water heater in a wet kitchen is not acceptable. Everything custom is
sheet metal, brackets, augers and motion.
