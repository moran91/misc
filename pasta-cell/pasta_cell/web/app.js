"use strict";
let s = null, tab = "dishes", picked = null, asked = null, lost = 0, drawn = "", hideAlarm = false, records = null;
const $ = (id) => document.getElementById(id);
const STAGES = ["PREPARE", "FILL", "COOK", "SERVE", "MIX", "POUR", "WASH"];
const STATE = { waiting: "waiting", making: "being made", ready: "ready", served: "taken", failed: "not made", cancelled: "cancelled" };

// Small helper: el("div.card", "text", child, {click: f, attr: value})
function el(what, ...parts) {
  const [tag, ...cls] = what.split(".");
  const e = document.createElement(tag || "div");
  if (cls.length) e.className = cls.join(" ");
  for (const p of parts.flat(9)) {
    if (p === null || p === undefined || p === false) continue;
    if (p instanceof Node) e.append(p);
    else if (typeof p === "object") for (const [k, v] of Object.entries(p)) {
      if (k === "click") { e.addEventListener("click", v); e.dataset.live = "1"; }
      else if (k === "width") e.style.width = v;
      else if (v !== false && v !== null) e.setAttribute(k, v === true ? "" : v);
    } else e.append(String(p));
  }
  return e;
}
const btn = (text, f, cls = "", attrs = {}) => el("button" + (cls ? "." + cls : ""), text, { click: f, ...attrs });

