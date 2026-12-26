// Runs the real dispensing logic (firmware/dispenser/doser.h) against simulated spices.
// The spice behaviour is an ASSUMPTION, not a measurement of a real machine.
//   g++ -O2 -std=c++17 sim_test.cpp -o sim_test && ./sim_test
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>
#include <algorithm>
#include "../firmware/dispenser/doser.h"
static std::mt19937 rng(7);
static float N(float s) { return s > 0 ? std::normal_distribution<float>(0, s)(rng) : 0; }
static float U() { return std::uniform_real_distribution<float>(0, 1)(rng); }

struct Sim : DoserHal {
  float trueGpr[NUM_CH] = {0.75f, 0.52f, 0.25f, 0.10f, 0.07f};
  float lump[NUM_CH]    = {0.15f, 0.15f, 0.30f, 0.35f, 0.35f};   // unevenness per quarter turn
  float bridge[NUM_CH]  = {0.0f, 0.0f, 0.03f, 0.03f, 0.03f};     // chance per turn that a bridge forms
  float stock[NUM_CH]   = {500, 500, 500, 500, 500};
  float noise = 0.006f, driftRate = 0.0008f;                      // grams, grams per sqrt(second)
  float cup = 45, drift = 0, slack[NUM_CH] = {0, 0, 0, 0, 0};
  bool stuck[NUM_CH] = {}, scaleOk = true; uint8_t abortCode = ERR_NONE;
  int weighs = 0, liftAt = -1, stopAt = -1; float turnedAll = 0, secs = 0, turnedAtStop = -1;
  void turn(uint8_t ch, float revs, float rpm) override {
    if (abortCode) return;
    secs += fabsf(revs) / rpm * 60 + 0.1f; 
    if (revs < 0) { slack[ch] = std::min(0.75f, slack[ch] - revs);
      if (rpm > 100 && stuck[ch]) { if (U() < 0.12f) stuck[ch] = false; } return; }
    float use = std::min(slack[ch], revs); slack[ch] -= use; revs -= use; turnedAll += revs;
    while (revs > 1e-5f) {
      float q = std::min(revs, 0.25f); revs -= q;
      if (U() < bridge[ch] * q) stuck[ch] = true;
      float g = trueGpr[ch] * q * std::max(0.0f, 1 + N(lump[ch] / sqrtf(q / 0.25f)));
      if (stuck[ch]) g *= 0.03f;
      g = std::min(g, stock[ch]); stock[ch] -= g; cup += g;
    }
  }
  bool weigh(float &g) override {
    if (!scaleOk) return false;
    secs += 1.3f; drift += N(driftRate * sqrtf(1.3f)); weighs++;
    if (weighs == liftAt) cup = -10; if (weighs == stopAt) { abortCode = ERR_STOPPED; turnedAtStop = turnedAll; }
    g = cup + drift + N(noise); return true;
  }
  uint8_t aborted() override { return abortCode; }
  void progress(uint8_t, float) override {}
};
static int fails = 0;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL line %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)
static const char *NAME[] = {"salt", "sugar", "paprika", "oregano", "basil"};

