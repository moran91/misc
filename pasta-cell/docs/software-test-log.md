# Software test log

Honest log of what was tested on the simulated machine, what failed and what was changed. Everything here ran on a
computer only. No real drive, relay, scale or cooker has been connected to this software yet.

How it is tested: the control program runs unmodified. Every bought device is replaced by an emulator that answers real
Modbus RTU telegrams on a pseudo-terminal. Behind the emulators there is a world model (cups, food temperatures, water,
scales with noise, contactors and hard-wired interlocks). An independent monitor (`pasta_cell/sim/monitor.py`) judges the
*true* state of that world by the 14 rules of `docs/spec.md`; its limits are typed in by hand and not read from the
configuration. A simulated person does only what the screen tells them.

## Round 1: machine rev B (kit cup, sauces pumped into the drum)

Results of this round are valid for rev B only, they are listed because most of the found defects were in parts that rev C
still uses (recovery, wheel, journal, buses).

| Found by | What failed | Cause | Change |
|---|---|---|---|
| dish test | tool could not be turned upright while homing | own interlock refused it | rule for "homing" added |
| dish test | bowl weighed 10 g too heavy | scale zero taken while the wheel turned | zero is taken standing still between two places |
| monitor, rule 3 | "ready" light still on 30 s after the bowl was taken | light followed the journal | light goes off as soon as a hand was in; the wheel weighs again |
| fault matrix | tool could never be opened again after a stop with a cup in it | gripper position unknown after power loss | recovery decides by weight, then homes the tool |
| fault matrix | emergency stop while pouring: endless loop | keeper never learned that a bowl was taken | every place is in doubt until weighed; "no progress" supervisor added |
| monitor, rule 3 | window blocked for 20 min, old dish shown as ready | age counted from arrival in the window | counted from the pour |
| monitor, rule 3 | program killed: ready light on although the bowl was gone | light restored from the journal | nothing is ready before it was weighed again |
| fault matrix | power cut while tipping: cup lifted upside down | recovery lifted before it turned the cup | cup upright first, above the drum |
| monitor, rule 2 | dish poured into a bowl with 4 g of old film | tare tolerance too wide | bowl in a used place must match the usual weight closely |
| fault matrix | after "heater stuck on" a simple Start would have powered the cooker again | no lock-out | such faults stay locked until a technician presses "Repaired" |
| fault matrix | misleading alarms on a noisy bus | old inputs were taken as real | old inputs now lead to "no contact with ..." |
| review | world model let the thermostat contactor K1/K2 cut the heater only | spec: it cuts the whole cook head | world split into three supplies, software keeps the head powered while running |
| review | simulated bus delivered replies in one piece | emulator too kind | replies arrive byte by byte at the real speed |

## Round 2: rev C, one dish from order to bowl

First complete dish on the second attempt. What was wrong:

| What failed | Cause | Change |
|---|---|---|
| machine stopped itself after emptying the jug ("the jug stands below the nozzles") | interlock did not know that the jug had just been let go | interlock looks at the phase of the grip |
| record said 78 s in the bath, it was 74 s (rule 10; dangerous direction) | dip time ran on until the basket was weighed | time ends at the moment the lift starts |
| pasta basket lifted 45 s too early, then thrown away | heating forecast 30 % too short, power reduced too early near the goal | forecast starts from the thermometer reading; stored heat of the drum wall is calculated with the steam loss |
| cream 10 % short in the first dish after a clean jug | a dry jug keeps 3 to 9 g of sauce | first dose aims higher, inside the tolerance; the machine measures the film |
| pasta of the next dish was not put into the bath in advance | planning looked into the drum of the *previous* dish | fixed; two orders in a row now overlap (measured times: see "Final numbers") |
| 25 s lost per dish by shaking the drum | steam loss underestimated by 15 g | steam formula; shaking ends when nothing more comes |
| a dish was lost after the sauce was already hot because its cup ran out of time | planning margin shorter than the pipeline | a cup is planned only if it lasts 10 min plus its longest bath |

All six demo dishes then went through with 0 violations.

## Round 3: many orders in a row

First long runs (75 dishes, then 200) with light noise on the buses. The first one had 8 broken rules and 10 stops.

