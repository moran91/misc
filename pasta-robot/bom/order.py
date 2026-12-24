"""The order list. Run it to write order_list.csv and order_list.json.

qty = (bench test, pantry + lane A, lane B). ref = row in kitchen_raw.json (k...) or electronics_raw.json (e...).
Prices are per piece, before shipping and import VAT, from pages seen on 24 Dec 2026.
"""
import csv
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
RATE = {"ILS": 1.0, "USD": 3.32, "EUR": 3.56, "GBP": 4.34}      # Bank of Israel 18 Dec 2026; GBP is an estimate
RAW = {f[0] + r["id"]: r for f in ("kitchen", "electronics") for r in json.load(open(HERE / f"{f}_raw.json"))}
G = ["Cooking", "Dosing", "Motion", "Computer and cables", "Sensors", "Safety and power", "Water and air"]

# group, name, ref, qty, price, currency, what to check before paying, {link overrides}
ROWS = [
 (0, "Induction drum cooker, 300 mm drum, 5 kW: Lestov LT-TGQ30J", "k1a", (0, 1, 1), 2146, "USD",
  "Do not pay yet. Get four answers in writing: remote control over RS485/Modbus with the register list, motor tilt from +90 (at least +80) to -30 degrees by remote, turning while it pours, CE certificate, 230 V 50 Hz. Price is a guess from a similar ChefMax machine; Lestov shows none.", {}),
 (0, "Pasta boiler, 7 L, 3.4 kW, 230 V: Bartscher 132260", "k2", (0, 1, 1), 333.53, "EUR",
  "7 L is only about 97 mm of water in this tank, so check that a 220 g portion is covered. The deeper GGM 11 L model is the backup.", {}),
 (0, "Pasta basket, steel, 150 mm: Cooksmill 117174", "k3", (1, 1, 2), 12.99, "GBP", "The handle is cut off and the collar welded on by the metal shop. One is a spare.", {}),
 (0, "Under-counter fridge for sauces, 150 L: Dellware UR-24SS", "k4", (0, 1, 0), 3250, "ILS", "The tubes leave through a hole in the back or side: ask the seller where it is safe to drill.", {}),
 (0, "Narrow fridge for cheese and toppings, 82 L: Dellware UR-15SS", "k5", (0, 1, 0), 2800, "ILS", "Holds filled hoppers and spare toppings. It stands beside the machine: there is no room for it underneath. Must hold 2 to 5 C in a hot kitchen.", {}),
 (0, "Cold plate GN 1/3, -3 C, for the topping box: Lineoplus EUP-1303-040", None, (0, 4, 0), 15.24, "EUR", "Two in the box, two in your freezer; swap them halfway through the evening. By my estimate two plates last about 4 hours. Price seen for the -21 C version; use only the -3 C one, colder plates freeze the toppings.",
  dict(url="https://www.linum.eu/en/gastro/isothermal-containers/eutectic-plates-lineoplus/cold-eutectic-plates/lineoplus-eutectic-plate-gn1-3-3-c-green-325x176x30mm-eup-1303-040")),
 (0, "Steel food pans GN 1/3, 150 mm deep, with lids", "k8d", (1, 7, 0), 13.0, "GBP", "Standard size. Buy locally: any restaurant supply shop has them.", {}),

 (1, "Sauce pump, up to 1.5 L/min: Kamoer DIP1500, RS485 version", "e8a", (1, 3, 0), 277.45, "USD", "For cream, tomato, pesto and spice paste. Choose the RS485 version and ask for a food-contact certificate for the tube. The tube lasts about 200 h: order spares.", {}),
 (1, "Small pump for brine and oils: Kamoer DIPump550, RS485 version", "e8c", (1, 2, 0), 320, "USD", "Price is my estimate (seen between 206 and 434 USD). Choose the B146 or B163 tube, not the standard one, and BPT material for the oils.", {}),
 (1, "Steel spiral 46 x 230 mm for toppings: Startec 64763205", "e15a", (1, 6, 0), 57.3, "EUR", "A farm-machine spare part with no food-grade statement. Good for the bench test; ask for the steel grade before using it with food you sell.", {}),
 (1, "Topping motor: StepperOnline iCL42-RS08", "e6a", (1, 6, 0), 83.81, "USD", "", {}),
 (1, "5:1 gearbox for the topping motor: MGL17-G5", "e6b", (1, 6, 0), 13.75, "USD", "", {}),
 (1, "Weighing cell 3 kg: Kern CP 3-3P1", "e9a", (1, 0, 0), 60, "EUR", "", {}),
 (1, "Weighing converter: Seneca Z-SG3", "e9b", (1, 0, 0), 196, "EUR", "", {}),
 (1, "Opener for the topping cup and the pasta gate: PA-01, 24 V, 2 inch", "e14c", (0, 2, 1), 114.99, "USD", "One for the cup, one per pasta carousel.", {}),
 (1, "Tube-empty sensor: XKC-Y26A-PNP, 24 V", None, (1, 6, 0), 12.6, "USD", "Order the A model for small tubes and the 24 V PNP version. Listings say it fits tubes of 3 to 10 mm; the 11 mm sauce tube may need the standard Y26.",
  dict(url="https://www.keyestudio.com/collections/sensor/38.html?Sort=3d", fallback_url="https://robu.in/?p=1150798")),

 (2, "Motor with built-in control: StepperOnline iCL57-RS23", "e5", (0, 4, 3), 94.55, "USD", "Shuttle, plus basket, carousel and drawer in each lane.", {}),
 (2, "Worm gearbox 30:1 for the basket arm: NMRVS30-G30-D11", "e7a", (0, 1, 1), 34.02, "USD", "The motor is stronger than this gearbox: limit the motor current to 45% and fit the hard stops.", {}),
 (2, "Sleeve 11 to 8 mm for that gearbox: RV30-K11-D8", "e7b", (0, 1, 1), 3.45, "USD", "", {}),
 (2, "Output shaft 14 mm for that gearbox: RV30-AS", "e7c", (0, 1, 1), None, "USD", "No price seen.", {}),
 (2, "Chain wheel 20 teeth, 06B-1, stainless", None, (0, 2, 2), 33.40, "GBP", "Two per lane, between the gearbox and the basket axle. Comes with a small hole: the metal shop bores it to 14 and 20 mm.",
  dict(url="https://www.bearingrevolution.co.uk/06b_1-20-s~s-pilot_bore-sprocket-_-stainless-steel-9212", fallback_url="https://www.ebay.com/itm/123171865803")),
 (2, "Stainless chain 06B-1, 5 m box: Renold", None, (0, 1, 0), 139.10, "GBP", "Each lane needs only 48 links (46 cm), so a local shop that sells it by the metre is cheaper. Add one 06B-1 connecting link per lane.",
  dict(url="https://uk.rs-online.com/web/p/roller-chains/0643628", fallback_url="https://norelem.co.uk/en/Machine-and-plant-construction/22000/Chains-sprockets/Roller-Chain-1x-stainless-steel/p/22212-0380732525")),
 (2, "Sealed stainless bearing 20 x 32 x 7 mm: S6804-2RS", None, (0, 2, 2), 11.70, "USD", "Two for each basket axle.",
  dict(url="https://www.lily-bearing.com/products/s6804-2rs/", fallback_url="https://uk.rs-online.com/web/p/ball-bearings/8937458")),
 (2, "5:1 gearbox for the carousel: StepperOnline EG23-G5-D8", None, (0, 1, 1), 40.07, "USD", "Made for 8 mm shafts, like the iCL57.",
  dict(url="https://www.omc-stepperonline.com/ple-series-planetary-gearbox-gear-ratio-5-1-backlash-15-arc-min-for-8mm-shaft-nema-23-stepper-motor.html",
       fallback_url="https://oyostepper.com/goods-894-PLE-Series-Planetary-Gearbox-Gear-Ratio-5-1-Backlash-15-arc-min-for-8mm-Shaft-Nema-23-Stepper-Motor.html")),
 (2, "Shuttle rail with belt, 1500 mm travel: FUYU FPB45", "e13a", (0, 1, 0), 450, "USD", "Shown from 263 USD; long travel costs more, so 450 is my estimate. Ask for a version without motor that takes an 8 mm shaft.", {}),
 (2, "Bowl drawer rail, 500 mm travel: LA5-23LL483-500", "e13b", (0, 1, 1), 171.21, "USD", "Not splash-proof: it sits behind a cover.", {}),

 (3, "Control computer: Raspberry Pi 5, 8 GB", "e1a", (1, 0, 0), 799, "ILS", "", {}),
 (3, "Its power supply, 27 W", "e1b", (1, 0, 0), 70, "ILS", "", {}),
 (3, "Touch screen 15.6 inch: Waveshare", "e1c", (1, 0, 0), 717, "ILS", "Not waterproof: it needs a sealed frame.", {}),
 (3, "USB to 4 isolated RS485 lines: Waveshare", None, (1, 0, 0), 101, "ILS", "",
  dict(url="https://piitel.co.il/shop/industrial-usb-to-4-ch-rs485-converter-b-isolated-ch344l-multi-system/", fallback_url="https://www.waveshare.com/usb-to-rs485-422.htm")),
 (3, "32 switched outputs: Waveshare Modbus Relay 32CH", "e3a", (0, 1, 0), 62.99, "USD", "", {}),
 (3, "16 inputs that count pulses: ICP DAS M-7051D", None, (0, 1, 1), 145, "GBP", "Must be the M model (Modbus), not the I model. The counting is needed to see each pasta portion fall.",
  dict(url="https://oksa.co.uk/product/m-7051d-16-ch-isolated-dry-wet-di-module-with-led-display-using-dcon-and-modbus-protocols/",
       fallback_url="https://zoro.com/icp-das-rs-485-remote-io-module-m-7051-m-7051/i/G900491431")),
 (3, "0-10 V outputs for the boilers: Waveshare Analog Output 8CH (B)", "e3c", (0, 1, 0), 19.99, "USD", "Order the (B) version. If the boiler keeps its own thermostat dial, this is not needed.", {}),
 (3, "Temperature input module, 4 channels: Seneca Z-4RTD2-SI", "e4a", (0, 1, 0), 200, "EUR", "", {}),
 (3, "Rail base for the Seneca modules", "e4b", (1, 0, 0), 26, "EUR", "Carries the weighing and the temperature module.", {}),

 (4, "Temperature probe PT100, steel", "e4c", (0, 3, 1), 47.73, "GBP", "Two fridges and one per boiler.", {}),
 (4, "Infrared thermometer: DFRobot TC01, RS485", "e10", (0, 2, 2), 129, "USD", "Per lane: one looks at the drum wall, one at the food. Reads shiny steel too low, so the wall needs a matt patch.", {}),
 (4, "Position sensor M12: Omron E2B-M12LS04-M1-B1", "e14a", (0, 5, 4), 29.6, "USD", "Each motor's start position, so it can find itself again after a stop. Add an M12 cable for each.", {}),
 (4, "Float switch, steel, for hot water: Deeter 60 series", None, (0, 2, 2), 120, "USD", "Two per boiler, on a bracket over the rim so that nobody drills into it: one keeps the water level, one cuts the heating when it is low. Sizes cost 94 to 151 USD; 120 is my guess. Ask for one rated for boiling salt water.",
  dict(url="https://www.deeterelectronics.com/us/?p=181", fallback_url="https://uk.rs-online.com/web/p/float-switches/8668128")),
 (4, "Light sensor M18: Lanbao PR18S-BC40DPO-E2", "e14b", (0, 3, 3), 35.81, "USD", "Per lane: bowl there, bowl empty, pasta portion falling.", {}),

 (5, "Safety relay: Omron G9SE-401 DC24", "e11a", (0, 1, 0), 173.36, "USD", "One relay stops the whole machine.", {}),
 (5, "Watchdog relay: Finder 83.01.0.240.0000", None, (0, 1, 0), 74.13, "USD", "Set it to mode WD, 2 seconds. It is meant to cut motor and heating power if the computer freezes. Do not swap it for a normal delay timer: that one can stay on for ever.",
  dict(url="https://tameson.com/products/finder-83-series-multifunction-timer-relay-16a-24-240v-83-01-0-240-0000", fallback_url="https://www.buerklin.com/en/p/finder/time-relays/83-01-0-240-0000/27G461")),
 (5, "Small safety relay for the wheel lid: Omron G9SE-201 DC24", None, (0, 1, 1), 102.90, "GBP", "One per lane. The lid switch only gives it a signal; the relay and a contactor cut the motor. Farnell showed a 20 week wait and prices differ a lot, so ask two sellers.",
  dict(url="https://uk.farnell.com/omron/g9se201/safety-relay-dpst-no-24vdc-5a/dp/2812046", fallback_url="https://www.digikey.co.uk/en/products/detail/omron-automation-and-safety/G9SE-201/7495167")),
 (5, "Emergency stop button: Schneider XB5AS8444", "e11b", (1, 1, 1), 38.48, "USD", "One for the bench test, which later goes on the pantry, and one on each lane.", {}),
 (5, "Lit push button, green, 24 V: Schneider XB5AW33B5", None, (0, 2, 1), 25.35, "EUR", "One beside each bowl drawer: it lights when the machine needs an empty bowl, and the drawer waits for the press. One as reset button for the safety relay.",
  dict(url="https://www.buerklin.com/en/p/schneider-electric/actuators-signal-elements-and-front-elements/xb5aw33b5/05P3347", fallback_url="https://uk.rs-online.com/web/p/push-button-switches/6096344")),
 (5, "Safety switch, steel, washable: IDEM LMC", "e11c", (0, 4, 2), 112.72, "GBP", "First four: Lane A's door, both pantry doors, the wheel's lid. Then Lane B's door and lid. Its contacts are for signals only (one old catalogue says 0.2 A): wire them to a safety relay, never straight to a motor.", {}),
 (5, "Contactor 25 A, 24 V coil: Schneider LC1D25BD", "e11d", (1, 3, 4), 488, "ILS", "Four per lane: two in a row for motors and heating, one for the wheel's motor, one for the boiler's heating. The first one serves the bench test's stop button.", {}),
 (5, "Leakage breaker 30 mA, 4-pole 40 A: Schneider A9R21440", "e11e", (0, 1, 0), 289, "ILS", "The electrician chooses the final type. Induction heaters may need type F or B.", {}),
 (5, "Power supply 24 V, 480 W: Mean Well NDR-480-24", "e12a", (1, 1, 1), 424.2, "ILS", "", {}),
 (5, "Steel control cabinet, 800 x 600 x 250 mm, IP66", None, (0, 1, 0), 220, "GBP", "Ask Erco or Otomatic for this size locally. The 600 x 400 cabinet I first found is too small.",
  dict(url="https://uk.rs-online.com/web/p/wall-boxes/1833505", fallback_url="https://www.erco.co.il/b2c/arvn-mtkt-200-400-600-plth.html")),

 (6, "Water valve 24 V, hot water: Tameson ST-SA012S080E", "k6a", (0, 3, 2), 97.19, "USD", "Two per lane, for the drum rinse and for topping up the boiler, and one main valve that is meant to close when the machine stops.", {}),
 (6, "Rinse nozzle: Spraying Systems B1/4HH-SS6.5", "k6b", (0, 1, 1), None, "USD", "Price on request.", {}),
 (6, "Mixing valve for rinse water: Caleffi 521", "k6c", (0, 1, 0), 164.97, "USD", "US thread. Buy the G 1/2 version from a local plumbing shop.", {}),
 (6, "Backflow preventer: Caleffi 573", "k6d", (0, 1, 0), 71.1, "USD", "Let the plumber choose and fit the type the water authority accepts.", {}),
 (6, "Food tube 9.5 x 12.7 mm, 15 m reel: Tygon A-60-F", "k8a", (1, 0, 0), 119.85, "USD", "", {}),
 (6, "Steam fan 125 mm: Vortice CA 125 MD", "k7", (0, 1, 1), 707, "ILS", "For steam only, behind a washable grease filter. The kitchen hood stays above the machine.", {}),
]

