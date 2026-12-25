# Mechanical concept, rev C

Companion to `spec.md` (same coordinates: X right, Y back, Z up, mm, front = staff side = -Y). This file says how the machine is meant to
be put together and what has to be measured before metal is cut. The 3D model has every part; this file explains the reasons.
Everything here comes from drawings and calculations. No part has been built.

## Overall

About 2.46 m wide with control box, handles and the second stop button, 1.06 m deep, 1.90 m high, about 675 kg.
From left to right: chilled counter with the cups, wet bay with the hot water bath and the sauce scale, cook head with funnel and bowl wheel
under it, control column. Behind all of them the loader on two horizontal rails. Around it a slot-profile frame with panes and three locked doors.
It stands under the kitchen's hood, next to hot tap water, a floor drain and its own circuits.
The waterproof plug box of the bath hangs outside on the back panel and sticks out about 105 mm: leave at least 150 mm to the wall.

185 made pieces (148 kinds, 239 kg), 57.5 m of slot profile in 65 pieces, 1000 bought pieces including every screw. The files are in `cad/`.

Food touches only stainless steel 1.4301, the cooker's drum, food-grade silicone hose, paper bowls, POM and PE-HD.

| Group | Weight | Main materials |
|---|---|---|
| Counter with rack, tray, fans | 105 kg | bought counter; rack halves 2 mm, cup tray 1.5 mm, carriers for cheese cups 1 mm stainless |
| Wet bay | 28 kg | shelf 4 mm, grid 2 mm, drip shield 1 mm, basket rest 1.5 mm on a 3 mm bracket |
| Sauce scale and pumps | 15 kg and more | platform 2 mm, scale arm 6 mm, nozzle block POM. Tomato pump head at the front right with its gear motor beside it, the three other pumps on a deck above |
| Half lids | 11 kg | 16 mm twin-wall polycarbonate, 12 mm stainless shafts, plastic bearings, 1.5 mm steel edges |
| Loader | 41 kg | two beams 40 x 80, 20 mm rails, mast plates and arm bracket 12 mm aluminium 6061 |
| Cup tool | 3.6 to 3.9 kg | 10 mm aluminium plates, paddles with 3 mm stainless blades |
| Cook head, stand, funnel, trough, wheel | 110 kg | posts 40 x 80, cooker trays 6 mm, funnel and trough 1.5 mm, deck 3 mm stainless, wheel 10 mm PE-HD |
| Frame, guards, doors | 275 kg | profile 40 x 40, sheets 1.5 mm stainless, panes 5 mm polycarbonate, corner plates 4 mm |
| Control column | 46 kg | cabinet 600 x 600 x 250, heat shield 1.5 mm stainless |

## 1. Chilled counter and rack

900 x 700 x 870 mm, bought, no holes drilled into it (hidden refrigerant lines; the gas may be R290 or R600a, which burn: read the type plate). The rack lifts out in two halves and holds 12 baskets or pans and 12 small cups.
Two 24 V fans hang under the cup tray in a duct that unhooks without tools. They blow cold air up along the back edge; it returns through slots at the front.
The narrowest place in the air path is 50 cm2. Whether enough air passes is not tested: do it with a logger in the cups, core and top layer.

Two half lids turn on 12 mm shafts at the left and right edge. Each has its own self-locking 24 V worm motor in front, under a small cover. Soft lips close the seam.

## 2. Wet bay

* **Bath** on a shelf that adjusts in height. The drawing assumes 270 x 420 x 370 mm including the control head, tank edge at Z 850. The head may stand at most
  60 mm above the tank edge, or the travelling tool touches it.
* **Grid plate** with two basket places. Overflow hose and drain go to the same line as the wash trough.
* **Overflow pipe:** stainless, 42.4 mm, held by two clips on its own plate at the frame. The hose from the drain tap is 125 mm long and pushed on 27 mm at each end.
  The drawing shows one worm clamp at each end; use two, there is room. The bath's shelf reaches under pipe and hose, so that a leak falls on the shelf.
