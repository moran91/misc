"use strict";
const post = (name, args = {}) => fetch("sim/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args) });
document.querySelectorAll("[data-do]").forEach((b) => b.addEventListener("click", () => post(b.dataset.do)));
document.querySelectorAll("[data-speed]").forEach((b) => b.addEventListener("click", () => post("speed", { speed: Number(b.dataset.speed) })));
const list = document.getElementById("fault");
document.getElementById("break").addEventListener("click", () => post("fault", { name: list.value }));
async function show() {
  try {
    const s = await (await fetch("sim/state")).json();
    if (!list.options.length) s.faults.forEach((f) => list.add(new Option(f, f)));
    document.getElementById("state").textContent = `Simulated time ${s.t} s, ${s.speed} x. Door ${s.door}, red button ${s.estop ? "pressed" : "free"}, window ${s.flap}, power ${s.power ? "on" : "off"}.`
      + ` The limit relay shows ${s.relay} C, its contact is ${s.loop ? "closed" : "open"}. Drum wall ${s.wall} C.`
      + (s.technician ? " The technician is here." : "") + (s.electrician ? " The electrician is here." : "")
      + (s.person ? " A simulated person also helps." : "");
    document.getElementById("broken").textContent = s.broken.length ? "Broken now: " + s.broken.join(", ") : "Nothing is broken.";
    document.getElementById("rules").textContent = s.rules.length ? s.rules.join("; ") : "No rule has been broken.";
  } catch { document.getElementById("state").textContent = "The simulation is not running."; }
}
setInterval(show, 700); show();
