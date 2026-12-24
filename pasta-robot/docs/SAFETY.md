# Safety: what can go wrong and what is meant to prevent it

This is a first draft for the machine safety engineer and the electrician. It is not an approval. Nobody
should work beside the running machine before both have signed.

| Danger | Meant to prevent it | Left to check on the real machine |
|---|---|---|
| Hand caught by basket, shuttle or drawer | Doors with safety switches; opening one cuts motor power by relay, not by software | Stop time of each axis; gaps around the drawer opening under 6 mm |
| Hand caught by the pasta wheel while loading | Its lid has its own safety switch, which cuts that motor's power directly. Testing showed that software alone is not enough here: one stuck switch and the wheel turned | Open the lid while it turns, 20 times |
| Machine moves by itself after a stop | After a stop nothing cooks until someone presses reset. Motors then look for their start position slowly, basket first | Stop it in every position and watch what moves |
| Basket arm falls when power is cut | Worm gearbox, two hard stops | Worm gears can slip back: hang the full wet basket and cut the power. If it moves, add a brake |
| Scald from boiling water, steam, hot sauce | Closed front, steam pulled off at the back, basket drains over the boiler | Splash test with water first |
| Drum pours with no bowl | Two sensors must agree that an empty bowl is there and the drawer is in | Dark, clear and wet bowls |
| Boiler runs dry | The bought boiler's own dry-run cut-out; level sensor stops the lane | Test by draining it |
| Electric shock, wet kitchen | Earth bond, 30 mA breaker, IP66 cabinet, 24 V for everything within reach | Electrician's measurement report |
| Computer freezes or a cable breaks | Watchdog relay cuts power within 2 seconds | Pull each cable while it runs |
| Fire: oil or cheese on the drum wall | Wall limit 140 C; a thermometer that stops changing stops the lane; the drum maker's own over-temperature cut-out, which must work without this computer | Kitchen hood with grease filter and fire suppression stays above it |
| Food too cold when served | Lane stops if the dish does not reach 80 C | Probe thermometer, 5 of each dish |
| Cold ingredients get warm | Over 5 C for 15 minutes: no new orders and an alarm | Logger in both fridges for 3 days in summer heat |
| Dirt left in the machine | Every part that touches food comes off without tools | Swab test after cleaning, by a food lab |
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
