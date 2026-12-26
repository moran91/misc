# Spice dispenser

Tap a recipe on a touch screen and it weighs out salt, sugar, paprika, oregano and basil, from 1/8 teaspoon.
Five spring augers driven by stepper motors pour into one bowl on a small scale.

**Status:** both programs compile and pass their tests on a PC. No hardware has been built yet, so build one tube first.

| Folder | What it is |
| --- | --- |
| `guide/index.html` | The full build guide: order list, drawings, wiring, calibration, fixes. Open it in a browser. |
| `firmware/dispenser` | Motors and scale. Board: MKS TinyBee, selected in Arduino IDE as "ESP32 Dev Module". No libraries needed. |
| `firmware/screen` | Touch screen. Board: "Waveshare ESP32-S3-Touch-LCD-4.3B", PSRAM "Enabled", partition "16M Flash (3MB APP/9.9MB FATFS)". Libraries: lvgl 8.4.0, ESP32_Display_Panel 2.0.0. |
| `firmware/screen/recipes.h` | Your spices and recipes. |
| `model3d` | Animated 3D model of the whole machine, true to size. Run `python3 -m http.server` in that folder and open http://localhost:8000. Uses three.js (MIT, licence in `lib`). |
| `model3d/assembly.html` | Animated 3D building guide: a person shows all 20 steps. Same server, open http://localhost:8000/assembly.html. |
| `test` | `test/run_tests.sh <lvgl 8.4.0 folder>` checks the dosing logic and the screens on a PC. |

Use the Arduino package "esp32 by Espressif Systems" version 3.2.1 for both. `proto.h` must be identical in both firmware folders.
`lvgl_v8_port.cpp` and `.h` come from the ESP32_Display_Panel examples (Espressif, see the licence at the top of each file).