| Found by | What failed | Cause | Change |
|---|---|---|---|
| monitor, rules 3 and 10 | 5 g more cream than the recipe says, and the record did not say so | the film of the previous sauce stays in the jug and mixes with the new one | the machine calculates the film of every liquid, corrects the dose for it and records it |
| long run | overdose in the first dishes of a day (spice 21.8 g instead of 20 g) | gram per turn of a pump is only a guess until it has been measured | the first three doses go in with a careful first push |
| long run | "drum does not turn" although it turned (2x) | time without an answer on the bus counted as standstill; slower speed just before | time without an answer does not count, but only up to 2.4 s; the limit follows the slower speed |
| long run | "no cup" although two were there | the hot basket of a lost dish was planned for the next dish | cups that are under way are not planned |
| long run | stops because of single late answers | inputs were declared old after 0.6 s | work pauses while the inputs are old (never while the drum tilts or a pump runs); a stop comes after 1.0 s |

## Round 4: faults

| Found by | What failed | Cause | Change |
|---|---|---|---|
| fault matrix | crash in the program (caught, machine stopped): bus module dead while the drum was being filled | the basket had been given up while another part still waited for it | checked again after the wait |
| fault matrix | false alarm "thermometer shows 40 C, but the heat so far can only give 18 C"; dish thrown away | the heat model forgot that the drum wall is still hot from the last dish, and counted the food only when heating began | wall heat is kept (75 % of it counts), food counts from the moment it is in the drum |
| fault matrix | pasta thrown away because the sauce was hot 20 s later than forecast | power went down too early near the goal: the steam loss was not covered | steam loss is added to the heating power |
| fault matrix | **after a stop with the jug below the sauce nozzles the lift pushed the jug up against the nozzles, again and again** | homing always began with "up" | the journal knows that the tool is below the nozzles: 6 mm up, forward to the end position, back, then up |
| monitor, rule 11 | the repair above ran at the wrong place (above the drum) in one case | the note "below the nozzles" was not deleted after the jug had been lifted out | deleted; two new faults strike exactly at this place |
| monitor, rule 3 | a bowl nobody took was shown as "ready" a few seconds longer than 15 min | time counted from the end of the pouring | counted from its beginning |
| fault matrix | a good dish refused as "weight is off" after a restart in the middle | steam lost during the break was not counted | it is counted |
| fault matrix | jammed cup tool reported as "three cups not found" | drive alarm at the first millimetre was taken for "a cup is held" | reported as a jammed tool |
| fault matrix | message "the machine takes the next one" when the jug could not be picked up | general message for all cups | own message that names the jug |
| fault matrix | wrong message ("safety lock") when a drive had lost its position | the interlock answered before the position check | message says which axis lost its position or does not answer |
| fault matrix | a jug with a wrong weight cost an order | the order was given up at once | the screen asks for a clean jug; after three wrong jugs in a row the scale is blamed (`JUG_SCALE_WRONG`) |
| unit test | dose too big with a pump that delivers a third more than expected | fast part ended too late | the fast part watches the scale while the pump turns |
| fault matrix | broken scale reported as "safety lock" | error bit of the scale was not looked at first | own message (`SCALE_BROKEN`) |
| review | monitor, rule 13: it believed the program about when the machine was stopped | mistake in the monitor | a stop counts from the true motor contactor |
| review | the simulated person never called anybody for a counter that was too warm | mistake in the simulated person | corrected |
| fault matrix | a late answer was taken for the answer to the next question | nothing distinguishes the two in Modbus RTU | fixed in the bus layer, unit test |
| fault matrix | machine waited without a word for a hand sensor that was broken | no time limit | after 45 s the screen says so (`HAND_LONG`) |

## Round 5: settled layout, final food rules, chosen pumps

New positions, place E for used baskets, strokes in the bath, cup life by lid openings, bigger tomato pump behind a 5:1 gear.

