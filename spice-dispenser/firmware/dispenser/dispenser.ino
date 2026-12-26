// Spice dispenser - motor and scale board (MKS TinyBee V1.0, ESP32)
// Arduino IDE: board "ESP32 Dev Module", esp32 core 3.2.1. No extra libraries needed.
//
// Wiring
//   Motors X Y Z1 E0 E1  -> spice 1 2 3 4 5
//   HX711 on the EXP2 socket: DT = pin 1 (IO19), SCK = pin 2 (IO18), GND = pin 9, VCC = pin 10 (3.3 V)
//   Leave the SD card slot empty: it shares those pins.
#include <SPI.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <Preferences.h>
#include "proto.h"
#include "doser.h"

// ---------------------------------------------------------------- settings
const float STEPS_PER_TURN = 200 * 16;                 // 1.8 degree motor, 1/16 steps (DIP 1 and 2 ON, 3 OFF)
bool REVERSED[NUM_CH] = {false, false, false, false, false};  // set true if a spice moves backwards
const float ACCEL = 12;                                // turns per second, per second
const uint32_t LINK_TIMEOUT_MS = 3000;

// ---------------------------------------------------------------- pins (fixed by the TinyBee board)
const int PIN_BCK = 25, PIN_LATCH = 26, PIN_DATA = 27; // three chained 74HC595 chips drive EN/STEP/DIR
const int PIN_DT = 19, PIN_SCK = 18;
const uint8_t BIT_EN[NUM_CH]   = {0, 3, 6, 9, 12};     // X, Y, Z, E0, E1
const uint8_t BIT_STEP[NUM_CH] = {1, 4, 7, 10, 13};
const uint8_t BIT_DIR[NUM_CH]  = {2, 5, 8, 11, 14};
const uint32_t ALL_OFF = (1u << 0) | (1u << 3) | (1u << 6) | (1u << 9) | (1u << 12);  // EN high = motor off, heaters low

SPIClass shiftBus(HSPI);
uint32_t outBits = ALL_OFF;

void writeOut(uint32_t bits) {
  outBits = bits;
  digitalWrite(PIN_LATCH, LOW);
  shiftBus.transfer((bits >> 16) & 0xFF);
  shiftBus.transfer((bits >> 8) & 0xFF);
  shiftBus.transfer(bits & 0xFF);
  digitalWrite(PIN_LATCH, HIGH);
}

// ---------------------------------------------------------------- shared state
Preferences store;
Config cfg;
float countsPerGram = 0; int32_t zeroCounts = 0;
StatusMsg st = {};
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
QueueHandle_t inbox;
volatile uint32_t lastHeard = 0;
volatile uint8_t abortReason = ERR_NONE;
volatile bool needLink = false;                      // stop if the screen goes silent
float spoonRef = NAN;

// ---------------------------------------------------------------- HX711 (24 bit scale chip, 10 readings a second)
portMUX_TYPE hxMux = portMUX_INITIALIZER_UNLOCKED;
bool hxRead(int32_t &v, uint32_t timeoutMs = 300) {
  uint32_t t0 = millis();
  while (digitalRead(PIN_DT)) { if (millis() - t0 > timeoutMs) return false; delay(1); }
  uint32_t raw = 0;
  portENTER_CRITICAL(&hxMux);                          // SCK high for more than 60 us would switch the chip off
  for (int i = 0; i < 25; i++) {                       // 24 data bits + 1 = gain 128
    digitalWrite(PIN_SCK, HIGH); delayMicroseconds(1);
    if (i < 24) raw = (raw << 1) | digitalRead(PIN_DT);
    digitalWrite(PIN_SCK, LOW); delayMicroseconds(1);
  }
  portEXIT_CRITICAL(&hxMux);
  if (raw & 0x800000) raw |= 0xFF000000;
  v = (int32_t)raw;
  return v != 0x7FFFFF && v != -0x800000 && v != -1;   // stuck wires or overload read as these
}

// Settled average in raw counts: skip 5 readings after movement, then average 8 that agree.
bool hxSettled(double &avg) {
  int32_t v;
  for (int i = 0; i < 5; i++) if (!hxRead(v)) return false;
  for (int tries = 0; tries < 4; tries++) {
    double sum = 0; int32_t lo = INT32_MAX, hi = INT32_MIN;
    for (int i = 0; i < 8; i++) {
      if (!hxRead(v)) return false;
      sum += v; lo = min(lo, v); hi = max(hi, v);
    }
    avg = sum / 8;
    if (countsPerGram == 0 || (hi - lo) < fabsf(countsPerGram) * 0.08f) return true;
  }
  return true;                                         // shaky table: use the last average anyway
}

