#include "ui.h"
#include <lvgl.h>
#include <stdio.h>
#include <string.h>
#include "recipes.h"

#define COL_BG     lv_color_hex(0xF6F1E7)
#define COL_CARD   lv_color_hex(0xFFFFFF)
#define COL_INK    lv_color_hex(0x2A211C)
#define COL_SOFT   lv_color_hex(0x6B5F56)
#define COL_RED    lv_color_hex(0xA93420)
#define COL_GREEN  lv_color_hex(0x3F6212)
#define COL_LINE   lv_color_hex(0xDDD2C2)

static UiHooks hk;
static lv_obj_t *root;
static uint8_t amounts[NUM_RECIPES + 1][NUM_CH];     // last one = "Custom mix"
static int cur = 0, scaleIdx = 1, calCh = 0, calGrams = 50;
static bool linked = false, haveStatus = false;
static StatusMsg st;
static CmdMsg cmd; static bool sending = false, watching = false; static int sendTicks = 0;
static uint16_t job = 0;

enum Page { HOME, RECIPE, RUNNING, RESULT, SETUP, SPICE };
static Page page = HOME;
static lv_obj_t *lblLink, *lblWeight, *lblNote, *lblInfo, *lblAmt[NUM_CH], *bar[NUM_CH], *lblGot[NUM_CH];
static char note[96];
static void build(void *);
static void go(Page p) { page = p; lv_async_call(build, NULL); }

static const char *SCALES[] = {"x 1/2", "x 1", "x 2", "x 3"};
static int scaled(int e, int s) {
  if (!e) return 0;
  int v = s == 0 ? (e + 1) / 2 : e * s;
  return v > 96 ? 96 : v;                               // 4 tablespoons is the most per spice
}
static const char *recipeName(int i) { return i < NUM_RECIPES ? RECIPES[i].name : "Custom mix"; }

void ui_format(char *out, int size, int e) {
  static const char *F[8] = {"", "1/8", "1/4", "3/8", "1/2", "5/8", "3/4", "7/8"};
  if (e == 0) { snprintf(out, size, "none"); return; }
  if (e >= 24 && e % 24 == 0) { snprintf(out, size, "%d tbsp", e / 24); return; }
  if (e < 8) snprintf(out, size, "%s tsp", F[e]);
  else if (e % 8 == 0) snprintf(out, size, "%d tsp", e / 8);
  else snprintf(out, size, "%d %s tsp", e / 8, F[e % 8]);
}

static const char *errText(uint8_t e) {
  switch (e) {
    case ERR_NO_SCALE:  return "The scale is not answering. Check its 4 wires, and calibrate it in Setup.";
    case ERR_NO_CUP:    return "Put the cup on the platform first.";
    case ERR_CUP_MOVED: return "The cup was moved. Empty it and start again.";
    case ERR_NO_FLOW:   return "is empty or stuck. Refill it or tap the jar.";
    case ERR_TOO_HEAVY: return "Too much for the scale. Use a lighter cup or a smaller amount.";
    case ERR_STOPPED:   return "Stopped.";
    case ERR_LINK_LOST: return "The screen and the dispenser lost contact.";
    case ERR_BAD_CAL:   return "That weight does not look right. Try the step again.";
    default:            return "Nothing to dispense.";
  }
}

static void command(uint8_t type, uint8_t ch, int16_t value) {
  uint8_t keep[NUM_CH]; memcpy(keep, cmd.eighths, NUM_CH);
  memset(&cmd, 0, sizeof cmd);
  if (type == MSG_START) memcpy(cmd.eighths, keep, NUM_CH);
  if (++job == 0 || (haveStatus && job == st.job)) job++;
  cmd.code = PAIR_CODE; cmd.type = type; cmd.ch = ch; cmd.value = value; cmd.job = job;
  sending = true; watching = true; sendTicks = 0;
  hk.send(cmd);
}