# No link to order from: a person has to look at the kitchen or quote from drawings.
LOCAL = [
 ("Steel frame, panels, topping hoppers, pasta carousel, basket arm, bowl drawer", "Stainless steel workshop, 304 food grade, from the cut lists in the 3D model. Ask for one price for the pantry, lane A and lane B's empty frame with its doors and covers, which holds the pantry up from the start, and one for the rest of lane B."),
 ("Clear guard door panes, polycarbonate, sizes in the 3D model's Build it list", "Any plastics cutter near you. 5 mm thick, and polycarbonate only: acrylic and glass can shatter."),
 ("Fixed step for loading the pasta wheel", "The workshop, or a ready-made one. The wheel is loaded at 1.78 m, about every 20 minutes at full pace: 400 to 500 mm high, non-slip, with a handrail. No loose stool."),
 ("Washable grease filter in each steam duct", "Kitchen ventilation shop. Ask the same person how the hood's fire suppression can reach inside the machine: its closed top keeps it out today."),
 ("Wiring and mains supply", "Licensed electrician. One lane needs about 8.4 kW, the full machine about 17 kW, so a three-phase supply."),
 ("Water, drain and backflow", "Licensed plumber."),
 ("Safety check before first use with staff", "Machine safety engineer: risk assessment, guards, stop times."),
 ("Small parts", "M10 wall anchors that suit your wall, M12 cables, cable glands, terminals, fuses, 24 V fused outlets, food-grade silicone, tube fittings: about 1,500 to 2,500 ILS (my estimate)."),
]

