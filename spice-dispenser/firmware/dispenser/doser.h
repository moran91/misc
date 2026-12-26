// doser.h - the dispensing logic. Plain C++ with no Arduino code, so the same
// file is tested on a PC (see ../../test/sim_test.cpp).
//
// How one spice is measured:
//   1. weigh the cup
//   2. turn the auger most of the way, using the learned grams-per-turn
//   3. stop, wait, weigh, turn a little more ... until the target is reached
//   4. turn back a quarter turn so nothing dribbles out later
// If the auger turns and no weight arrives, shake it loose, then give up safely.
#pragma once
#include <math.h>
#include <stdint.h>
#include "proto.h"

struct DoserHal {
  virtual ~DoserHal() {}
  virtual void  turn(uint8_t ch, float revs, float rpm) = 0;  // blocking; does nothing once aborted()
  virtual bool  weigh(float &grams) = 0;                      // blocking, settled average; false = no scale
  virtual uint8_t aborted() = 0;                              // ERR_NONE, ERR_STOPPED or ERR_LINK_LOST
  virtual void  progress(uint8_t ch, float gotGrams) = 0;
};

struct Config {
  float gPerTsp[NUM_CH] = {6.0f, 4.2f, 2.3f, 1.0f, 0.7f};     // salt, sugar, paprika, oregano, basil
  float gPerRev[NUM_CH] = {0.73f, 0.51f, 0.28f, 0.12f, 0.085f};  // first guess, learned later
  bool  flowKnown[NUM_CH] = {false, false, false, false, false};  // true after "Calibrate flow"
};

struct Tuning {
  float bulkRpm     = 45;      // speed for the first big move
  float fineRpm     = 20;      // speed for the small top-up moves
  float bulkPart    = 0.75f;   // first move aims for this part of the target
  float finePart    = 0.65f;   // each top-up aims for this part of what is missing
  float minPulse    = 1 / 16.0f; // smallest move, in turns
  float backoff     = 0.25f;   // reverse after each dose, in turns
  float tolGrams    = 0.01f;   // stop when within this many grams...
  float tolPart     = 0.03f;   // ...or within this part of the target
  float minCup      = 5.0f;    // less than this on the platform = no cup
  float maxLoad     = 150.0f;  // never load a 200 g cell beyond this
  float stuckRevs   = 2.5f;    // this many turns with almost nothing arriving = stuck
  int   maxShakes   = 3;
  float tinyDose    = 0.3f;    // below this many grams, average 3 weighings instead of 1
};

class Doser {
 public:
  DoserHal &hal; Config &cfg; Tuning t;
  Doser(DoserHal &h, Config &c) : hal(h), cfg(c) {}

  // Whole recipe. target[]/got[] are filled in as it goes. Returns ERR_NONE or the reason it stopped.
  uint8_t run(const uint8_t eighths[NUM_CH], float target[NUM_CH], float got[NUM_CH], uint8_t &failCh) {
    float total = 0;
    for (int i = 0; i < NUM_CH; i++) {
      target[i] = eighths[i] / 8.0f * cfg.gPerTsp[i];
      got[i] = 0; total += target[i];
    }
    failCh = 0;
    if (total <= 0) return ERR_BAD_RECIPE;
    float w;
    if (!hal.weigh(w)) return ERR_NO_SCALE;
    if (w < t.minCup) return ERR_NO_CUP;
    if (w + total > t.maxLoad) return ERR_TOO_HEAVY;
    for (int i = 0; i < NUM_CH; i++) {
      if (!eighths[i]) continue;
      failCh = i;
      uint8_t e = dose(i, target[i], got[i]);
      if (e) return e;
    }
    return ERR_NONE;
  }