let toastTimer = 0;
function toast(text) {
  $("toast").textContent = text; $("toast").hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { $("toast").hidden = true; }, 6000);
}
async function send(name, args = {}, good = "") {
  try {
    const r = await fetch("api/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args) });
    const a = await r.json();
    if (!r.ok) toast(a.error || "This did not work.");
    else if (a.text && name !== "order") toast(a.text);
    else if (good) toast(good);
    poll();
    return r.ok;
  } catch { toast("The machine did not answer. Try again."); return false; }
}
const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

// --- pages -----------------------------------------------------------------------------------------------
function noteCards() {
  return s.notes.map((n) => el(".note", el("b", n.title), n.text ? el("div", n.text) : null, n.do.length ? el("ol", n.do.map((d) => el("li", d))) : null));
}
function windowCard() {
  const w = s.window;
  if (s.flap === "open") return el(".card.window", "The window is open", el(".small", "Please close it when you are done."));
  if (w.state === "ready") return el(".card.window.take", s.flap === "unlocked" ? "Open the window, take the bowl" : "The bowl is ready, one moment", el(".small", `Order ${w.order}: ${w.label}`));
  if (w.state === "do_not_serve") return el(".card.window.bad", "Do not serve this bowl", w.confirmed ? el(".small", "Open the window, take it out and throw it away.")
    : btn("I will throw this bowl away", () => send("throw_away", {}, "The window opens")));
  return null;
}
function dishes() {
  const making = [];
  if (s.dish) {
    const at = STAGES.indexOf(s.dish.stage);
    making.push(el(".card", el("h2", `Now: ${s.dish.label}`), el("div", `Order ${s.dish.order}. ${s.dish.stage_label}`,
      s.temp && s.dish.stage === "COOK" ? `, ${Math.round(s.temp)} °C` : ""),
      el(".stages", STAGES.map((x, i) => el("i" + (i < at ? ".done" : i === at ? ".now" : "")))),
      s.next ? el(".small", `Next: ${s.next.label} (order ${s.next.order})${s.next.waits ? ". Its sauce is weighed already, it waits for the loading" : ""}`) : null));
  } else if (s.next) making.push(el(".card", el("h2", `Now: ${s.next.label}`), el("div", `Order ${s.next.order}. ${s.next.waits ? "Its sauce waits in the jug for the loading of cups" : "Sauce and pasta are being prepared"}`)));
  const open = s.orders.filter((o) => ["waiting", "making", "ready"].includes(o.state) || (s.clock - o.since < 900 && o.state === "failed"));
  const requests = s.requests.length ? el(".note", el("b", s.notes.some((n) => n.code === "LOAD_NOW") ? "The next dish waits for these cups" : "These cups will be needed next"),
    el("div", s.requests.map((r) => el("div", `${r.label} into place ${r.slot}`))), btn("Load cups", () => { tab = "load"; draw(true); })) : null;
  return el(".cols",
    el("div", el(".card", el("h2", "New order"), el(".menu", s.menu.map((d) =>
      btn([el("span", d.label), d.missing.length ? el("span.small", "cups have to be loaded") : null], () => send("order", { dish: d.id }, `${d.label} ordered`))))),
      el(".row", btn(s.paused ? "Go on with new dishes" : "No new dishes", () => send("pause", { on: !s.paused }), s.paused ? "go" : ""))),
    el("div", windowCard(), requests, noteCards(), making,
      el(".card", el("h2", "Orders"), open.length ? el("table", open.slice(-8).map((o) => el("tr", el("td", `${o.id}`, o.ref ? el("div.small", o.ref) : null),
        el("td", o.label), el("td", el(`span.state.${o.state}`, STATE[o.state] || o.state), o.why ? el("div.small", o.why) : null),
        el("td", o.can_cancel ? btn("Cancel", () => send("cancel", { order: o.id })) : "")))) : el(".small", "No orders"))));
}
function slotButton(n, loading) {
  const x = s.slots[n], want = s.requests.find((r) => r.slot === n), also = s.proposals.find((r) => r.slot === n), open = loading && s.lids[x.half] === "open";
  const cls = want ? "want" : x.s === "ok" ? (x.left_min > 0 ? "ok" : "old") : x.s === "empty" ? "" : x.s === "used" ? "used" : "bad";
  const text = want ? `Put in: ${want.label}` : x.s === "ok" ? x.label : s.held !== n && also ? (x.why ? `${x.why}. Better: ${also.label}` : `Free, for example: ${also.label}`) : x.s === "empty" ? "empty" : s.held === n ? "in the machine" : x.why || "used, take it out";
  return btn([el("strong", n.replace("-", " ")), el("span", text), el("span", x.s === "ok" && !want ? (x.left_min > 0 ? `${x.left_min} min, ${x.openings_left}x lid` : "too old") : "")],
    () => { if (!open) toast(loading ? "The lid over this place is closed." : "Press \"Load\" first."); else { picked = n; draw(true); } },
    `slot.${x.row === "big" ? "big" : "low"}${cls ? "." + cls : ""}${loading && !open ? ".shut" : ""}`);
}
function basketsOut() {
  const u = s.used_baskets;
  return btn(`Used baskets taken out (${u.n})`, () => ask("Is the place for used baskets empty now?", "Press Yes only when you have taken out all of them.", () => send("baskets_out", {}, "Noted")), u.steps ? "go" : "");
}
function cleanJug() {
  const noted = () => send("clean_jug", {}, "Noted: clean jug");
  return btn("Clean jug is in place", s.jug.kept_for === null ? noted
    : () => ask("Have you really changed the jug?", "The jug in the machine holds the weighed sauce for the next dish. Press Yes only when a clean, empty one stands there now.", noted));
}
function load() {
  const loading = s.mode === "loading", names = Object.keys(s.slots);
  const rows = [...new Set(names.map((n) => n.split("-")[1]))], letters = [...new Set(names.map((n) => n.split("-")[0]))];
  const other = s.loading_side === "left" ? "right" : "left", first = s.requests[0] && s.slots[s.requests[0].slot].half;
  return el("div",
    el(".row", loading ? [btn("Finished, start again", () => send("load_done"), "go"), cleanJug(), basketsOut()]
      : s.want === "loading" ? [el("b", "The doors are unlocked as soon as the present dish is finished and the loader stands aside."), btn("Do not load now", () => send("load_cancel"))]
        : [btn("Load left half", () => send("load", { side: "left" }), first === "left" ? "go" : ""),
          s.mode === "stopped" ? basketsOut() : null,
          btn("Load right half", () => send("load", { side: "right" }), first === "right" ? "go" : "")],
      el("span.small", loading && s.lids[s.loading_side] !== "open" ? `The ${s.loading_side || ""} lid is not open.` : loading ? `The ${s.loading_side || ""} lid is open. Fill it quickly: after 60 seconds the cups under it count as warm. For the ${other} half press "Finished" first.`
        : `Counter ${s.counter_c === null ? "?" : s.counter_c.toFixed(1)} °C. Sauce jug in use for ${s.jug.age_min ?? 0} min.`)),
    loading && s.jug.kept_for !== null ? el(".note", el("b", `The jug holds the weighed sauce for order ${s.jug.kept_for}`), el("div", "Do not touch it. Nothing may fall into it.")) : null,
    loading && s.alarm && !["POWER_UP", "STOPPED_BY_PERSON"].includes(s.alarm.code) ? el("p", el("b", `The machine has stopped: ${s.alarm.title}`)) : el("p", ""),
    el(".rack", rows.map((r) => letters.map((c) => s.slots[`${c}-${r}`] ? slotButton(`${c}-${r}`, loading) : el("span")))),
    el("p.small", "Back of the machine is at the bottom of this picture. Tap a place to say which cup you have put in."));
}
function sauces() {
  return el(".card", el("h2", "Sauce containers"), Object.entries(s.liquids).map(([k, l]) => {
    const part = Math.max(0, Math.min(1, l.left / l.full));
    return el(".sauce", el("b", l.label), el(".bar", el("i" + (part < 0.15 ? ".low" : ""), { width: `${Math.round(part * 100)}%` })),
      el("span", `${(l.left / 1000).toFixed(1)} of ${(l.full / 1000).toFixed(1)} kg`),
      btn("Filled up", () => ask(`Is the ${l.label} container full now?`, "Press Yes only if you have really filled it to the mark.", () => send("refilled", { liquid: k }, "Noted")), l.blocked || part < 0.15 ? "go" : ""));
  }));
}
const panel = (action, args = {}) => () => send("panel", { action, ...args });
function clean() {
  if (s.mode === "loading") return el(".card", el("h2", "The doors are unlocked"), el("p", "Motors and heat are off. Close all doors when you are ready, then press the button."),
    btn("Finished, start again", () => send("load_done"), "go"));
  if (s.mode !== "cleaning") return el(".card", el("h2", "Cleaning"), el("p", "The machine finishes the present dish first. While it cleans, no dishes are made."),
    btn(s.want === "cleaning" ? "Waiting for the present dish" : "Start cleaning", () => send("clean"), "go", { disabled: s.want === "cleaning" }));
  const busy = s.panel && s.panel.busy;
  return el(".card", el("h2", "Cleaning"), el("p", busy ? "Working" : (s.panel && s.panel.message) || "Choose a step."),
    el(".row", btn("Wash the drum", panel("wash"), "", { disabled: !!busy }), btn("Turn the drum down for wiping", panel("drum_down"), "", { disabled: !!busy }),
      btn("Turn the drum up", panel("drum_up"), "", { disabled: !!busy }),
      btn("Clean the sauce hoses", panel("clean_lines"), s.lines_left_min <= 30 ? "go" : "", { disabled: !!busy }),
      btn("Unlock the doors", () => ask("Unlock the doors", "The loader drives aside first. Then the motors go off and the doors are unlocked.", panel("doors")), "", { disabled: !!busy })),
    el("p.small", s.lines_left_min > 0 ? `The sauce hoses can be used for ${s.lines_left_min} more minutes.` : "The sauce hoses have to be cleaned before the next dish."), btn("Cleaning is finished", panel("done"), "go", { disabled: !!busy }));
}
const armLocked = () => (s.question || s.alarm || {}).arm === "locked";
function service() {
  if (s.mode === "manual") {
    const p = s.panel || {}, busy = !!p.busy, pos = p.pos || {};
    const jog = (axis, by) => btn(`${axis.toUpperCase()} ${by > 0 ? "+" : ""}${by}`, panel("jog", { axis, by }), "", { disabled: busy });
    return el("div", el(".card", el("h2", "Move by hand"), el("p", Object.entries(pos).map(([k, v]) => `${k} ${v}`).join("   ") || "position unknown", `   drum ${p.drum ?? "?"}°`),
      el("p", busy ? "Working" : p.message || ""),
      ["x", "y", "z", "tilt"].map((a) => el(".row", [-50, -10, -1, 1, 10, 50].filter((v) => a !== "tilt" || Math.abs(v) < 31).map((v) => jog(a, v))))),
      el(".card", el(".row", btn("Open tool", panel("tool", { open: true }), "", { disabled: busy }), btn("Close tool", panel("tool", { open: false }), "", { disabled: busy }),
        ["load", "cook", "pour"].map((x) => btn(`Drum ${x}`, panel("drum", { place: x }), "", { disabled: busy })),
        ["wash", "park"].map((x) => btn(`Trough ${x}`, panel("trough", { place: x }), "", { disabled: busy })),
        ["left", "right"].map((x) => [btn(`Open ${x} lid`, panel("lid", { side: x, open: true }), "", { disabled: busy }), btn(`Close ${x} lid`, panel("lid", { side: x, open: false }), "", { disabled: busy })]).flat(),
        Object.keys(s.liquids).map((k) => btn(`Pump 50 g ${s.liquids[k].label}`, panel("pump", { liquid: k, grams: 50 }), "", { disabled: busy })))),
      btn("Leave", panel("done"), "go", { disabled: busy }));
  }
  const test = (records || []).filter((r) => r.event === "overheat test").pop();
  return el("div",
    armLocked() ? el(".card", el("h2", "The arm hangs above the machine"),
      el("p", "The doors stay locked because the loader could not drive aside. It weighs about 10 kg and only one brake holds it. Secure it from outside or with a second person before anybody reaches under it."),
      btn("Unlock the doors (technician only)", () => ask("Are you the technician, and will you secure the arm before anybody reaches in?",
        "The brake of the lift is the only thing that holds the arm.", () => send("unlock_arm", {}, "The doors are unlocked")))) : null,
    el(".card", el("h2", "Service"), el(".row", btn("Move by hand", () => ask("Move by hand", "Only for trained people. The machine must be empty, all doors and the window closed. Look through the panes: nobody is inside while it can move.", () => send("manual"))),
    btn("Overheat test (electrician only)", () => ask("Overheat test", "The empty drum is heated to about 230 °C until the protection cuts. Only for the electrician, before the first cooking and after changes to cooker, sensors or wiring. Two more questions follow.",
      () => send("overheat")), "", { disabled: s.mode !== "ready" }),
    btn("Records of the last dishes", async () => { records = await (await fetch("api/records")).json(); draw(true); }))),
    records ? el(".card", el("table", records.filter((r) => !r.event).slice(-12).reverse().map((r) => el("tr", el("td", r.n), el("td", r.label || r.dish), el("td", r.temp_final_c ? `${Math.round(r.temp_final_c)} °C` : ""), el("td", r.result)))),
      test ? el("p", `Last overheat test ${test.at}: ${test.passed ? `passed, cut after ${test.cut_s} s` : `FAILED, ${test.why}`}`) : null) : null,
    s.warnings.length ? el(".card", el("h2", "Hints about the recipes"), s.warnings.map((w) => el("p.small", w))) : null);
}

// --- big messages ----------------------------------------------------------------------------------------
function ask(title, text, yes) { asked = { title, text, yes }; draw(true); }
function cover() {
  if (asked) return el(".cover.calm", el("h1", asked.title), el("p", asked.text), el(".row", btn("Yes", () => { const f = asked.yes; asked = null; draw(true); f(); }, "go"), btn("No", () => { asked = null; draw(true); })));
  if (picked) {
    const place = s.slots[picked].row, types = Object.entries(s.types).filter(([, t]) => t.place === place), w = [...s.requests, ...s.proposals].find((r) => r.slot === picked);
    const put = (type) => async () => { const n = picked; picked = null; draw(true); await send("set_slot", { slot: n, type }); };
    return el(".cover.calm", el("h1", `Place ${picked.replace("-", " ")}`), el("p", "What have you put here?"),
      el(".choice", types.map(([k, t]) => btn(t.label, put(k), w && w.type === k ? "go" : "")), btn("Nothing, the place is empty", put(null)), btn("Back", () => { picked = null; draw(true); })));
  }
  if (s.question && !(armLocked() && tab === "service")) return el(".cover", el("h1", s.question.title), el("p", s.question.text), el("ol", s.question.do.map((d) => el("li", d))),
    el(".row", Object.entries(s.question.options).map(([k, t]) => btn(t, () => send("answer", { choice: k }), k === "no" ? "" : "go"))));
  if (s.mode === "stopped" && s.alarm && !hideAlarm) {
    const calm = s.alarm.code === "POWER_UP" || s.alarm.code === "STOPPED_BY_PERSON";
    return el(".cover" + (calm ? ".calm" : ""), el("h1", s.alarm.title), s.alarm.text ? el("p", s.alarm.text) : null, el("ol", s.alarm.do.map((d) => el("li", d))),
      el(".row", s.alarm.locked ? btn("Repaired (technician only)", () => ask("Has a technician repaired it?", "Pressing Yes without a repair can be dangerous.", () => send("repaired")))
        : btn("Start", () => send("start"), "go"),
      WHEEL.includes(s.alarm.code) ? btn("Open the window", () => ask("Will you throw away every bowl that you take out?",
        "Nobody knows any more what is in them.", () => send("throw_away", {}, "The window opens"))) : null,
      SCALES.includes(s.alarm.code) ? btn("Scale repaired (technician only)", () => ask("Is the cup tool empty and the sauce jug taken off?",
        "The machine takes what the two scales show now as zero.", () => send("scales_zero", {}, "Noted: new zero"))) : null,
      armLocked() ? btn("Service page (technician only)", () => { hideAlarm = true; tab = "service"; draw(true); })
        : s.alarm.arm ? null : btn("Load cups", () => { hideAlarm = true; tab = "load"; draw(true); send("load"); })));
  }
  return null;
}

const WHEEL = ["WHEEL_BLOCKED", "WHEEL_HOME"];
const SCALES = ["WRIST_ZERO", "UNKNOWN_CUP", "JUG_SCALE", "JUG_SCALE_WRONG", "SCALES_DIFFER_AGAIN", "SCALE_BROKEN", "SCALE_RESTLESS", "CUP_STUCK_IN_TOOL"];

// --- drawing ---------------------------------------------------------------------------------------------
function draw(force = false) {
  if (!s) return;
  if (s.mode !== "stopped") hideAlarm = false;
  const key = JSON.stringify([tab, picked, !!asked, hideAlarm, { ...s, clock: 0, temp: Math.round(s.temp || 0), bath: 0, drum: 0, lid_open_s: 0, jug: [s.jug.state, s.jug.kept_for] }]);
  if (key === drawn && !force) return;                    // nothing new: do not redraw under somebody's finger
  drawn = key;
  $("lamp").className = s.mode === "stopped" ? "stopped" : s.dish || s.next ? "busy" : s.mode === "ready" ? "ready" : "busy";
  const MODE = { stopped: "Stopped", loading: "Loading cups", cleaning: "Cleaning", manual: "Moved by hand", overheat: "Overheat test", ready: s.paused ? "No new dishes" : "Ready for orders" };
  $("now").textContent = s.mode === "ready" && s.want ? "Finishing the present dish" : s.doing || (s.mode === "ready" && (s.dish || s.next) ? "Working" : MODE[s.mode]) || "Getting ready";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  const top = $("page").scrollTop;
  $("page").replaceChildren({ dishes, load, sauces, clean, service }[tab]());
  $("page").scrollTop = top;
  const c = cover();
  $("cover").style.top = document.querySelector("header").offsetHeight + "px";    // Stop and the tabs stay free
  $("cover").hidden = !c;
  $("cover").replaceChildren(...(c ? [c] : []));
}
function offline() {
  $("cover").hidden = false; drawn = "";
  $("cover").replaceChildren(el(".cover", el("h1", "No contact with the machine"), el("ol", el("li", "Wait one minute."), el("li", "If this message stays: switch the machine off and on again."), el("li", "If it comes back, call the technician."))));
}
async function poll() {
  try {
    const r = await fetch("api/state", { cache: "no-store" });
    if (!r.ok) throw 0;
    s = await r.json(); lost = 0; draw();
  } catch { if (++lost >= 4) offline(); }
}
$("stop").addEventListener("click", () => send("stop_now"));
$("tabs").addEventListener("click", (e) => { if (e.target.dataset.tab) { tab = e.target.dataset.tab; if (s && s.mode === "stopped") hideAlarm = tab !== "dishes"; draw(true); } });
setInterval(poll, 500);
poll();
