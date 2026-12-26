// proto.h - messages between the screen and the dispenser (ESP-NOW, wireless).
// This file must be IDENTICAL in both sketch folders.
#pragma once
#include <stdint.h>

#define PAIR_CODE     0x5A17   // change this number in BOTH sketches if a neighbour builds one too
#define RADIO_CHANNEL 1
#define NUM_CH        5        // number of spices / motors

enum MsgType : uint8_t {
  MSG_PING = 1,      // screen -> dispenser, every 500 ms: "I'm still here"
  MSG_START,         // screen -> dispenser: run this recipe
  MSG_STOP,          // screen -> dispenser: stop now
  MSG_JOG,           // turn one auger by value (eighths of a turn, negative = backwards)
  MSG_CAL_ZERO,      // empty platform -> remember zero
  MSG_CAL_WEIGHT,    // known weight on platform, value = grams x 100
  MSG_CAL_FLOW,      // run 10 turns into the cup, learn grams per turn
  MSG_CAL_SPOON,     // value 0: remember the weight now; value 1: one level teaspoon was added, learn grams per tsp
  MSG_STATUS = 50    // dispenser -> screen, 5 times a second
};

enum State : uint8_t { ST_IDLE = 0, ST_BUSY, ST_RUNNING, ST_DONE, ST_ERROR };

enum Err : uint8_t {
  ERR_NONE = 0,
  ERR_NO_SCALE,      // HX711 not answering
  ERR_NO_CUP,        // no cup on the platform
  ERR_CUP_MOVED,     // weight dropped or jumped: cup lifted or bumped
  ERR_NO_FLOW,       // auger turns but nothing arrives: empty or stuck
  ERR_TOO_HEAVY,     // would overload the load cell
  ERR_STOPPED,       // STOP pressed
  ERR_LINK_LOST,     // screen went silent during a recipe
  ERR_BAD_CAL,       // calibration numbers make no sense
  ERR_BAD_RECIPE
};

#pragma pack(push, 1)
struct CmdMsg {
  uint16_t code;
  uint8_t  type;
  uint8_t  ch;                 // spice number 0..4 for JOG / CAL_*
  int16_t  value;
  uint16_t job;                // new number for every command, so repeats are ignored
  uint8_t  eighths[NUM_CH];    // START: amount of each spice in 1/8 teaspoons
};

struct StatusMsg {
  uint16_t code;
  uint8_t  type;
  uint8_t  state;
  uint8_t  err;
  uint8_t  ch;                 // spice being dispensed / that failed
  uint16_t job;                // last command accepted
  float    cupGrams;           // live weight on the platform
  float    target[NUM_CH];     // grams wanted
  float    got[NUM_CH];        // grams delivered
  float    gPerTsp[NUM_CH];
  float    gPerRev[NUM_CH];
};
#pragma pack(pop)