  uint8_t dose(uint8_t ch, float target, float &got) {
    float start, w;
    got = 0;
    const int looks = target < t.tinyDose ? 3 : 1;
    if (!weighAvg(start, looks)) return ERR_NO_SCALE;
    const float tol = fmaxf(t.tolGrams, t.tolPart * target);
    const float gpr = cfg.gPerRev[ch];
    float turned = 0;                 // forward turns that should have moved spice
    float sinceProgress = 0, markGot = 0;
    int shakes = 0; bool shook = false;

    hal.turn(ch, t.backoff, t.fineRpm);                       // undo the last back-off
    // Until the flow has been calibrated the guess can be off by 2x, so start small.
    const float bulk = cfg.flowKnown[ch] ? t.bulkPart : 0.35f;
    float move = bulk * target / gpr, rpm = t.bulkRpm;
    // A big first move is split so an empty jar is noticed early.
    while (true) {
      if (uint8_t a = hal.aborted()) { retract(ch); return a; }
      move = fminf(fmaxf(move, t.minPulse), 4.0f);
      hal.turn(ch, move, rpm);
      turned += move; sinceProgress += move;
      if (!weighAvg(w, looks)) return ERR_NO_SCALE;
      if (uint8_t a = hal.aborted()) { got = w - start; retract(ch); return a; }
      float now = w - start, delta = now - got;
      if (now < -0.5f || delta < -0.5f || delta > 3.0f * move * gpr + 1.5f) { retract(ch); return ERR_CUP_MOVED; }
      got = now;
      hal.progress(ch, got);
      float missing = target - got;
      if (missing <= tol) break;

      if (got - markGot >= 0.25f * sinceProgress * gpr) { sinceProgress = 0; markGot = got; shakes = 0; }
      else if (sinceProgress >= t.stuckRevs) {
        if (shakes++ >= t.maxShakes) { retract(ch); return ERR_NO_FLOW; }
        shake(ch); shook = true;
        sinceProgress = 0; markGot = got;
      }
      // keep the big move going until its share is delivered, then go gently
      float bulkLeft = bulk * target - got;
      if (bulkLeft > 0.15f * target) { move = bulkLeft / gpr; rpm = t.bulkRpm; }
      else { move = t.finePart * missing / gpr; rpm = t.fineRpm; }
    }
    // learn from every decent-sized dose that went smoothly
    if (!shook && got > 0.25f && turned > 0.75f) {
      float seen = got / turned;
      if (seen > 0.4f * gpr && seen < 2.5f * gpr) cfg.gPerRev[ch] = 0.8f * gpr + 0.2f * seen;
    }
    retract(ch);
    return ERR_NONE;
  }

  // Run 10 turns into the cup and learn grams per turn.
  uint8_t calibrateFlow(uint8_t ch) {
    float a, b;
    if (!hal.weigh(a)) return ERR_NO_SCALE;
    if (a < t.minCup) return ERR_NO_CUP;
    hal.turn(ch, t.backoff, t.fineRpm);
    for (int i = 0; i < 10; i++) {
      if (uint8_t e = hal.aborted()) { retract(ch); return e; }
      hal.turn(ch, 1.0f, t.bulkRpm);
    }
    if (!hal.weigh(b)) return ERR_NO_SCALE;
    retract(ch);
    float g = (b - a) / 10.0f;
    if (g < 0.01f || g > 10.0f) return ERR_NO_FLOW;
    cfg.gPerRev[ch] = g;
    cfg.flowKnown[ch] = true;
    return ERR_NONE;
  }

  void shake(uint8_t ch) {            // quick back-and-forth to break a bridge above the auger
    for (int i = 0; i < 12; i++) { hal.turn(ch, -0.06f, 120); hal.turn(ch, 0.06f, 120); }
    hal.turn(ch, -0.75f, 60); hal.turn(ch, 0.75f, 60);
  }
  bool weighAvg(float &g, int looks) {
    float sum = 0, w;
    for (int i = 0; i < looks; i++) { if (!hal.weigh(w)) return false; sum += w; }
    g = sum / looks; return true;
  }
  void retract(uint8_t ch) { hal.turn(ch, -t.backoff, t.fineRpm); }
};