* **Rest for used baskets:** up to 8 hot, wet baskets nest into each other here and drip back into the bath. Staff take the stack out through the wet door: lift it 20 mm, pull it to the front, with gloves. (The first layout needed about 30 cm, over the sauce hoses; those now run on the right of the stack.)
* **Basket handle:** a stainless hand tool, 630 mm from basket to grip end, hooks under both sides of a basket rim: one side first, then roll about 7 degrees. Lift until the rim is about 40 cm above the shelf (Z 1280),
  move towards the middle of the door (X 1062), then pull straight out. The basket passes above the hoses and drips there. It is drawn for a rim 5.5 mm high and does not fit one of 6.5 mm: measure a real basket first.
  It hangs outside on the left end at the back, hooks in a sheet-metal sleeve 1.05 m above the floor. If people walk close along that end, hang it on the kitchen wall instead.
* **Sauce jug** on its own scale at the front. The four nozzles stand on a bracket at the post, not on the scale.
* **Drip shield** between bath and drum, sloping back into the bay.

## 3. Loader and cup tool

* **X:** two rails on two 40 x 80 beams at the back. The upper one carries the weight and the belt drive. The lower one only steadies the mast; its carriages sit
  in slots, so it can never fight the upper one. Both must be parallel within 0.1 mm.
* **Z:** a bought screw module, 750 mm stroke, motor with holding brake. **Y:** a bought belt module, 500 mm stroke, with a drip tray under it.
* **Tool:** two side arms closed by a left/right-hand screw. Each arm ends in a paddle that turns; a hook below and a tab above the rim hold the cup upside down.
  The cup tips to the back. Rim play in the paddle about 0.4 mm.
* About 30 kg ride on X, 10 kg on Z.
* **Cable chains:** along X inside 21 x 50 mm, radius 63 mm, low at the back in its own tray; lift 14.4 x 30, radius 48; arm 14.4 x 30, radius 38.
  Only cables made for chains, at most 6.5 mm thick in the lift chain and 5 mm where they also run through the arm chain. The arm chain hangs above the cups: wipe it every day.

## 4. Cook head, funnel, trough, wheel

* The cooker stands on two trays between four 40 x 80 posts. The trays adjust so that the tilt axis ends up at Z 1225 whatever the real cooker measures.
* **Funnel:** the back wall leans forward over the outlet and the front is high, because the food leaves the drum forward and lumps run up the back wall.
  It pulls out to the front like a drawer.
* **Pour tube:** sits on the front of the wash trough. Trough at park (203 mm back) = tube under the funnel. Trough at wash = trough under the funnel, tube waits in front.
  So one drive does both, and wash water and food can never take the same way.
* **Bowls:** everything under the funnel sits 60 mm lower than first drawn, because the tests showed lumps leaving over the funnel's rear corners.
  A removable cover lies over all bowls except the one at the window, so that a lump cannot fall into another guest's bowl.
* **Wheel:** five pockets push paper bowls over a fixed steel deck; the bowl under the tube stands on a scale.

## 5. Strength, calculated

Limit set before calculating: 4 times the strength needed, and the bend in the last column. One part at a time.

| Part | Load used | Strength factor | Bend (limit), mm |
|---|---|---|---|
| Arm bracket | 9.9 kg | 22 | 0.10 (2) |
| Side arm of the tool | 3 x 910 g + 100 N + 1 kg | 9.1 | 0.37 (1) |
| Cooker tray | 30 kg + 100 kg on one tray | 4.1 | 0.09 (2) |
| Bath shelf | 4 x 25 kg | 5.6 | 0.32 (2) |
| Rest for baskets | 3.4 kg + 100 N | 4.9 | 0.05 (2) |
| Front post | 250 N pushed | 17.5 | 0.28 (2) |
| Upper beam, half lid | mast in the middle; 100 N | 18; 11 | rough estimates only, not a pass |