// ------------------------------------------------------------------ small building blocks
static lv_obj_t *text(lv_obj_t *p, const char *t, const lv_font_t *f, lv_color_t c) {
  lv_obj_t *l = lv_label_create(p); lv_label_set_text(l, t);
  lv_obj_set_style_text_font(l, f, 0); lv_obj_set_style_text_color(l, c, 0); return l;
}
static lv_obj_t *button(lv_obj_t *p, const char *t, int x, int y, int w, int h, lv_color_t bg, lv_color_t fg,
                        lv_event_cb_t cb, intptr_t arg, const lv_font_t *f = &lv_font_montserrat_20) {
  lv_obj_t *b = lv_btn_create(p);
  lv_obj_set_pos(b, x, y); lv_obj_set_size(b, w, h);
  lv_obj_set_style_bg_color(b, bg, 0); lv_obj_set_style_radius(b, 10, 0); lv_obj_set_style_shadow_width(b, 0, 0);
  if (lv_color_to32(bg) == lv_color_to32(COL_CARD)) { lv_obj_set_style_border_width(b, 2, 0); lv_obj_set_style_border_color(b, COL_LINE, 0); }
  lv_obj_set_style_bg_color(b, COL_LINE, LV_STATE_DISABLED);
  lv_obj_add_event_cb(b, cb, LV_EVENT_CLICKED, (void *)arg);
  lv_obj_t *l = text(b, t, f, fg); lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
  lv_obj_set_width(l, w - 24); lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0); lv_obj_center(l);
  return b;
}
static lv_obj_t *card(int x, int y, int w, int h) {
  lv_obj_t *o = lv_obj_create(root); lv_obj_set_pos(o, x, y); lv_obj_set_size(o, w, h);
  lv_obj_set_style_bg_color(o, COL_CARD, 0); lv_obj_set_style_border_color(o, COL_LINE, 0); lv_obj_set_style_border_width(o, 2, 0);
  lv_obj_set_style_radius(o, 10, 0); lv_obj_set_style_pad_all(o, 0, 0); lv_obj_clear_flag(o, LV_OBJ_FLAG_SCROLLABLE); return o;
}
static void onGo(lv_event_t *e) { note[0] = 0; sending = watching = false; go((Page)(intptr_t)lv_event_get_user_data(e)); }
static void header(const char *title, bool back) {
  int x = 24;
  if (back) { button(root, LV_SYMBOL_LEFT, 16, 12, 60, 52, COL_CARD, COL_INK, onGo, page == SPICE ? SETUP : HOME); x = 94; }
  lv_obj_t *l = text(root, title, &lv_font_montserrat_28, COL_INK); lv_obj_set_pos(l, x, 22);
  lblLink = text(root, "", &lv_font_montserrat_16, COL_SOFT);
  lv_obj_set_width(lblLink, 330); lv_obj_set_style_text_align(lblLink, LV_TEXT_ALIGN_RIGHT, 0); lv_obj_set_pos(lblLink, 446, 30);
}

// ------------------------------------------------------------------ home
static void onRecipe(lv_event_t *e) { cur = (int)(intptr_t)lv_event_get_user_data(e); scaleIdx = 1; go(RECIPE); }
static void pageHome() {
  header("What are you cooking?", false);
  lv_obj_t *grid = lv_obj_create(root);
  lv_obj_set_pos(grid, 0, 78); lv_obj_set_size(grid, 800, 318);
  lv_obj_set_style_bg_opa(grid, 0, 0); lv_obj_set_style_border_width(grid, 0, 0); lv_obj_set_style_pad_all(grid, 0, 0);
  lv_obj_set_scroll_dir(grid, LV_DIR_VER);
  for (int i = 0; i <= NUM_RECIPES; i++) {
    bool custom = i == NUM_RECIPES;
    button(grid, recipeName(i), 24 + (i % 4) * 190, 6 + (i / 4) * 156, 180, 144, custom ? COL_CARD : COL_RED,
           custom ? COL_INK : lv_color_white(), onRecipe, i, &lv_font_montserrat_24);
  }
  button(root, "Setup", 24, 410, 150, 54, COL_CARD, COL_INK, onGo, SETUP);
  lblWeight = text(root, "", &lv_font_montserrat_20, COL_SOFT); lv_obj_set_pos(lblWeight, 200, 426);
}

