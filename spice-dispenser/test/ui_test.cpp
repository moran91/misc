// Runs the real touch interface (firmware/screen/ui.cpp) on a PC with a fake dispenser,
// presses its buttons and saves pictures of every page. See run_tests.sh.
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include <lvgl.h>
#include "../firmware/screen/ui.h"
#include "../firmware/screen/recipes.h"
static const int W = 800, H = 480;
static uint16_t fb[W * H]; static lv_color_t buf[W * 60];
static void flush(lv_disp_drv_t *d, const lv_area_t *a, lv_color_t *c) {
  for (int y = a->y1; y <= a->y2; y++) for (int x = a->x1; x <= a->x2; x++) fb[y * W + x] = (c++)->full;
  lv_disp_flush_ready(d);
}
static int px, py; static bool down;
static void touch(lv_indev_drv_t *, lv_indev_data_t *d) { d->point.x = px; d->point.y = py; d->state = down ? LV_INDEV_STATE_PR : LV_INDEV_STATE_REL; }
static std::vector<CmdMsg> sent; static uint8_t saved[16][NUM_CH]; static bool has[16];
static void send(CmdMsg &m) { sent.push_back(m); }
static bool load(int i, uint8_t *e) { if (!has[i]) return false; memcpy(e, saved[i], NUM_CH); return true; }
static void save(int i, const uint8_t *e) { has[i] = true; memcpy(saved[i], e, NUM_CH); }
static bool linkUp = true; static StatusMsg S;
static void run(int ms) { for (int t = 0; t < ms; t += 5) { lv_tick_inc(5); lv_timer_handler(); if (t % 100 == 0) ui_tick(linkUp); } }
static int fails = 0;
#define CHECK(c, m) do { if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, m); } } while (0)
static lv_obj_t *find(lv_obj_t *o, const std::string &t) {
  if (lv_obj_check_type(o, &lv_label_class) && t == lv_label_get_text(o)) return o;
  for (uint32_t i = 0; i < lv_obj_get_child_cnt(o); i++) if (auto r = find(lv_obj_get_child(o, i), t)) return r;
  return nullptr;
}
static bool sees(const char *t) { return find(lv_scr_act(), t); }
static bool starts(lv_obj_t *o, const char *t) {
  if (lv_obj_check_type(o, &lv_label_class) && !strncmp(lv_label_get_text(o), t, strlen(t))) return true;
  for (uint32_t i = 0; i < lv_obj_get_child_cnt(o); i++) if (starts(lv_obj_get_child(o, i), t)) return true;
  return false;
}
static void tapAt(int x, int y) { px = x; py = y; down = true; run(60); down = false; run(120); }
static void tap(const char *t) {
  lv_obj_t *o = find(lv_scr_act(), t); if (!o) { fails++; printf("FAIL: no button '%s'\n", t); return; }
  lv_area_t a; lv_obj_get_coords(o, &a); tapAt((a.x1 + a.x2) / 2, (a.y1 + a.y2) / 2);
}
// every label must fit inside its parent and the screen
static void fits(lv_obj_t *o, const char *pg) {
  for (uint32_t i = 0; i < lv_obj_get_child_cnt(o); i++) {
    lv_obj_t *c = lv_obj_get_child(o, i); lv_area_t a, p; lv_obj_get_coords(c, &a); lv_obj_get_coords(o, &p);
    bool scroll = lv_obj_has_flag(o, LV_OBJ_FLAG_SCROLLABLE) && !lv_obj_check_type(o, &lv_btn_class);
    if (!scroll && (a.x1 < p.x1 || a.x2 > p.x2 || a.y1 < p.y1 || a.y2 > p.y2)) { fails++; printf("FAIL %s: '%s' sticks out\n", pg, lv_obj_check_type(c, &lv_label_class) ? lv_label_get_text(c) : "box"); }
    fits(c, pg);
  }
}
static void shot(const char *n) {
  run(100); lv_obj_invalidate(lv_scr_act()); lv_refr_now(NULL); fits(lv_scr_act(), n);
  std::string f = std::string("ui_") + n + ".ppm"; FILE *o = fopen(f.c_str(), "wb"); fprintf(o, "P6 %d %d 255\n", W, H);
  for (int i = 0; i < W * H; i++) { uint16_t c = fb[i]; uint8_t p[3] = {uint8_t((c >> 11) * 255 / 31), uint8_t(((c >> 5) & 63) * 255 / 63), uint8_t((c & 31) * 255 / 31)}; fwrite(p, 1, 3, o); }
  fclose(o);
}
static CmdMsg last(uint8_t type) { for (int i = sent.size() - 1; i >= 0; i--) if (sent[i].type == type) return sent[i]; return CmdMsg{}; }
static void status(uint8_t state, uint8_t err = 0) { S.state = state; S.err = err; ui_status(S); run(100); }