// ---------------------------------------------------------------- hardware for doser.h
struct Hardware : DoserHal {
  void turn(uint8_t ch, float revs, float rpm) override {
    if (aborted() || ch >= NUM_CH) return;
    int32_t steps = lroundf(fabsf(revs) * STEPS_PER_TURN);
    if (!steps) return;
    bool dir = (revs > 0) != REVERSED[ch];
    uint32_t base = ALL_OFF & ~(1u << BIT_EN[ch]);
    if (dir) base |= 1u << BIT_DIR[ch];
    writeOut(base);
    delay(3);                                          // let the driver wake up
    const float vmax = rpm / 60 * STEPS_PER_TURN, acc = ACCEL * STEPS_PER_TURN, v0 = 200;
    uint32_t next = micros();
    for (int32_t i = 0; i < steps; i++) {
      if ((i & 31) == 0 && aborted()) break;
      float d = min(i, steps - 1 - i);
      float v = min(vmax, sqrtf(v0 * v0 + 2 * acc * d));
      next += (uint32_t)(1e6f / v);
      while ((int32_t)(micros() - next) < 0) {}
      writeOut(base | (1u << BIT_STEP[ch]));
      delayMicroseconds(2);
      writeOut(base);
    }
    writeOut(ALL_OFF);                                 // motor off: quiet scale, cool motors
  }
  bool weigh(float &g) override {
    double c;
    if (countsPerGram == 0 || !hxSettled(c)) return false;
    g = (c - zeroCounts) / countsPerGram;
    portENTER_CRITICAL(&mux); st.cupGrams = g; portEXIT_CRITICAL(&mux);
    return true;
  }
  uint8_t aborted() override {
    if (!abortReason && needLink && millis() - lastHeard > LINK_TIMEOUT_MS) abortReason = ERR_LINK_LOST;
    return abortReason;
  }
  void progress(uint8_t ch, float g) override {
    portENTER_CRITICAL(&mux); st.ch = ch; st.got[ch] = g; portEXIT_CRITICAL(&mux);
  }
} hw;
Doser doser(hw, cfg);

// ---------------------------------------------------------------- memory that survives power-off
void saveConfig() {
  store.putFloat("cpg", countsPerGram); store.putInt("zero", zeroCounts);
  store.putBytes("tsp", cfg.gPerTsp, sizeof cfg.gPerTsp);
  store.putBytes("rev", cfg.gPerRev, sizeof cfg.gPerRev);
  store.putBytes("known", cfg.flowKnown, sizeof cfg.flowKnown);
}
void loadConfig() {
  countsPerGram = store.getFloat("cpg", 0); zeroCounts = store.getInt("zero", 0);
  if (store.getBytesLength("tsp") == sizeof cfg.gPerTsp) store.getBytes("tsp", cfg.gPerTsp, sizeof cfg.gPerTsp);
  if (store.getBytesLength("rev") == sizeof cfg.gPerRev) store.getBytes("rev", cfg.gPerRev, sizeof cfg.gPerRev);
  if (store.getBytesLength("known") == sizeof cfg.flowKnown) store.getBytes("known", cfg.flowKnown, sizeof cfg.flowKnown);
}

// ---------------------------------------------------------------- radio
void onReceive(const esp_now_recv_info_t *, const uint8_t *data, int len) {
  if (len != sizeof(CmdMsg)) return;
  CmdMsg m; memcpy(&m, data, len);
  if (m.code != PAIR_CODE) return;
  lastHeard = millis();
  if (m.type == MSG_PING) return;
  if (m.type == MSG_STOP) { if (m.job == st.job) abortReason = ERR_STOPPED; return; }
  bool take = false;
  portENTER_CRITICAL(&mux);                            // job number and "busy" always change together
  if (m.job != st.job && st.state != ST_BUSY && st.state != ST_RUNNING) {
    st.job = m.job; st.state = ST_BUSY; st.err = ERR_NONE; take = true;
  }
  portEXIT_CRITICAL(&mux);
  if (take) { abortReason = ERR_NONE; xQueueOverwrite(inbox, &m); }
}