// ------------------------------------------------------------------ one recipe
static void refreshAmounts() {
  char b[24];
  for (int i = 0; i < NUM_CH; i++) {
    int e = scaled(amounts[cur][i], scaleIdx);
    ui_format(b, sizeof b, e); lv_label_set_text(lblAmt[i], b);
    lv_obj_set_style_text_color(lblAmt[i], e ? COL_INK : COL_SOFT, 0);
  }
}
static void onAdjust(lv_event_t *e) {
  int a = (int)(intptr_t)lv_event_get_user_data(e), ch = a >> 1;
  uint8_t &v = amounts[cur][ch];
  if (a & 1) { if (v < 96) v++; } else if (v) v--;
  if (cur < NUM_RECIPES) hk.save(cur, amounts[cur]);
  refreshAmounts();
}
static void onScale(lv_event_t *e) { scaleIdx = (int)(intptr_t)lv_event_get_user_data(e); go(RECIPE); }
static void onStart(lv_event_t *) {
  for (int i = 0; i < NUM_CH; i++) cmd.eighths[i] = scaled(amounts[cur][i], scaleIdx);
  note[0] = 0;
  command(MSG_START, 0, 0);
  go(RUNNING);
}
static void pageRecipe() {
  header(recipeName(cur), true);
  lv_obj_t *c = card(24, 82, 500, 380);
  for (int i = 0; i < NUM_CH; i++) {
    int y = 10 + i * 73;
    lv_obj_t *n = text(c, SPICES[i], &lv_font_montserrat_24, COL_INK); lv_obj_set_pos(n, 20, y + 18);
    button(c, LV_SYMBOL_MINUS, 180, y + 2, 64, 60, COL_CARD, COL_INK, onAdjust, i * 2);
    lblAmt[i] = text(c, "", &lv_font_montserrat_24, COL_INK);
    lv_obj_set_width(lblAmt[i], 160); lv_obj_set_style_text_align(lblAmt[i], LV_TEXT_ALIGN_CENTER, 0); lv_obj_set_pos(lblAmt[i], 250, y + 18);
    button(c, LV_SYMBOL_PLUS, 416, y + 2, 64, 60, COL_CARD, COL_INK, onAdjust, i * 2 + 1);
  }
  for (int i = 0; i < 4; i++) {
    bool on = i == scaleIdx;
    button(root, SCALES[i], 548 + (i % 2) * 118, 82 + (i / 2) * 70, 110, 60, on ? COL_INK : COL_CARD, on ? lv_color_white() : COL_INK, onScale, i);
  }
  lblNote = text(root, "Put the empty cup on the platform, then press START.", &lv_font_montserrat_20, COL_SOFT);
  lv_label_set_long_mode(lblNote, LV_LABEL_LONG_WRAP); lv_obj_set_width(lblNote, 228); lv_obj_set_pos(lblNote, 548, 234);
  button(root, "START", 548, 352, 228, 110, COL_GREEN, lv_color_white(), onStart, 0, &lv_font_montserrat_36);
  refreshAmounts();
}

// ------------------------------------------------------------------ running and result
static void refreshBars() {
  char b[40];
  for (int i = 0; i < NUM_CH; i++) {
    if (!cmd.eighths[i] || !bar[i]) continue;
    bool mine = haveStatus && st.job == job;
    float want = mine && st.target[i] > 0 ? st.target[i] : 0, got = mine ? st.got[i] : 0;
    lv_bar_set_value(bar[i], want > 0 ? (int)(100 * got / want + 0.5f) : 0, LV_ANIM_OFF);
    if (page == RESULT) snprintf(b, sizeof b, "%.2f of %.2f g", (double)got, (double)want);
    else { char a[24]; ui_format(a, sizeof a, cmd.eighths[i]); snprintf(b, sizeof b, "%s", a); }
    lv_label_set_text(lblGot[i], b);
  }
}
static void onStop(lv_event_t *) {
  CmdMsg m = cmd; m.type = MSG_STOP; for (int i = 0; i < 3; i++) hk.send(m);
  cmd.type = MSG_STOP; sending = true; sendTicks = 0;      // keep repeating until it is confirmed
}
static void bars(int h) {
  lv_obj_t *c = card(24, 82, 752, h);
  int row = 0;
  for (int i = 0; i < NUM_CH; i++) {
    bar[i] = NULL;
    if (!cmd.eighths[i]) continue;
    int y = 8 + row++ * 50;
    lv_obj_t *n = text(c, SPICES[i], &lv_font_montserrat_20, COL_INK); lv_obj_set_pos(n, 20, y + 12);
    bar[i] = lv_bar_create(c); lv_obj_set_size(bar[i], 380, 22); lv_obj_set_pos(bar[i], 140, y + 13);
    lv_obj_set_style_bg_color(bar[i], COL_LINE, 0); lv_obj_set_style_bg_opa(bar[i], 255, 0);
    lv_obj_set_style_bg_color(bar[i], COL_GREEN, LV_PART_INDICATOR);
    lblGot[i] = text(c, "", &lv_font_montserrat_20, COL_INK); lv_obj_set_pos(lblGot[i], 540, y + 12);
  }
  refreshBars();
}
static void pageRunning() {
  header(recipeName(cur), false);
  bars(262);
  lblNote = text(root, "Do not touch the cup.", &lv_font_montserrat_20, COL_SOFT); lv_obj_set_pos(lblNote, 24, 396);
  button(root, "STOP", 526, 362, 250, 100, COL_RED, lv_color_white(), onStop, 0, &lv_font_montserrat_36);
}
static void pageResult() {
  bool ok = note[0] == 0;
  header(ok ? "Done. Take the cup." : "It stopped", false);
  bars(262);
  lblNote = text(root, note, &lv_font_montserrat_20, COL_RED);
  lv_label_set_long_mode(lblNote, LV_LABEL_LONG_WRAP); lv_obj_set_width(lblNote, 480); lv_obj_set_pos(lblNote, 24, 366);
  button(root, "OK", 526, 362, 250, 100, COL_INK, lv_color_white(), onGo, HOME, &lv_font_montserrat_36);
}

