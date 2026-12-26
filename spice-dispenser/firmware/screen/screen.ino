// Spice dispenser - touch screen (Waveshare ESP32-S3-Touch-LCD-4.3B)
// Arduino IDE: board "Waveshare ESP32-S3-Touch-LCD-4.3B", esp32 core 3.2.1, and in the Tools menu
//   PSRAM: "Enabled"      Partition Scheme: "16M Flash (3MB APP/9.9MB FATFS)"
// Libraries (Library Manager): lvgl 8.4.0, ESP32_Display_Panel 2.0.0 (say yes to its dependencies)
// build_opt.h in this folder already sets the LVGL and board options; no lv_conf.h needed.
#include <Arduino.h>
#ifndef BOARD_HAS_PSRAM
#error "In the Tools menu set PSRAM to Enabled. Without it the screen stays black."
#endif
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <Preferences.h>
#include <esp_display_panel.hpp>
#include <lvgl.h>
#include "lvgl_v8_port.h"
#include "proto.h"
#include "ui.h"

using namespace esp_panel::board;

static const uint8_t ALL[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static Preferences store;
static QueueHandle_t inbox;
static volatile uint32_t lastHeard = 0;

static void sendMsg(CmdMsg &m) { esp_now_send(ALL, (uint8_t *)&m, sizeof m); }
static bool loadAmounts(int i, uint8_t *e) {
  char key[8]; snprintf(key, sizeof key, "r%d", i);
  return store.getBytesLength(key) == NUM_CH && store.getBytes(key, e, NUM_CH) == NUM_CH;
}
static void saveAmounts(int i, const uint8_t *e) {
  char key[8]; snprintf(key, sizeof key, "r%d", i);
  store.putBytes(key, e, NUM_CH);
}
static void onReceive(const esp_now_recv_info_t *, const uint8_t *data, int len) {
  if (len != sizeof(StatusMsg)) return;
  StatusMsg s; memcpy(&s, data, len);
  if (s.code != PAIR_CODE || s.type != MSG_STATUS) return;
  lastHeard = millis();
  xQueueOverwrite(inbox, &s);
}

void setup() {
  Serial.begin(115200);
  store.begin("recipes", false);
  inbox = xQueueCreate(1, sizeof(StatusMsg));

  Board *board = new Board();
  if (!board->init()) { Serial.println("screen init failed"); return; }
  auto lcd = board->getLCD();
#if LVGL_PORT_AVOID_TEARING_MODE
  lcd->configFrameBufferNumber(LVGL_PORT_DISP_BUFFER_NUM);
#endif
  // keeps the picture steady while the radio is busy
  static_cast<esp_panel::drivers::BusRGB *>(lcd->getBus())->configRGB_BounceBufferSize(lcd->getFrameWidth() * 10);
  if (!board->begin()) { Serial.println("screen start failed"); return; }

  WiFi.mode(WIFI_STA);
  esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  esp_now_init();
  esp_now_register_recv_cb(onReceive);
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, ALL, 6); peer.channel = RADIO_CHANNEL;
  esp_now_add_peer(&peer);

  lvgl_port_init(lcd, board->getTouch());
  lvgl_port_lock(-1);
  ui_init({sendMsg, loadAmounts, saveAmounts});
  lvgl_port_unlock();
  Serial.println("Screen ready");
}

void loop() {
  static uint32_t tPing = 0, tTick = 0;
  uint32_t now = millis();
  if (now - tPing >= 500) {
    tPing = now;
    CmdMsg p = {}; p.code = PAIR_CODE; p.type = MSG_PING; sendMsg(p);
  }
  StatusMsg s;
  bool fresh = xQueueReceive(inbox, &s, 0) == pdTRUE, tick = now - tTick >= 100;
  if (fresh || tick) {
    lvgl_port_lock(-1);
    if (fresh) ui_status(s);
    if (tick) { tTick = now; ui_tick(lastHeard && now - lastHeard < 1500); }
    lvgl_port_unlock();
  }
  delay(5);
}
