# Safety: what can go wrong and what is meant to prevent it

This is a first draft for the machine safety engineer and the electrician. It is not an approval. Nobody
should work beside the running machine before both have signed.

| Danger | Meant to prevent it | Left to check on the real machine |
|---|---|---|
| Hand caught by basket or shuttle | Doors with safety switches; opening one cuts motor power by relay, not by software | Stop time of each axis |
| Bowl drawer pushes or pinches someone: it comes out 400 mm at waist height by itself | It goes in only after the green button beside it is pressed; it stands still while the wheel's lid is open; if it meets something on the way in it opens again, and within 3 seconds it stops pushing | Set the motor current so that it pushes with 75 N (7.5 kg) at most, and measure it with a spring scale. Unlimited it is about 190 N by calculation. Gaps around the opening under 6 mm |
| Hand caught by the pasta wheel while loading | Its lid has its own safety switch, safety relay and contactor, which cut that motor's power without the computer. Testing showed that software alone is not enough here: one stuck switch and the wheel turned | Open the lid while it turns, 20 times |
| Machine moves by itself after a stop | The safety relay needs its own reset button. After that nothing moves until someone presses start or reset on the screen; the same after switching on. Motors then look for their start position slowly, basket first | Stop it in every position and watch what moves |
| Someone reaches down from the step while loading the wheel | The top is closed with screwed covers over basket, shuttle and drum | Try to reach them with a 1 m stick |
| Machine tips over | Four wall brackets, two on each lane | Pull hard on the top rail; the anchors must suit your wall |
| Basket arm falls when power is cut | Worm gearbox, two hard stops | Worm gears can slip back: hang the full wet basket and cut the power. If it moves, add a brake |
| Scald from boiling water, steam, hot sauce | Closed front, steam pulled off at the back, basket drains over the boiler | Splash test with water first |
| Drum pours with no bowl | Two sensors must agree that an empty bowl is there and the drawer is in | Dark, clear and wet bowls |
| Boiler runs dry: steam and pasta take about 5 of its 7 litres in an hour | One float keeps it topped up through a valve. A second, lower float cuts the heating contactor without the computer; the program also turns the heating off and starts no new pasta | Test by closing the tap. Ask Bartscher whether the boiler has its own dry-run cut-out: I have not confirmed one |
| Boiler overflows with boiling water | The valve closes after 60 seconds (about 1 litre) even if the float sticks; the main valve closes when the machine stops | A valve that sticks open is **not covered**: fit an overflow, or a tray with a drain |
| Burn while emptying or cleaning the boiler: from the front it is 800 mm deep, behind the hot drum | Nothing yet. **Open point** | Lead the boiler's drain to a tap you reach from outside. Until then: machine off, one hour to cool, thermometer under 45 C |
| Electric shock, wet kitchen | Earth bond, 30 mA breaker, IP66 cabinet, 24 V for everything within reach | Electrician's measurement report |
| Computer freezes or a cable breaks | Watchdog relay cuts power within 2 seconds | Pull each cable while it runs |
| Fire: oil or cheese on the drum wall | Wall limit 140 C; a thermometer that stops changing stops the lane. **Not enough alone:** on shiny steel an infrared thermometer can read a 300 C wall as about 150 C | Matt black heat-proof patch for the thermometer to look at. Do not buy a drum cooker without its own over-temperature cut-out with manual reset, confirmed in writing |
| Fire spreads inside: the closed top keeps the hood's fire suppression out, and the steam fan sucks up grease | Washable grease filter in front of each fan. **Suppression inside is an open point** | Ask the hood company for a nozzle in each lane |
| Fall while loading the pasta wheel at 1.78 m, about every 20 minutes | Fixed non-slip step, 400 to 500 mm high, with a handrail | Never a loose stool: the bowl drawer comes out at the same place |
| Finger in a feeder during the bench test (about 140 N) | Stop button that cuts its 24 V supply, grid over the hopper, 120 mm tube on the outlet | The feeder starts again by itself after a jam: press stop before you reach in |
| Food too cold when served | Lane stops if the dish does not reach 80 C | Probe thermometer, 5 of each dish |
| Cold ingredients get warm | Over 5 C for 15 minutes: no new orders and an alarm | Logger in both fridges for 3 days in summer heat |
| Food kept too long: pasta in the wheel above the boiler, sauce standing in the tubes | Nothing in the program yet. **Rule for staff:** load the wheel for 30 minutes at most, throw away what is left in it after an hour, flush sauce tubes at every break longer than an hour | Measure the temperature in the wheel and in a tube; a food-safety adviser sets the limits |
| Dirt left in the machine | Hoppers, spirals and topping cup lift out. **The basket is held by two screws**, so cleaning it needs a tool today | Swab test after cleaning, by a food lab |
| Metal or plastic in the food | Food-grade steel and tubes, tubes changed every 200 hours | Certificates for the spirals and tubes: **missing today** |

## Allergens
All dishes share one drum per lane, one shuttle cup and one basket. A rinse is not an allergen clean.
**Milk, eggs, wheat, chestnuts and whatever nuts are in your pesto can be in every dish.** Say so on the menu. Do not
promise a nut-free or milk-free dish from this machine: cook those by hand in a clean pan.

## Rules to clear up in Israel before buying
I have not checked these against the current law. Ask the authority or a professional.
- Business licence and Ministry of Health: does a new cooking machine need approval or a new plan?
- Licensed electrician for the three-phase connection; the electricity company if you need more power.
- Water authority: which backflow device, fitted by a licensed plumber.
- Safety at work: guards and a written risk assessment for a machine you build yourself.
- Insurance: tell your insurer before the first run. A self-built machine may not be covered.
- Kashrut, if it applies to you: milk and meat share the same drum here.