// ------------------------------------------------------------------ setup
static void onCal(lv_event_t *e) {
  int k = (int)(intptr_t)lv_event_get_user_data(e);
  snprintf(note, sizeof note, "Working...");
  if (k == 0) command(MSG_CAL_ZERO, 0, 0);
  if (k == 1) command(MSG_CAL_WEIGHT, 0, calGrams * 100);
  if (k == 2) { calGrams = calGrams == 20 ? 50 : calGrams == 50 ? 100 : 20; note[0] = 0; go(SETUP); return; }
  if (k == 3) command(MSG_JOG, calCh, 8);
  if (k == 4) command(MSG_JOG, calCh, -8);
  if (k == 5) command(MSG_CAL_FLOW, calCh, 0);
  if (k == 6) command(MSG_CAL_SPOON, calCh, 0);
  if (k == 7) command(MSG_CAL_SPOON, calCh, 1);
  lv_label_set_text(lblNote, note);
}
static void onSpice(lv_event_t *e) { calCh = (int)(intptr_t)lv_event_get_user_data(e); note[0] = 0; go(SPICE); }
static void noteLine(int y) {
  lblNote = text(root, note, &lv_font_montserrat_20, COL_RED); lv_label_set_long_mode(lblNote, LV_LABEL_LONG_WRAP);
  lv_obj_set_width(lblNote, 752); lv_obj_set_pos(lblNote, 24, y);
}
static void pageSetup() {
  header("Setup", true);
  lv_obj_t *c = card(24, 82, 366, 330);
  lv_obj_set_pos(text(c, "Scale", &lv_font_montserrat_24, COL_INK), 20, 16);
  lblWeight = text(c, "", &lv_font_montserrat_20, COL_SOFT); lv_obj_set_pos(lblWeight, 120, 19);
  button(c, "1. Platform empty: set zero", 20, 62, 322, 76, COL_CARD, COL_INK, onCal, 0);
  char b[40]; snprintf(b, sizeof b, "2. Weight on: set %d g", calGrams);
  button(c, b, 20, 150, 322, 76, COL_CARD, COL_INK, onCal, 1);
  button(c, "Use another weight", 20, 238, 322, 76, COL_CARD, COL_SOFT, onCal, 2);
  c = card(410, 82, 366, 330);
  lv_obj_set_pos(text(c, "Spices", &lv_font_montserrat_24, COL_INK), 20, 16);
  for (int i = 0; i < NUM_CH; i++) button(c, SPICES[i], 20 + (i % 2) * 166, 62 + (i / 2) * 88, 156, 76, COL_CARD, COL_INK, onSpice, i);
  noteLine(428);
}
static void pageSpice() {
  char b[80]; snprintf(b, sizeof b, "Setup: %s", SPICES[calCh]); header(b, true);
  lv_obj_t *c = card(24, 82, 366, 330);
  lv_obj_set_pos(text(c, "Auger", &lv_font_montserrat_24, COL_INK), 20, 16);
  button(c, "Forward", 20, 62, 156, 76, COL_CARD, COL_INK, onCal, 3);
  button(c, "Back", 186, 62, 156, 76, COL_CARD, COL_INK, onCal, 4);
  button(c, "Cup on: learn flow (10 turns)", 20, 150, 322, 76, COL_CARD, COL_INK, onCal, 5);
  lblInfo = text(c, "", &lv_font_montserrat_20, COL_SOFT); lv_obj_set_pos(lblInfo, 20, 246);
  c = card(410, 82, 366, 330);
  lv_obj_set_pos(text(c, "Your teaspoon", &lv_font_montserrat_24, COL_INK), 20, 16);
  button(c, "1. Cup on: press here", 20, 62, 322, 76, COL_CARD, COL_INK, onCal, 6);
  button(c, "2. Add 1 level tsp: press here", 20, 150, 322, 76, COL_CARD, COL_INK, onCal, 7);
  lblWeight = text(c, "", &lv_font_montserrat_20, COL_SOFT); lv_obj_set_pos(lblWeight, 20, 246);
  noteLine(428);
}