void statusTask(void *) {                              // runs on the other core, never blocks the motors
  const uint8_t all[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
  for (;;) {
    StatusMsg s;
    portENTER_CRITICAL(&mux); s = st; portEXIT_CRITICAL(&mux);
    s.code = PAIR_CODE; s.type = MSG_STATUS;
    memcpy(s.gPerTsp, cfg.gPerTsp, sizeof s.gPerTsp); memcpy(s.gPerRev, cfg.gPerRev, sizeof s.gPerRev);
    esp_now_send(all, (uint8_t *)&s, sizeof s);
    delay(200);
  }
}

void setState(uint8_t state, uint8_t err = ERR_NONE) {
  portENTER_CRITICAL(&mux); st.state = state; st.err = err; portEXIT_CRITICAL(&mux);
}

// ---------------------------------------------------------------- commands
uint8_t handle(const CmdMsg &m) {
  double c;
  if (m.ch >= NUM_CH) return ERR_BAD_RECIPE;
  switch (m.type) {
    case MSG_START: {
      setState(ST_RUNNING); needLink = true;
      float target[NUM_CH], got[NUM_CH]; uint8_t failCh = 0;
      portENTER_CRITICAL(&mux);
      for (int i = 0; i < NUM_CH; i++) { st.target[i] = m.eighths[i] / 8.0f * cfg.gPerTsp[i]; st.got[i] = 0; }
      portEXIT_CRITICAL(&mux);
      uint8_t e = doser.run(m.eighths, target, got, failCh);
      needLink = false;
      portENTER_CRITICAL(&mux); memcpy(st.got, got, sizeof got); st.ch = failCh; portEXIT_CRITICAL(&mux);
      saveConfig();                                    // keep what was learned
      return e;
    }
    case MSG_JOG: hw.turn(m.ch, constrain(m.value, -80, 80) / 8.0f, 45); return abortReason;
    case MSG_CAL_ZERO:
      if (!hxSettled(c)) return ERR_NO_SCALE;
      zeroCounts = lround(c); saveConfig(); return ERR_NONE;
    case MSG_CAL_WEIGHT: {
      if (!hxSettled(c)) return ERR_NO_SCALE;
      float grams = m.value / 100.0f, k = grams > 1 ? (c - zeroCounts) / grams : 0;
      if (fabsf(k) < 200) return ERR_BAD_CAL;          // nothing on the scale, or a wrong wire
      countsPerGram = k; saveConfig(); return ERR_NONE;
    }
    case MSG_CAL_FLOW: {
      needLink = true;
      uint8_t e = doser.calibrateFlow(m.ch);
      needLink = false;
      if (!e) saveConfig();
      return e;
    }
    case MSG_CAL_SPOON: {
      float w;
      if (!hw.weigh(w)) return ERR_NO_SCALE;
      if (m.value == 0) { spoonRef = w; return ERR_NONE; }
      float g = w - spoonRef;                          // not a number if step 1 was skipped
      if (!(g > 0.2f && g < 12)) return ERR_BAD_CAL;
      cfg.gPerRev[m.ch] = cfg.flowKnown[m.ch] ? cfg.gPerRev[m.ch] : cfg.gPerRev[m.ch] * g / cfg.gPerTsp[m.ch];
      cfg.gPerTsp[m.ch] = g; spoonRef = NAN; saveConfig(); return ERR_NONE;
    }
  }
  return ERR_BAD_RECIPE;
}

void setup() {
  pinMode(PIN_LATCH, OUTPUT);
  shiftBus.begin(PIN_BCK, -1, PIN_DATA, -1);
  shiftBus.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0));
  writeOut(ALL_OFF);                                   // first thing: every motor off
  pinMode(PIN_SCK, OUTPUT); digitalWrite(PIN_SCK, LOW);
  pinMode(PIN_DT, INPUT_PULLUP);                       // a missing scale then reads as "not ready"
  Serial.begin(115200);
  store.begin("spice", false);
  loadConfig();
  inbox = xQueueCreate(1, sizeof(CmdMsg));
  WiFi.mode(WIFI_STA);
  esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) { Serial.println("radio failed"); delay(1000); ESP.restart(); }
  esp_now_register_recv_cb(onReceive);
  esp_now_peer_info_t peer = {};
  memset(peer.peer_addr, 0xFF, 6); peer.channel = RADIO_CHANNEL;
  esp_now_add_peer(&peer);
  xTaskCreatePinnedToCore(statusTask, "status", 4096, NULL, 1, NULL, 0);
  Serial.println("Spice dispenser ready");
}

void loop() {
  CmdMsg m;
  if (xQueueReceive(inbox, &m, 0) == pdTRUE) {
    uint8_t e = handle(m);
    Serial.printf("command %d spice %d -> error %d\n", m.type, m.ch, e);
    setState(e ? ST_ERROR : (m.type == MSG_START ? ST_DONE : ST_IDLE), e);
    return;
  }
  int32_t v;                                           // idle: keep the live weight fresh
  if (countsPerGram != 0 && hxRead(v)) {
    static float smooth = 0;
    float g = (v - zeroCounts) / countsPerGram;
    smooth = fabsf(g - smooth) > 0.5f ? g : smooth + 0.25f * (g - smooth);
    portENTER_CRITICAL(&mux); st.cupGrams = smooth; portEXIT_CRITICAL(&mux);
  } else delay(20);
}