| Found by | What failed | Cause | Change |
|---|---|---|---|
| monitor | a dish with 6.4 % too much tomato was served | only the sum of the sauces was compared | every liquid is checked for itself |
| long run | the 20 g/turn pump learned nonsense | a hose pump delivers in strokes; less than one turn says nothing | it learns only from pushes of one turn and 8 g or more |
| fault matrix | used basket landing on a stack nobody had taken out was called a lost cup | no message for it | `USED_BASKETS_BLOCKED` |
| long run | screen asked for the cups of all waiting orders at once | no limit | only the next four orders |
| fault matrix | "food stuck in the drum" although the dish had only steamed off | the expected weight did not count a long wait | steam during waiting and during a stop is counted |
| fault matrix | 6 g less cream than the recipe says | the jug was weighed before the zero of its scale was known | corrected as soon as the zero is known |
| fault matrix | loading could never be finished and nobody was told why | a dead relay module blocked the power-up | the page names the module |
| long run | good food thermometer called broken (2 of 100 dishes) | one lost answer was enough | only 6 s without any answer count |
| long run | four dishes ruined one after the other by two scales that disagreed | no memory | the machine stops after the second (`SCALES_DIFFER_AGAIN`) |
| fault matrix | after the repair of a scale the machine could never start again | the old zero was still expected | button "Scale repaired (technician only)" |
| fault matrix | drifting jug scale: "bring a clean jug" for four hours | every jug was blamed, never the scale | after the third jug the scale is blamed |
| long run | up to 12 of 112 dishes lost because the cheese cup ran out of lid openings in the middle of a dish | putting the empty cup back opens the lid a second time, and loading warms the air | both are planned; the dish is given up before it is cooked, not after |
| fault matrix | program error stop when a dish was given up with the jug already lifted | the jug was to be lifted twice | fixed, unit test |

## Round 6: last faults before the full matrix

| Found by | What failed | Cause | Change |
|---|---|---|---|
| **monitor, rule 2** | **food poured where no bowl stood, or into two bowls stuck together** (bowls taken away while the dish was cooking) | the bowl had been weighed minutes earlier | the bowl is weighed again right before the drum tips |
| **monitor, rule 4** | **a heater that did not switch off heated an empty and a standing drum; the machine blamed the thermometer** | the program could see the heat only through the food | new input "current relay on the cooker" (22.7): 1.5 s after "heat off" the whole cook head loses its power, and only a technician can release it |
| **monitor, rule 2** | **frozen angle sensor: after the third Start the drum had tilted so far that the food ran into the trough** | every Start tried to tilt again, blindly | the program counts blind tilting as real tilting and stops for the technician before food could run out (`TILT_BLIND`) |
| **monitor, rule 11** | **angle sensor slipped by 6 degrees: the loader went in although the drum was not at LOAD** | the program tilted the drum until the sensor was right again | a jump that no motor can make is recognised, locked for the technician (`ANGLE_SLIPPED`) |
| monitor, rule 4 | sauce boiled nearly dry while it waited for a basket, over several stops | the waiting time started again after every Start | it counts from the first time the sauce was hot; `DRIED_OUT` ends it in any case; a waiting sauce is kept at 76 C instead of 89 C |
| fault matrix | food thermometer 20 C too low: overheated wall, dish lost, then the next one | a reading of -14 C was accepted | nothing below -4 C is believed |
| fault matrix | tool came down on a basket that had slipped out of it (hot water) | the stroke in the bath was not checked | the basket is weighed while it hangs in the water |
| fault matrix | after "basket not found" the machine looked for it again after every Start, although it had been taken out | the journal still had it in the bath | the screen asks "Is place B1 empty?" |
| dish trace | basket thrown away although the sauce was hot 1 s later | forecast wrong by -30 to +29 s, depending on the thermometer of the simulated machine | the forecast learns this difference |
| fault matrix | "thermometer shows wrong values" after a very hot dish | the hot wall had warmed the wash water | it rinses once more and looks again before it says so |
| fault matrix | contradicting lid switches were reported as "safety lock" | the interlock answered first | `LID_SWITCHES` |

Two judgements of the monitor were changed in this round, both are visible in `docs/fault-table.md`: food that runs out of a drum
which sinks by itself (broken tilt) is reported as "ran out", not as "poured into the trough" - only while the tilt motor is off;
and the simulated scale now feels a basket that hangs in the water.

## Round 7: safety review (window flap, two permits, pump supply, teaching)

The light grid of the bowl window was replaced by a flap with a guard-locking switch, and the protection circuits changed. New in the
program: `pasta_cell/flap.py`. New in the simulated machine: flap, bolt, K5 and K7 in series, feedback contacts, pumps on the 24 V branch, key
and enabling switch. The faults for the hand sensor were replaced by nine faults of the flap.

