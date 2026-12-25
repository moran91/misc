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
| monitor, rules 3 and 10 | 35 g cream instead of 30 g, and the record did not say so | the film of the previous sauce stays in the jug and mixes with the new one | the machine calculates the film of every liquid, corrects the dose for it and records it |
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