static void accuracy(float noise, bool print, float worstP95[NUM_CH][4]) {
  const int dose[4] = {1, 2, 8, 24};
  if (print) printf("\nscale noise %.0f mg\n%-8s %6s %8s %9s %9s %7s %7s\n", noise * 1000, "spice", "tsp", "target g", "mean err", "95%% err", "secs", "failed");
  for (int c = 0; c < NUM_CH; c++) for (int d = 0; d < 4; d++) {
    std::vector<float> err; double sum = 0, secs = 0; int bad = 0; const int n = 600;
    for (int i = 0; i < n; i++) {
      Sim s; s.noise = noise; Config cfg; Doser D(s, cfg);
      cfg.gPerRev[c] = s.trueGpr[c] * (1 + N(0.12f)); cfg.flowKnown[c] = true; s.slack[c] = 0.25f;
      uint8_t e8[NUM_CH] = {}; e8[c] = dose[d]; float tg[NUM_CH], got[NUM_CH]; uint8_t f;
      float before = s.cup; if (D.run(e8, tg, got, f)) { bad++; continue; }
      float real = (s.cup - before) / tg[c] - 1; err.push_back(fabsf(real)); sum += real; secs += s.secs;
    }
    std::sort(err.begin(), err.end()); float p95 = err[size_t(err.size() * 0.95)]; worstP95[c][d] = p95;
    if (print) printf("%-8s %6.3f %8.3f %8.1f%% %8.1f%% %7.0f %6.1f%%\n", NAME[c], dose[d] / 8.0, dose[d] / 8.0 * Config().gPerTsp[c], 100 * sum / err.size(), 100 * p95, secs / err.size(), 100.0 * bad / n);
    CHECK(bad <= n / 50, "%s %d/8 gave up %d of %d", NAME[c], dose[d], bad, n);
  }
}
int main() {
  float p[NUM_CH][4];
  accuracy(0.006f, true, p);
  CHECK(p[0][0] < 0.15f && p[1][0] < 0.15f, "salt/sugar 1/8 tsp");
  for (int c = 0; c < NUM_CH; c++) CHECK(p[c][2] < 0.12f, "%s 1 tsp", NAME[c]);
  accuracy(0.015f, true, p);

  uint8_t all[NUM_CH] = {8, 4, 4, 8, 2}; float tg[NUM_CH], got[NUM_CH]; uint8_t f;
  { Sim s; s.cup = 0; Config c; Doser D(s, c); CHECK(D.run(all, tg, got, f) == ERR_NO_CUP && s.turnedAll == 0, "no cup"); }
  { Sim s; s.scaleOk = false; Config c; Doser D(s, c); CHECK(D.run(all, tg, got, f) == ERR_NO_SCALE && s.turnedAll == 0, "dead scale"); }
  { Sim s; s.cup = 140; Config c; Doser D(s, c); CHECK(D.run(all, tg, got, f) == ERR_TOO_HEAVY && s.turnedAll == 0, "too heavy"); }
  { Sim s; Config c; Doser D(s, c); uint8_t z[NUM_CH] = {}; CHECK(D.run(z, tg, got, f) == ERR_BAD_RECIPE, "empty recipe"); }
  { Sim s; s.liftAt = 4; Config c; Doser D(s, c); CHECK(D.run(all, tg, got, f) == ERR_CUP_MOVED, "cup lifted"); }
  { Sim s; s.stopAt = 4; Config c; Doser D(s, c); uint8_t e = D.run(all, tg, got, f); CHECK(e == ERR_STOPPED && s.turnedAll == s.turnedAtStop, "stop: motor moved after STOP"); }
  for (int c0 = 0; c0 < NUM_CH; c0++) { Sim s; s.stock[c0] = 0; Config c; Doser D(s, c); uint8_t e8[NUM_CH] = {}; e8[c0] = 8;
    uint8_t e = D.run(e8, tg, got, f); CHECK(e == ERR_NO_FLOW && f == c0, "empty jar %s gave %d", NAME[c0], e); CHECK(s.turnedAll < 25, "empty jar turned %.0f", s.turnedAll); }
  { Sim s; s.stock[0] = 2; Config c; Doser D(s, c); uint8_t e8[NUM_CH] = {8}; CHECK(D.run(e8, tg, got, f) == ERR_NO_FLOW && got[0] > 1.7f, "runs out half way"); }
  // guess wrong by 2x before calibration: may be slow, must not overshoot badly
  for (float k : {0.5f, 2.0f}) { int over = 0; for (int i = 0; i < 300; i++) { Sim s; Config c; for (int j = 0; j < NUM_CH; j++) { s.trueGpr[j] = c.gPerRev[j] * k; s.bridge[j] = 0; }
      Doser D(s, c); uint8_t e8[NUM_CH] = {8, 8, 8, 8, 8}; uint8_t e = D.run(e8, tg, got, f); if (e) { over++; continue; } for (int j = 0; j < NUM_CH; j++) if (got[j] > 1.35f * tg[j]) { over++; break; } }
    CHECK(over < 6, "2x wrong guess, factor %.1f: %d of 300 bad", k, over); }
  { Sim s; Config c; Doser D(s, c); for (int j = 0; j < NUM_CH; j++) { s.bridge[j] = 0; CHECK(D.calibrateFlow(j) == ERR_NONE && fabsf(c.gPerRev[j] / s.trueGpr[j] - 1) < 0.25f, "calibrate %s", NAME[j]); } }
  { Sim s; s.stock[3] = 0; Config c; Doser D(s, c); float old = c.gPerRev[3]; CHECK(D.calibrateFlow(3) == ERR_NO_FLOW && c.gPerRev[3] == old, "calibrate an empty jar"); }
  { Sim s; Config c; Doser D(s, c); uint8_t e8[NUM_CH] = {1, 1, 1, 1, 1}; uint8_t e = D.run(e8, tg, got, f); CHECK(e == ERR_NONE, "5 x 1/8 recipe"); printf("\n5 spices x 1/8 tsp: %.0f s\n", s.secs); }
  printf(fails ? "\n%d CHECKS FAILED\n" : "\nALL CHECKS PASSED\n", fails); return fails ? 1 : 0;
}
