// ui.h - the touch interface. Uses only LVGL, so it also runs on a PC for testing.
#pragma once
#include <stdint.h>
#include "proto.h"

struct UiHooks {
  void (*send)(CmdMsg &m);                                   // transmit one message
  bool (*load)(int recipe, uint8_t eighths[NUM_CH]);         // saved changes, false = none
  void (*save)(int recipe, const uint8_t eighths[NUM_CH]);
};
void ui_init(const UiHooks &hooks);
void ui_status(const StatusMsg &s);        // call for every status message
void ui_tick(bool linked);                 // call about every 100 ms
void ui_format(char *out, int size, int eighths);   // 9 -> "1 1/8 tsp"