static void refreshLive() {
  char b[80];
  if (lblLink) lv_label_set_text(lblLink, linked ? "" : LV_SYMBOL_WARNING " Dispenser not found");
  if (lblWeight) { if (linked) snprintf(b, sizeof b, "On the scale: %.2f g", (double)st.cupGrams); else b[0] = 0; lv_label_set_text(lblWeight, b); }
  if (lblInfo && haveStatus) { snprintf(b, sizeof b, "%.3f g per turn\n%.2f g per teaspoon", (double)st.gPerRev[calCh], (double)st.gPerTsp[calCh]); lv_label_set_text(lblInfo, b); }
}
static void build(void *) {
  lv_obj_clean(root);
  lblLink = lblWeight = lblNote = lblInfo = NULL;
  for (int i = 0; i < NUM_CH; i++) bar[i] = lblAmt[i] = lblGot[i] = NULL;
  switch (page) {
    case HOME: pageHome(); break;       case RECIPE: pageRecipe(); break;
    case RUNNING: pageRunning(); break; case RESULT: pageResult(); break;
    case SETUP: pageSetup(); break;     case SPICE: pageSpice(); break;
  }
  refreshLive();
}

// ------------------------------------------------------------------ public functions
void ui_init(const UiHooks &hooks) {
  hk = hooks;
  for (int i = 0; i < NUM_RECIPES; i++) if (!hk.load(i, amounts[i])) memcpy(amounts[i], RECIPES[i].eighths, NUM_CH);
  root = lv_scr_act();
  lv_obj_set_style_bg_color(root, COL_BG, 0); lv_obj_clear_flag(root, LV_OBJ_FLAG_SCROLLABLE);
  build(NULL);
}

static void finish(uint8_t err) {
  sending = watching = false;
  if (err == ERR_NONE) note[0] = 0;
  else if (err == ERR_NO_FLOW) snprintf(note, sizeof note, "%s %s", SPICES[st.ch < NUM_CH ? st.ch : 0], errText(err));
  else snprintf(note, sizeof note, "%s", errText(err));
  if (page == RUNNING) go(RESULT);
  else if (lblNote) { if (!err) snprintf(note, sizeof note, "Saved."); lv_label_set_text(lblNote, note); }
}

void ui_status(const StatusMsg &s) {
  st = s; haveStatus = true;
  if (st.job != job) return;                             // not about our last command
  if (cmd.type != MSG_STOP) sending = false;             // command arrived
  if (page == RUNNING) refreshBars();
  if (watching && st.state != ST_BUSY && st.state != ST_RUNNING) finish(st.err);
}

void ui_tick(bool isLinked) {
  linked = isLinked;
  if (sending) {
    sendTicks++;
    if (sendTicks % 3 == 0) hk.send(cmd);                // radio can lose a message, so repeat
    bool arrived = linked && haveStatus && st.job == job;
    if (sendTicks > 40 && !arrived) {
      CmdMsg m = cmd; m.type = MSG_STOP; hk.send(m);     // in case it did arrive but we cannot hear it
      sending = watching = false;
      snprintf(note, sizeof note, "No answer from the dispenser. Is it switched on?");
      if (page == RUNNING) go(RESULT); else if (lblNote) lv_label_set_text(lblNote, note);
    }
  }
  if (page == RUNNING && !sending && !linked && lblNote) lv_label_set_text(lblNote, "Lost contact. The dispenser stops by itself.");
  refreshLive();
}