**Not proven, a machine builder has to check it:** welds, screws, slot nuts, vibration, fatigue, the whole cook stand, the total sag of slides + mast + arm at the
far front (aim 2 mm, measure it on the real slides), and the M8 screws of the cooker trays (about 2.2 kN pull per tray).
Tipping over: 250 N at 1.5 m height is about 7 times too little to tip the machine to the front, 8 times to the back.

## 6. Tight places

| Place | Gap |
|---|---|
| Sauce hoses at the counter's front right corner | about 1 mm |
| Closed window flap to the face of the bay | 2 mm |
| Tomato hose to the stack of used baskets | a few mm |
| Bath grid to paddle | about 3 mm |
| Open left arm to the counter's edge, back row | 4.9 mm |
| Pour tube to cleaning door, to window | 5 mm |
| Right arm to drip shield | 5.8 mm |
| Release cable of the cleaning door to the drip shield | about 2 mm |
| Magnets to the switches at both counter doors | 5 mm, set by gluing the magnet with the door shut |
| Small box for the limit relay, on top of the screen | drawn for a relay of at most 70 x 70 mm: choose the relay first, then the box |

The window flap and the wet door cannot both be fully open: close one before opening the other.

The aim was 15 mm for everything that moves in air. These places need a slow first run with a hand on the stop button.

## 7. Measure first, cut later

1. Cooker: mouth, casing, coil box behind it, height of the tilt axis, foot pattern, how far it tilts. The drawing was made from pictures and the manual.
2. Water bath: tank opening (at least 235 x 170 mm), height of the head above the tank edge.
3. GN 1/9 pans: rolled edge, and how much higher the stack gets with each nested basket (at least 12 mm).
4. Counter: corners of the opening, inner ledge.
5. Hole patterns of the lift and arm modules, load cells, fans, trough pusher.
6. Tomato pump head: size, bolt pattern and shaft are assumed (130 x 130 x 110 mm, 10 mm shaft). Measure it before the pump tray is cut.
7. Legs of the counter (38 mm assumed) before the two forks at the counter are cut.
8. Cable entries: one hole for M32 (the cooker's cable) and 17 for M25 are drawn, for inserts with one, three or four cables. Let the electrician choose the inserts before the holes are cut.
9. Door locks with cable release (Schmersal AZM 150): the drawing keeps 40 x 48 x 204 mm free, taken from search extracts. Check outline, fixing holes, cable adapter and whether the cable may be cut to 35 cm on the maker's drawing.
10. Bath: only 10 mm lie between the overflow rim and the edge of the tank. The upper level switch sits in this gap, waves may trip it.
11. Rim of the pasta baskets, before the basket handle is made.
12. Drill the 12 mm holes for the release cables into the two front posts before the frame is assembled.
13. Cooker: how much cooling air it needs and where it draws it in. The sheets under the cook head leave slots 8 mm wide, about 1100 cm2 in total.

## 8. Dangers that remain and need the safety engineer

* The bowl window has a flap that is locked while the wheel or the trough moves. Before that a light grid was planned; the drives would have had to stop within 0.074 s, so it was dropped.
* The lift brake must hold the arm with a full cup when the power is cut. Test it loaded.
* The drum is hot and steam comes out when the cleaning door is opened right after cooking.
* Hot, wet baskets are taken out by hand, with the long handle and gloves. They drip on the way.
* A dry drum gets dangerously hot within 2 to 3 minutes. The two cut-outs, the air for their lens and its pressure switch are calculated and drawn, not tested.
* How far the loader rolls after a stop is estimated. Measure it (test S15) before the unlocking time of the doors is fixed.
* A fire inside the enclosure: the nozzle, its pipe and the link to the hood system have to be planned by the fire contractor. Only a covered opening is drawn.