| Found by | What failed | Cause | Change |
|---|---|---|---|
| matrix, "bus silent for 0.4 s" | the wheel turned 2.5 times too far and too fast, then "blocked" | the flap had been unlocked for less than one scan: the wheel drive had lost its supply and its settings, and nobody had seen it | the switch is not believed for 0.6 s after the magnet was switched off, and the settings of the wheel drive are checked before every move |
| matrix, "bus silent for 0.4 s" | "the drum does not turn" although it turned | two marks of the turning sensor passed unseen in the pause | heat off at once as before, but the machine stops only if no mark follows within 1.5 s; within 0.5 s if the cooker still takes current |
| matrix, "window torn open during a move" | stopped with an interlock message | after the interruption the trough started again just when the drum tilted | trough and wheel wait for the end of the tilt before they start again |
| matrix, "window switch stays closed" | "no contact with the bowl wheel drive" | the program believed the stuck contact, but the hardware had cut the wheel | the wheel counts as without power as soon as the unlock relay is on; the message now names the window |
| matrix, "window switch stays closed" | the screen kept on asking to close a closed window | "open" was only forgotten after a change of the stuck contact | it is forgotten when both contacts say closed |
| matrix, "bowl scale drifts" | **the machine never came to an end** (four simulated hours): fetch a bowl, weigh it, "it has changed by 9 g", fetch a bowl again | the new second weighing before the pour had no limit | after three bowls in a row the scale is blamed (`SCALE_RESTLESS`) |
| matrix, "drive z restarts" | program error stop when the cups were to be loaded | calculated with a height that nobody knew any more | stops with "position unknown" |
| 300 dishes, 2 % rule | a bowl that is more than 2 % light after the second turn was still served up to 5 % | the weight that is to be expected was thought to be known less exactly | follows the specification now; of 300 good dishes none was more than 0.9 % light |
| matrix, "drum sags slowly" | "ran out beside the trough", "spilled" | a tilt that does not hold empties the drum whatever a program does; trough and tilt have no power while the machine is stopped | reported by the monitor as what it is, accepted only for this fault |
| matrix, "power cut with a used basket" | good dish refused, 10 g light | the steam during the power cut can only be guessed | the guessed amount may be missing in addition, up to 5 % |
| test of the monitor | test run never ended | the bus code waited for late answers on a port that was closed already | it gives up when neither data nor time goes on |
| 300 dishes, rule 8 | "cup used 55 min after its lid stood open" | mistake of the simulated machine: the lid was shut for its switch (1.5 % open) but not for the clock of the monitor (1 %) | same limit for both; the program now counts 58 s instead of 60 s as "too long" |
| matrix, "bus silent for 0.4 s" | silence of 2 s instead of 0.4 s | mistake of the test: the line came back only after the scan had ended | the silence ends by the clock |
| monitor, rule 12 | "the lid stays open" while the machine was stopped with two stuck contactors | wrong judgement of the monitor: it only asked whether the 24 V branch had power | it asks whether the machine is switched on |

Reaction times measured in the simulation: a drum that stops while heating loses its heat after 1.3 s and its supply after 3.0 s (limit in rule 4:
3 s with heat); if the contact of the heat relay is welded as well, the heat permit cuts the supply after 2.0 s. A welded heat relay alone is
cut 1.5 s after the heat should have been off.

## Round 8: second danger check (stop in two steps, door locks, pump door, sauce hoses, overflow, heat angle)

What changed in the machine is in section 5 of `docs/spec.md`. New in the program: the drives brake before their supply is cut, and the doors
are unlocked only when all drives have reported that they stand, or 2 s after the cut (`Power.scan`, `Power.at_rest`); the loader parks over the
closed half of the counter before a door is unlocked; moving by hand only with everything closed; the pump door; draw-back of the sauce out of the
warm part of the hoses; the program "Clean the sauce hoses" and its limit of 240 minutes; high water in the bath; no heat below 25 degrees;
the morning comparison of the two infrared sensors. The key switch and the enabling switch are gone.