int main() {
  lv_init();
  static lv_disp_draw_buf_t db; lv_disp_draw_buf_init(&db, buf, NULL, W * 60);
  static lv_disp_drv_t dd; lv_disp_drv_init(&dd); dd.hor_res = W; dd.ver_res = H; dd.flush_cb = flush; dd.draw_buf = &db; lv_disp_drv_register(&dd);
  static lv_indev_drv_t id; lv_indev_drv_init(&id); id.type = LV_INDEV_TYPE_POINTER; id.read_cb = touch; lv_indev_drv_register(&id);
  S = {}; S.code = PAIR_CODE; S.type = MSG_STATUS; S.cupGrams = 41.27f;
  float tsp[] = {6, 4.2f, 2.3f, 1, 0.7f}, rev[] = {0.73f, 0.51f, 0.28f, 0.12f, 0.085f};
  memcpy(S.gPerTsp, tsp, sizeof tsp); memcpy(S.gPerRev, rev, sizeof rev);
  char b[32]; const char *want[] = {"none", "1/8 tsp", "1/4 tsp"}; for (int i = 0; i < 3; i++) { ui_format(b, 32, i); CHECK(!strcmp(b, want[i]), b); }
  ui_format(b, 32, 9); CHECK(!strcmp(b, "1 1/8 tsp"), b); ui_format(b, 32, 24); CHECK(!strcmp(b, "1 tbsp"), b);

  ui_init({send, load, save}); status(ST_IDLE); shot("1_home");
  tap("Roast chicken"); CHECK(sees("START") && sees("2 tsp"), "recipe page"); shot("2_recipe");
  tapAt(24 + 416 + 32, 82 + 10 + 3 * 73 + 32); CHECK(sees("5/8 tsp") && has[1] && saved[1][3] == 5, "plus adds 1/8 and is saved");
  tapAt(24 + 180 + 32, 82 + 10 + 3 * 73 + 32); CHECK(saved[1][3] == 4, "minus takes 1/8 away");
  tap("x 2"); CHECK(sees("4 tsp"), "x 2 doubles"); tap("x 1/2"); CHECK(sees("1/8 tsp"), "half"); tap("x 1");
  tap("START"); CmdMsg m = last(MSG_START); CHECK(sees("STOP") && m.eighths[0] == 8 && m.eighths[2] == 16 && m.eighths[4] == 0, "start message");
  size_t n = sent.size(); run(700); CHECK(sent.size() >= n + 2 && last(MSG_START).job == m.job, "START is repeated with the same number until answered");
  uint16_t oldJob = S.job; status(ST_DONE); CHECK(sees("STOP"), "old DONE must not end the new job"); (void)oldJob;
  S.job = m.job; status(ST_BUSY); n = sent.size(); run(700); CHECK(sent.size() == n, "stops repeating once accepted");
  float tg[] = {6, 1.05f, 4.6f, 0.5f, 0}, gt[] = {5.93f, 1.04f, 2.1f, 0, 0}; memcpy(S.target, tg, sizeof tg); memcpy(S.got, gt, sizeof gt);
  status(ST_RUNNING); shot("3_running");
  S.got[2] = 4.52f; S.got[3] = 0.49f; status(ST_DONE); CHECK(sees("Done. Take the cup."), "done page"); shot("4_done"); tap("OK"); CHECK(sees("Setup"), "home again");

  tap("Pizza sauce"); tap("START"); m = last(MSG_START); S.job = m.job; status(ST_RUNNING); tap("STOP"); CHECK(last(MSG_STOP).job == m.job, "stop message");
  n = sent.size(); run(700); CHECK(sent.size() > n, "STOP is repeated until confirmed"); status(ST_ERROR, ERR_STOPPED); CHECK(sees("Stopped."), "stopped page"); tap("OK");
  tap("Pizza sauce"); tap("START"); S.job = last(MSG_START).job; S.ch = 3; status(ST_ERROR, ERR_NO_FLOW); CHECK(sees("Oregano is empty or stuck. Refill it or tap the jar."), "names the empty spice"); shot("5_empty"); tap("OK");
  tap("Pizza sauce"); tap("START"); tap("STOP"); run(5000); CHECK(sees("It stopped"), "STOP before START arrived must not hang"); tap("OK");
  linkUp = false; run(200); tap("Pizza sauce"); tap("START"); run(5000); CHECK(starts(lv_scr_act(), "No answer from the dispenser"), "no dispenser"); CHECK(last(MSG_STOP).job == last(MSG_START).job, "gives up with a STOP"); tap("OK"); linkUp = true; run(200);
  tap("Custom mix"); tap("START"); CHECK(last(MSG_START).eighths[0] == 0, "empty mix"); S.job = last(MSG_START).job; status(ST_ERROR, ERR_BAD_RECIPE); CHECK(sees("Nothing to dispense."), "empty mix message"); tap("OK");

  tap("Setup"); shot("6_setup"); tap("1. Platform empty: set zero"); CHECK(last(MSG_CAL_ZERO).type == MSG_CAL_ZERO, "zero"); S.job = last(MSG_CAL_ZERO).job; status(ST_IDLE); CHECK(sees("Saved."), "saved note");
  tap("Use another weight"); CHECK(sees("2. Weight on: set 100 g"), "other weight"); tap("2. Weight on: set 100 g"); CHECK(last(MSG_CAL_WEIGHT).value == 10000, "weight value"); S.job = last(MSG_CAL_WEIGHT).job; status(ST_ERROR, ERR_BAD_CAL); CHECK(starts(lv_scr_act(), "That weight"), "bad weight message");
  tap("Paprika"); shot("7_spice"); tap("Cup on: learn flow (10 turns)"); CHECK(last(MSG_CAL_FLOW).ch == 2, "flow for paprika"); S.job = last(MSG_CAL_FLOW).job; status(ST_IDLE);
  tap("1. Cup on: press here"); CHECK(last(MSG_CAL_SPOON).value == 0, "spoon step 1"); S.job = last(MSG_CAL_SPOON).job; status(ST_IDLE);
  tap("2. Add 1 level tsp: press here"); CHECK(last(MSG_CAL_SPOON).value == 1, "spoon step 2"); S.job = last(MSG_CAL_SPOON).job; status(ST_IDLE);
  for (int i = 0; i < 300; i++) { tap(LV_SYMBOL_LEFT); if (i % 2) tap("Setup"); else if (sees("Setup") && !sees("Scale")) tap("Setup"); }   // memory leak check
  lv_mem_monitor_t mon; lv_mem_monitor(&mon); printf("LVGL memory peak %d of %d bytes\n", (int)mon.max_used, (int)mon.total_size); CHECK(mon.used_pct < 70, "memory");
  printf(fails ? "%d UI CHECKS FAILED\n" : "ALL UI CHECKS PASSED\n", fails); return fails != 0;
}