READY = [
 ("Future Chef K9 ProMax-2", "https://futurechef.hk/europe", "Quote only", "The closest to this design: two drums, automatic ingredient dispensing, four sauce lines, 10 kW three-phase. The maker shows a carbonara and says it ships worldwide. Not confirmed: CE, self-cleaning, pasta boiling, support in Israel."),
 ("Next Robot Al Dente", "https://nextrobot.com/al-dente", "Quote only", "Made for pasta, with its own cooling, 7 kW. A US product: no sign yet of CE, 50 Hz or service in Israel."),
 ("Botinkit Omni", "https://www.robotlab.com/store/chefbot-cooking-robot/", "43,000 to 48,500 USD", "A general stir-fry robot with automatic feeding and cleaning. Bigger and dearer than this job needs."),
]


def rows():
    for i, (g, name, ref, qty, price, cur, check, over) in enumerate(ROWS):
        raw = RAW.get(ref, {}) if ref else {}
        yield {"id": i + 1, "key": ref or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40], "group": G[g], "name": name, "bench": qty[0], "lane_a": qty[1], "lane_b": qty[2],
               "price": price, "currency": cur, "ils": None if price is None else round(price * RATE[cur]),
               "url": over.get("url") or raw["url"], "backup": over.get("fallback_url") or raw.get("fallback_url") or "",
               "opened": raw.get("status") == "OPENED", "check": check}


if __name__ == "__main__":
    out = list(rows())
    tot = {s: sum(r[s] * (r["ils"] or 0) for r in out) for s in ("bench", "lane_a", "lane_b")}
    json.dump({"rows": out, "local": LOCAL, "ready": READY, "totals": tot, "rate": RATE},
              open(HERE / "order_list.json", "w"), ensure_ascii=False, indent=1)
    with open(HERE / "order_list.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["No.", "Group", "Item", "Qty bench test", "Qty pantry + lane A", "Qty lane B", "Price each", "Currency",
                    "About ILS each", "Link", "Backup link", "Page opened?", "Check before paying"])
        for r in out:
            w.writerow([r["id"], r["group"], r["name"], r["bench"], r["lane_a"], r["lane_b"], r["price"], r["currency"],
                        r["ils"], r["url"], r["backup"], "yes" if r["opened"] else "no, seen in search results", r["check"]])
    print(len(out), "rows", tot)