New in the simulated machine: quick-stop inputs, 48 V that drop 0.5 s after the stop, drives that coast 1.0 to 1.9 s without supply, the timer of
the door locks, the pump door, hoses with sauce, water and air in them, the second level switch, the angle below which the pot sensor sees nothing.
New in the monitor: doors unlocked while something moves or the 48 V are on, loader parked above the place where people reach in, heat
below 25 degrees, sauce that stands in a warm hose for more than 5 minutes or gets into a jug after 25 minutes there, hoses in use for more than 255 minutes, pumps
ordered to turn with their door open, fresh water or a further basket into a bath that cannot run over.

| Found by | What failed | Cause | Change |
|---|---|---|---|
| **matrix, emergency stop in the cleaning program** | **hot rinse water was dosed as sauce**: the suction hoses hung in the bucket, and after the next Start the machine went on cooking (the food thermometer noticed it) | the rinse counted as begun only when the pumps turned, not when the person was asked to move the hoses | it counts as broken off from the first moment on; no dish starts before a complete rinse |
| matrix, pump door left open | the machine waited for ever: 240 g of tomato in the jug, and nobody was asked to change it | a dose that is broken off before it is noted counted as "nothing in the jug" | the scale of the jug decides; such sauce goes away through the drum |
| matrix, three faults | good dish refused, "the record has a gap" | the stop came between the last dose and the draw-back; the dose was in the jug, but not in the record | recorded before the draw-back |
| dish trace | gnocchi thrown away, sauce boiled for 9 minutes while a second basket was heated | weighing the sauce takes 100 to 163 s now instead of 34 to 81 s, the plan still counted on 90 s | planned liquid by liquid |
| matrix, cup slips out of the tool | "the jug stands on its scale" although it had fallen down | the scale was not asked again | `CUP_LOST` when the scale is empty |
| matrix, cup tool jammed | "a cup hangs in the tool and the machine does not know which one", then "a cup has fallen" when the person had taken it out | wrong message, and the weight was still watched | `CUP_STUCK_IN_TOOL`; after a Start the machine looks first what hangs in the tool |
| unit test | the end of the program left the motion permit on until its relay fell off by itself | the drives have to brake first now | the program waits for that, at most 0.5 s, and opens the permit |
| unit test | "bring a clean jug" stayed on the screen after it had been brought | notes were refreshed only while the machine was running | deleted with the button |
| **matrix, "cream pump drive dead"** | **doors unlocked while a pump still turned** | the pumps were not among the drives that are asked whether they stand | after a stop with a pump running the doors wait the full 2 s after the supply has gone |
| matrix, dish lost with 4.2 g salt water instead of 3 g | half a turn of the pump without any weight counted as "the hose is empty", and the pump went on to fill it | a hose pump delivers in strokes, one per roller | only two turns without weight mean an empty hose; near the end of a small dose the pump stops earlier |
| matrix, "relay module 24 dead" | "something is in the way above the used baskets" although the place was empty, and a person was called twice | the basket stood in its place, the work waited for the dead module, and the scale at the arm showed no weight | the height at which the weight went away decides |
| matrix, "bus noise" | "the jug scale is broken" although it only did not answer | one message for both | `DEVICE_LOST` when it does not answer |
| matrix, "bath gets cold" | the technician was called again and again for a bath that was warming up after the repair | the time limit for warming up counted on | the message comes only when the water does not get warmer |
| review | nobody would notice that the quick stop of a drive does not work until the day it matters | the locks of the doors wait for it, but nothing was said | the program measures how fast the drive still is at the end of a stop and calls for the technician (`DRIVE_NO_BRAKE`) |

Judgements of the monitor that were made more exact in this round:

* A loader that does not brake can run into the cook-head zone without power. No program can hold it. From then on it may only go out again.
* After a mains failure nothing can brake the drives, so they may coast for 2 s, as after a cut supply.
* A dish that had to wait for many minutes loses 80 g of steam and more. The program can only calculate that, and was up to 15 % wrong. A good dish then
  looks more than 2 % too light, is refused, and staff are called to look into the drum. The rule stays as it is; the tests accept this answer only for such dishes.
* A belt that has jumped is invisible for every sensor of the machine. The ways of wet baskets (rule 5) and the lane at the cook head (rule 11) are judged
  by the position that the drives report. The true position was up to 12 mm beside it.
