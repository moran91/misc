# Robot arm, or something else?

Short answer: **not an arm.** A turning, tilting induction drum does the cooking, a hot-water bath heats the pasta, and a simple three-axis loader moves the cups.
An arm would work too, but it costs more, needs more room and does not make a single dish faster.

## Why cooking decides, not moving

The drum is the slowest station. For each dish it has to heat the sauce, mix, pour and be rinsed. The loader waits for it most of the time.
In the computer tests the whole machine makes about 9 dishes an hour when the same dish is repeated, and about 6 with 12 different dishes in random order, because people then have to put in cups about once per dish. Whether the loader moves at 0.5 or at 2 metres per second changes almost nothing. A second drum would nearly double the output; a faster arm would not.
The first design heated the cold pasta in the drum as well. That made the drum even slower and left cold cores, so the pasta moved to a water bath
(numbers in `../sim_physics/test-log.md`).

## The four ways to do it

| | A. Collaborative robot arm + bath + drum | B. Three-axis loader + bath + drum (chosen) | C. Buy a complete cooking robot | D. Bath + drum + sauce pumps, person loads |
|---|---|---|---|---|
| What moves the cup | 6-joint arm on a pedestal, bought gripper | two rails, a lift, a forward arm, a purpose-made cup tool | built-in ingredient boxes | a person, about 20 s per dish |
| Reach | the stations are about 1.55 m apart from the first cup to the drum. A 5 kg arm with 922 mm reach cannot get to all of them, so it takes the next size (1400 mm, 10 kg) | made to measure | not needed | not needed |
| Price of the moving part, without VAT | arm from 8,199 EUR, gripper 1,715 to 3,215 USD, hand panel about 800 USD, plus pedestal and washable cover | rails, lift, forward arm, motors, cable chains and cup-tool parts: about a fifth of that (December 2026 prices) | from about 40,000 USD for a premium model | 0 |
| Room | swings over open food and into the walkway, needs its own fence | stays inside the outline of the counter | its own cabinet | none |
| Cleaning | needs a washable cover (protection class IP54, not made for grease and steam) | motors sit behind and above the food; tool parts go into the dishwasher | per maker | easiest |
| Who can repair it | supplier | any machine shop, standard parts | supplier | anyone |
| Effort to set up | least mechanics, more programming and safety work | most mechanics | least | small |
| Good when | recipes and layout change every month, or no machine builder is available | one kitchen, fixed menu, many dishes | high volume, budget for it, service contract | testing the idea, or low volume |

The closest real example points the same way: TechMagic's pasta robot in Tokyo heats the pasta in water, cooks in four turning pans and loads them with a three-axis robot.
It makes up to about 90 meals an hour.

## What would change the decision

* **No machine builder nearby:** take A with the 10 kg arm. Cook head, bath, pumps, cups, bowl wheel, software and tests stay the same; only the loader is swapped.
* **Fewer than about 30 pasta dishes a day:** stay at the cooker alone, loaded by hand. It does the stirring work for a small part of the money. (D would first need a safe loading place outside the guard. The machine body of B without its loader is not that.)
* **More than about 100 a day:** two drums under the same loader, before anything else.

## How the numbers were found

* Reach: positions from `spec.md`. For the shorter first design the smallest possible distance from shoulder to wrist was searched over all mounting places:
  866 mm in the best one, against 922 mm of the 5 kg arm. The final layout is 360 mm longer.
* Prices: dealers' pages or search results of December 2026, without shipping, customs and VAT.
* Times: `../sim_physics/test-log.md` and the software test log.
* Real example: [The Spoon on TechMagic](https://thespoon.tech/a-robot-powered-pasta-restaurant-in-tokyo-is-just-the-beginning-for-startup-techmagic/),
  [MONOist](https://monoist.itmedia.co.jp/mn/articles/2206/30/news053.html).
