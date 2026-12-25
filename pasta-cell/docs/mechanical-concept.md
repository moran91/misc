# Mechanical concept, rev B

> The machine is now rev C. This file is being updated; where it disagrees with `spec.md`, `spec.md` is right.

Companion to `spec.md` (same coordinates: X right, Y back, Z up, mm, front = staff side = -Y). This file says how the
machine is meant to be put together. Positions used by the software are in `spec.md` section 3; if the build needs another
number, change it there and in `config/machine.yaml` too.

## Overall

About 1.66 m wide, 0.98 m deep, 1.80 m high. Left: chilled counter. Right: cook head on its own stand, bowl wheel under it.
Behind both: the loader on two horizontal rails. Around it: aluminium slot-profile frame with clear guards.
It stands under the kitchen's existing hood (steam), next to a hot-water tap, a floor drain and its own electric circuit.

Food only ever touches stainless steel 1.4301, the cooker's drum, food-grade silicone tube, paper bowls and POM or PE-HD.
All made food parts come off without tools or with thumb screws and fit in a dishwasher.

## 1. Chilled counter (bought, unchanged)

900 x 700 x 870 mm, glass hood taken off, no holes drilled in it (hidden refrigerant lines). It keeps its own feet and docks to the
frame with two locating forks and two clamps, so it can be pulled out for cleaning and repair. Sauce containers stand in its cabinet;
the hoses come up through a notch in the rear right corner of the cup rack.

Cup rack: 2 mm stainless plate, about 824 x 528, with 12 openings for GN 1/9 pans and 12 for finish cups, bent down 40 mm at the edges so it
rests on the opening's inner ledge and holds the cup rims at Z 830. Lifts out in two halves.

## 2. Loader

* **X:** two horizontal 40x80 profiles at the back, front faces at Y 890, centre heights about Z 1000 and Z 1620. On each a 20 mm profile rail, 1500 long.
  The upper one has two carriages and carries the weight and the HTD-5M belt drive (motor at the right end, 90 mm per turn).
  The lower one only steadies the mast against tipping; its carriage is bolted through slots so it can never fight the upper rail.
* **Mast:** a 12 mm aluminium plate on those carriages. On it a bought ball-screw module (750 stroke, lead 10, motor with holding brake).
  The module stands to the RIGHT of the cup centre (about +110 mm) and its slide faces LEFT, so that the forward arm can run beside it and reach back to Y 830.
* **Y (forward arm):** a bought belt module, about 700 long, clamped to the Z slide. It reaches from about Y 830 to Y 200 and stays above Z(TCP) + 25 mm at the bottom.
  Below it a bent stainless drip tray over its full length, because it travels above open cups.
* **Cup tool:** see section 3.
* Hard end stops and end sensors on all axes. Cable chains: X at the back, Z beside the mast, Y on top of the arm.
* Loads: tool 3.5 kg + cup 0.9 kg, 0.45 to 0.55 m in front of the Z slide; everything riding on X about 25 kg.
  Aim: less than 2 mm sag at the cup between empty and full, less than 1 mm between front and back row.

## 3. Cup tool

* Tool plate (10 mm aluminium, about 200 wide x 85 high), its lower edge 25 mm above the paddle axis, its front 105 mm behind it. It hangs on the Y slide through a single-point load cell, so
  every cup is weighed before and after pouring.
* On its front a short mini rail (about 260 long) with two carriages, each carrying one side arm. A left/right-hand trapezoidal screw moves both arms
  together, 12 mm per side. The screw is self-locking.
* Side arms: 8 mm aluminium, from the carriage forward and down to the paddle axis; outside of the arm at most 85 mm from the centre.
* Paddles: 3 mm stainless, one per side, on a 10 mm shaft in sealed flanged bearings. Each has a 45 mm long hook (6 mm deep) that goes under the cup's flange and a tab above
  the flange, so the cup cannot fall out when it is upside down. The 1.5 mm lead-in makes up for small position errors.
* The left paddle is driven by a toothed belt inside a closed cover along the left arm; the geared motor sits at the back on the same arm's carriage. The right paddle turns freely.
* Nothing of the tool may be inside a circle of 100 mm radius around the axis behind and above the cup, nor inside 160 mm in front and above: that is where the cup swings.

## 4. Cook head and stand

* Bought drum cooker 630 x 500 x 550, left control box about 150 wide, right post about 60, drum axis about 367 from its left edge (so it stands at X 953..1583), pivot about 370 above its base (all assumed, from photos).
  Its hand lever is removed. Its spray gun stays for the daily clean.
* Stand: 40x40 / 40x80 profile frame, four posts at about X 960 and 1600, Y 30 and 640, two support beams under the cooker's left and right feet with the middle left open for the funnel.
  Support beams adjustable +-60 mm in height. Posts bolted to the main frame and standing on their own feet.
* Funnel: 1 mm stainless, hangs in two hooks between the support beams, comes out to the front. Top Z 985, outlet dia 150 at Z 855.
* Wash trough: 1.5 mm stainless tray about 300 x 230 x 85 deep, on two plastic slide rails, moved 280 mm to the left by a 24 V linear actuator. Outlet with a flexible hose to a fixed drain funnel with an air gap.
  Its bottom has a drip edge all round so nothing runs down onto a bowl.
* Nozzle block (POM) for five sauce tubes at X 1436, Y 190, Z 1465 and wash spray nozzle at X 1204, Y 170, Z 1465, both on one bracket that lifts off. Infrared sensor beside the nozzle block, behind a small air-purged tube.

## 5. Bowl wheel

* Deck: 3 mm stainless at Z 680 on the stand. Wheel: 10 mm PE-HD disc with 5 open pockets for 184 mm bowls on a 170 mm radius, 25 mm above the deck, on a vertical shaft with a 5:1 geared motor under the deck. The disc lifts off.
* Pour point: a 120 mm round platform on a load cell, 0.5 mm above the deck level, with chamfered edges so the bowl slides on and off.
* Hand-off window in the front guard at the next station, about 230 x 170 mm, with a tunnel that keeps fingers away from the wheel pockets behind, and a light grid.

## 6. Frame, guards, hygiene

* 40x40 profile, posts at the outer corners and between counter and cook head; six levelling feet; bolted to the wall or floor against tipping.
* Clear 5 mm polycarbonate front, sides, back and top over the counter. The top above the drum is open for steam, with the edge at least 1.8 m high.
* One loading door in front of the chilled counter with a coded safety switch. While it is open nothing moves and nothing heats.
* Pump panel: stainless plate behind the right rear corner of the counter (X 880..1000, Y 600..760, Z 880..1200), five pumps on it, easy to open for changing tubes.
* Control cabinet: outside the wet area, on the right end of the frame, at least 300 mm above the floor. Water valve, flow sensor and drain at the back of the stand, never above the cabinet.

## 7. What must be measured on the real cooker before any steel is cut

1. Pivot height above its feet. 2. Pivot to drum mouth. 3. Outer diameter of the casing at the mouth. 4. Lowest point of the coil box and of the motor end
with the drum at +60, +25, 0 and -45 deg. 5. Rear-most point during the swing. 6. Distance drum axis to left and right foot. 7. Free opening between the feet.
8. Time to tilt from -45 to +60 deg. 9. How the knobs work inside (potentiometer, switch or encoder).
