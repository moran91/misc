// steps.js - every building step: which parts, which tools, where the hands go. Millimetres, seconds.
// Bench steps show the tube the way the builder sees it best: motor on their left, outlet on their right (mirrored for you).
import * as THREE from './lib/three.module.min.js';
import { M, machine, SPICE, PLACE, springGeo, mesh, box, cylY, cylX, pipe, tube, alongX, rail, label, std, speckle, wire } from './machine.js';
import { solid, pose } from './person.js';
const V = (x, y, z) => new THREE.Vector3(x, y, z), G = (...o) => { const g = new THREE.Group(); g.add(...o); return g; }, PI = Math.PI;
const at = (o, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) => { o.position.set(x, y, z); o.rotation.set(rx, ry, rz); return o; };

// ---------------------------------------------------------------- parts
const clear = new THREE.MeshPhysicalMaterial({ color: 0xe6f8fb, roughness: .05, transparent: true, opacity: .2, side: 2, depthWrite: false, envMapIntensity: 1.7, clearcoat: 1 }), edge = new THREE.MeshStandardMaterial({ color: 0xc9f1f5, roughness: .25, transparent: true, opacity: .85 });
const wood = std(0xb98a55, .75), wood2 = std(0xa87845, .8), red = std(0xb3261a, .45), dark = std(0x23272a, .5), rubber = std(0x3a3f43, .8), yellow = std(0xf0b323, .45), white = std(0xf6f5f0, .55), cloth = std(0x5f86a0, .95), sand = std(0x8a5a35, 1);
const ring = (r, x) => { const t = mesh(new THREE.TorusGeometry(r, .9, 6, 44), edge, x, 0, 0, false); t.rotation.y = PI / 2; return t; };
const acrylic = (ro, ri, len) => G(alongX(tube(ro, ri, 0, len, clear)), ring((ro + ri) / 2, .5), ring((ro + ri) / 2, len - .5));   // along +x from 0
let caps = {};
function cap(centre, side, see) {                                     // 25 mm end cap, closed end 3 mm in front of the motor face
  const k = [centre, side] + ''; caps[k] ||= solid((x, y, z) => { const r = Math.hypot(y, z); let d = Math.max(r - 15.5, 3 - x, x - 28); d = Math.max(d, -Math.max(r - 12.6, 6 - x)); if (centre) d = Math.max(d, 4 - r); if (side) d = Math.max(d, -Math.max(Math.hypot(x - 13.5, z) - 5, 4 - y)); return d; }, [1, -18, -18], [30, 18, 18], .8);
  return mesh(caps[k], see ? new THREE.MeshPhysicalMaterial({ color: 0xf1f4f3, roughness: .2, transparent: true, opacity: .3, side: 2, depthWrite: false }) : white);
}
const bracket = () => G(box(3, 53, 50, M.bracket, 1.5, -1.5, 0), box(45, 2.5, 50, M.bracket, -20, -26.7, 0));
const motor = () => { const o = G(box(40, 42.3, 42.3, M.motor, -20, 0, 0, 3), box(8, 42.6, 42.6, M.alu, -4, 0, 0, 3), box(8, 42.6, 42.6, M.alu, -36, 0, 0, 3), cylX(2.5, 0, 24, M.steel), cylX(11, 0, 2, M.alu), box(12, 8, 18, M.white, -43, -12, 0, 1)); return o; };
const button = (r = 2.8, l = 6) => G(cylY(r, 0, 2.2, M.steel, 0, 0, r * .72, 20), cylY(r * .54, -l, 0, M.steel, 0, 0, r * .54, 14), cylY(r * .4, 2.0, 2.3, dark, 0, 0, r * .4, 6));       // head up, tip down
const coupling = (a = 1) => { const g = G(cylX(7, 8, 33, M.coup)); for (const [x, s] of [[13.5, 1], [27.5, 1], [27.5, -1], [13.5, -1]]) if (a || s > 0 || x > 20) g.add(cylY(2, s > 0 ? 6.6 : -7.1, s > 0 ? 7.1 : -6.6, dark, x, 0, 2, 14)); g.add(mesh(new THREE.CylinderGeometry(2.6, 2.6, 25.2, 18), dark, 20.5, 0, 0)); g.children.at(-1).rotation.z = PI / 2; return g; };
const spring = () => mesh(springGeo, M.steel, 9);
const tee = () => { const br = tube(15.5, 12.5, 14, 37, clear); br.position.x = 65; const o = G(alongX(tube(15.5, 12.5, 28, 102, clear)), br, ring(14, 28.4), ring(14, 101.6)); const t = mesh(new THREE.TorusGeometry(14, .9, 6, 44), edge, 65, 36.6, 0, false); t.rotation.x = PI / 2; o.add(t); return o; };
const reducer = () => { const m = pipe([[12.5, 0], [16, 0], [16, 21], [30, 35], [30, 59], [25, 59], [25, 37], [12.5, 23], [12.5, 0]], M.pvc); return m; };
const up = o => { o.rotation.z = PI / 2; return G(o); };               // stand a tube upright: +x becomes +y
const lid = () => pipe([[0, 18], [26, 18], [28, 16], [28, 0], [25, 0], [25, 14], [0, 14]], M.pvc);
// tools, tip at the origin and handle towards +y
const driver = (c = red, l = 62) => G(cylY(1.3, 0, l, M.steel, 0, 0, 1.3, 6), cylY(5, l, l + 8, dark, 0, 0, 8), cylY(8, l + 8, l + 66, c, 0, 0, 8.6, 10), cylY(8.6, l + 66, l + 74, dark, 0, 0, 5));
const drill = () => G(pipe([[0, 0], [2, 2], [2, 9], [4, 11], [4, 17], [5, 18], [5, 24], [7, 26], [7, 32], [9, 34], [9, 40], [3.2, 42], [3.2, 56]], M.brass), cylY(9, 52, 58, M.steel, 0, 0, 14), cylY(14, 58, 84, dark, 0, 0, 16), cylY(24, 84, 100, dark, 0, 0, 28), cylY(28, 100, 200, yellow, 0, 0, 27), cylY(27, 200, 212, dark, 0, 0, 20), box(34, 38, 112, yellow, 0, 158, -74, 12), box(36, 40, 40, rubber, 0, 158, -80, 12), box(64, 82, 34, dark, 0, 158, -146, 8), box(10, 14, 14, red, 0, 134, -36, 3));
const saw = () => G(box(.9, 9, 158, M.steel, 0, 4.5, 74), box(5, 7, 170, red, 0, 52, 74, 2), box(5, 52, 7, red, 0, 27, 156, 2), box(5, 52, 7, red, 0, 27, -8, 2), box(20, 26, 96, dark, 0, 22, -58, 9));
const clampy = () => G(box(76, 34, 14, wood2, 0, 17, -24.5, 3), box(76, 34, 14, wood2, 0, 17, 24.5, 3), cylY(3, 0, 1, M.steel), ...[-30, 30].map(x => { const s = mesh(new THREE.CylinderGeometry(3, 3, 96, 14), M.steel, x, 14, 4); s.rotation.x = PI / 2; const k = mesh(new THREE.CylinderGeometry(8, 8, 14, 6), dark, x, 14, 46); k.rotation.x = PI / 2; return G(s, k); }));
const roll = (r = 21) => { const m = pipe([[14, -6], [r, -6], [r, 6], [14, 6], [14, -6]], white); const a = pipe([[r, -7.5], [r + 3, -7.5], [r + 3, 7.5], [r, 7.5], [r, -7.5]], std(0x2f6fae)); return G(m, a); };
const strip = (l = 34) => box(12, .6, l, white, 0, 0, 0);
const tnut = () => G(box(10, 3.4, 5.6, M.bracket, 0, 0, 0, .6), cylY(2.2, 1.6, 1.9, dark));
const gusset = (s = 17) => { const g = new THREE.ExtrudeGeometry(new THREE.Shape([[0, 0], [s, 0], [0, s]].map(p => new THREE.Vector2(...p))), { depth: 3, bevelEnabled: false }); return G(mesh(g, M.bracket, 0, 0, -8), mesh(g, M.bracket, 0, 0, 5), box(s, 2.6, 16, M.bracket, s / 2, 1.3, 0), box(2.6, s, 16, M.bracket, 1.3, s / 2, 0)); };
const spiceTex = SPICE.map((s, i) => speckle(s, i > 2)), spiceMat = i => new THREE.MeshStandardMaterial({ map: spiceTex[i], roughness: .95, envMapIntensity: .55 });
function board() {
  const g = G(box(110, 2, 84, M.pcb, 0, 1, 0), box(25, 4, 18, std(0xc9ccd0, .3, .9), 22, 4, 26), box(22, 9, 10, dark, -40, 6, 24), box(20, 11, 12, M.green, 0, 7, 30)); const dips = [];
  [-38, -19, 0, 19, 38].forEach((x, i) => { g.add(box(3, 8, 16, dark, x - 7.6, 6, -8), box(3, 8, 16, dark, x + 7.6, 6, -8), box(9, 3, 7, red, x, 3.6, -9), box(12, 7, 6, M.white, x, 5, -34)); for (let k = 0; k < 3; k++) { const s = box(1.7, 1.8, 2.4, white, x - 2.6 + k * 2.6, 5.6, -7.7); g.add(s); dips.push([s, k, i]); } });
  g.dips = dips; return g;
}
const drv = () => { const g = G(box(15.4, 1.6, 20.4, std(0x1c3f86, .5), 0, 0, 0), box(9, 3, 9, dark, 0, 2, 0)), h = G(box(9, 2, 9, M.alu, 0, 0, 0)); for (let k = -3; k <= 3; k += 2) h.add(box(1, 5, 9, M.alu, k * 1.25, 3, 0)); h.position.y = 4.4; g.add(h, cylY(1.6, .8, 2.4, M.brass, 5.4, 7.2)); for (const x of [-6.6, 6.6]) g.add(box(1.4, 6, 18, M.brass, x, -3.4, 0)); g.sink = h; return g; };
const note = (w, h, t, s) => { const l = label(t, w, h, '#fff7ea', '#231815', s); l.rotation.x = -PI / 2; return l; };

export const mc = machine();
// ---------------------------------------------------------------- a small language for the steps
const D = { R: [V(.22, -.3, .93), V(.86, -.5, 0)], L: [V(-.22, -.3, .93), V(-.86, -.5, 0)] }; // hands come from behind and from the side, so the part stays in view
export const STEPS = [];
function step(title, dur, tools, parts, say, cams, make) {
  const S = { title, dur, tools, parts, say, cams, group: new THREE.Group(), items: {}, hands: { R: [], L: [] }, tags: [], arrows: [], fx: [], mc: false };
  const A = {
    S, add(n, o, p = [0, 0, 0], r = [0, 0, 0], par) { const g = G(o); g.userData = { p: V(...p), r: new THREE.Quaternion().setFromEuler(new THREE.Euler(...r)), mv: [], sp: [], win: null, o }; (par ? S.items[par] : S.group).add(g); S.items[n] = g; return o; },
    mv(n, a, b, p, r) { S.items[n].userData.mv.push([a, b, p && V(...p), r && new THREE.Quaternion().setFromEuler(new THREE.Euler(...r))]); return A; },
    spin(n, a, b, ax, k) { S.items[n].userData.sp.push([a, b, V(...ax), k]); return A; },
    show(n, a, b = 99) { S.items[n].userData.win = [a, b]; return A; },
    hand(s, a, b, n, p, ps, o = {}) { S.hands[s].push({ a, b, n, p: V(...p), ps, f: (o.f ? V(...o.f) : D[s][0].clone()).normalize(), nn: o.n ? V(...o.n) : D[s][1], tw: o.tw }); return A; },
    R: (...x) => A.hand('R', ...x), L: (...x) => A.hand('L', ...x),
    rest(s, a, b) { return A.hand(s, a, b, null, s === 'R' ? [-205, 16, -190] : [205, 16, -190], pose.flat, { f: [s === 'R' ? .3 : -.3, 0, 1], n: [0, -1, 0] }); },
    tag(a, b, n, p, t) { S.tags.push({ a, b, n, p: V(...p), t }); return A; },
    arrow(a, b, p, d, k = 1) { S.arrows.push({ a, b, p: V(...p), d: V(...d).normalize(), k }); return A; },
    turn(a, b, p, ax, k = 1) { S.arrows.push({ a, b, p: V(...p), d: V(...ax).normalize(), k, round: true }); return A; },
    fx(f) { S.fx.push(f); return A; }
  };
  A.rest('R', -1, 0).rest('L', -1, 0); make(A); STEPS.push(S);
}

// the tube on its piece of wood. Inside group T, +x runs from motor to outlet, which is to the LEFT on screen.
const PX = 96, AY = 46.5, PZ = -70, W = (x, y = 0, z = 0) => [PX - x, AY + y, PZ - z];
function base(A, n) {
  A.add('T', new THREE.Group(), [PX, AY, PZ], [0, PI, 0]);
  A.add('wood', G(box(300, 18, 96, wood, 60, -37, 0, 1.5)), [0, 0, 0], [0, 0, 0], 'T');
  if (n > 0) A.add('bracket', bracket(), [0, 0, 0], [0, 0, 0], 'T');
  if (n > 1) { A.add('motor', motor(), [0, 0, 0], [0, 0, 0], 'T'); for (const y of [-15.5, 15.5]) for (const z of [-15.5, 15.5]) A.add('m3' + y + z, up(button(2.8, 8)).rotateZ(-PI), [3, y, z], [0, 0, 0], 'T'); }
  if (n > 2) A.add('cap', cap(1, 1, n > 2.5), [0, 0, 0], [0, 0, 0], 'T');
  if (n > 3) { A.add('rot', G(coupling(), spring()), [0, 0, 0], [0, 0, 0], 'T'); A.add('lock', button(3.8, 5), [13.5, 8.6, 0], [0, 0, 0], 'rot'); }
  if (n > 4) { A.add('tape', G(alongX(tube(16, 15.6, 7, 20, std(0xd9b36a, .8)))), [0, 0, 0], [0, 0, 0], 'T'); A.add('t30', acrylic(12.5, 10.5, 30), [18, 0, 0], [0, 0, 0], 'T'); A.add('tee', tee(), [0, 0, 0], [0, 0, 0], 'T'); A.add('t80', acrylic(12.5, 10.5, 80), [80, 0, 0], [0, 0, 0], 'T'); }
}
const screwM3 = [0, 0, -PI / 2];                                          // tool standing up -> pointing back at the motor
const p = pose.pinch;

// ---------------------------------------------------------------- the steps
step('What you need', 11, 'Everything on the bench', 'Nothing yet', [[0, 'Most parts and tools are on the order list. Lay them out before you start.'], [4.2, 'From home, or added to the same order: a drill, a 3.2 mm drill bit, a set of hex keys, a screwdriver, sandpaper, a clamp, a ruler and a marker.'], [8.2, 'Wear safety glasses when you saw or drill. No gloves near a turning drill.']],
  [[0, [90, 400, 980], [0, 265, -150]], [4, [40, 420, 640], [0, 60, -40]], [11, [-70, 400, 640], [0, 70, -40]]], A => {
    A.add('drill', at(drill(), 0, 28, 0, PI / 2 * 0, 0, PI / 2), [262, 0, -30], [0, .25, 0]); A.add('saw', at(saw(), 0, 3, 0, 0, 0, PI / 2), [-150, 0, -60], [0, -.2, 0]);
    A.add('d1', at(driver(), 0, 9, 0, PI / 2), [-80, 0, -70]); A.add('d2', at(driver(yellow), 0, 9, 0, PI / 2), [-40, 0, -70]); A.add('clamp', clampy(), [32, 0, -60], [0, .15, 0]);
    A.add('ptfe', roll(), [95, 7.5, 75]); A.add('paper', box(70, 1, 50, sand, 0, 1, 0), [20, 0, 100], [0, .2, 0]); A.add('ruler', G(box(200, 1.5, 24, M.alu, 0, 1, 0), note(190, 8, '0    2    4    6    8    10    12    14    16    18', 30)), [-130, 0, 130], [0, .06, 0]);
    A.R(.6, 1.6, null, [-150, 90, -120], p(20, 1)).R(3.8, 4.8, 'saw', [-22, 14, -58], pose.point, { f: [.2, -.6, .75], n: [0, -.8, -.6] }).R(6, 6.8, 'd1', [0, 16, 90], pose.point, { f: [.3, -.6, .7], n: [0, -.8, -.6] }).rest('R', 8.2, 9.2);
    A.L(4.6, 5.6, 'drill', [-150, 74, 0], pose.point, { f: [.05, -.6, .75], n: [0, -.8, -.6] }).L(8, 9, null, [120, 430, -250], pose.point, { f: [-.6, .75, .2], n: [0, -.2, -1] }).rest('L', 10, 11);
    const T = (n, q, t) => A.tag(2.5, 11, n, q, t); T('drill', [-150, 60, 0], 'Drill + step bit'); T('saw', [-50, 8, 60], 'Fine saw'); T('d1', [0, 20, 80], 'Hex keys'); T('d2', [0, 20, 105], 'Screwdriver'); T('clamp', [0, 36, 0], 'Clamp'); T('ptfe', [0, 8, 0], 'PTFE tape'); T('paper', [0, 2, 0], 'Sandpaper'); T('ruler', [0, 2, 0], 'Ruler');
  });

step('Saw the tubes', 13, 'Fine saw, ruler, marker, cloth', '25 mm and 50 mm clear tube', [[0, 'Mark the 25 mm tube at 30, 40 and 80 mm. Hold it in a cloth on a piece of wood.'], [3, 'Saw with long, slow strokes. Let the saw do the work: acrylic cracks if you force it.'], [9, 'Every spice needs these three pieces, plus 98 mm of the 50 mm tube for its jar.']],
  [[0, [40, 250, 330], [-10, 40, -60]], [3, [-120, 190, 210], [-45, 35, -60]], [8.4, [-110, 200, 230], [-40, 35, -60]], [10, [10, 260, 330], [0, 25, -40]], [13, [30, 250, 320], [0, 25, -40]]], A => {
    A.add('block', box(270, 24, 84, wood, 0, 12, 0, 2), [5, 0, -70]);
    A.add('p30', acrylic(12.5, 10.5, 30), [-91, 36.5, -70]); A.add('p40', acrylic(12.5, 10.5, 40), [-60.6, 36.5, -70]); A.add('p80', acrylic(12.5, 10.5, 80), [-20, 36.5, -70]); A.add('rest', acrylic(12.5, 10.5, 70), [60.4, 36.5, -70]);
    for (const [i, x] of [-60.8, -20.2, 60.2].entries()) A.add('mk' + i, alongX(tube(12.8, 12.4, -.6, .6, dark)), [x, 36.5, -70]).castShadow = false;
    A.add('rag', solidRag(), [92, 36.5, -70]); A.add('saw', saw(), [-160, 70, -110]);
    A.L(.2, 1.1, 'rag', [0, 0, 0], pose.wrap(17)).R(.4, 1.4, 'saw', [0, 22, -58], pose.wrap(12.5), { f: [.55, -.72, .42], n: [.8, .6, 0] });
    A.mv('saw', 1.6, 2.6, [-60.6, 50, -120]).mv('saw', 2.8, 5.6, [-60.6, 24.5, -120]).mv('p30', 5.6, 6, [-104, 36.5, -70]).mv('saw', 5.7, 6.4, [-20.2, 52, -120]).mv('saw', 6.5, 8.6, [-20.2, 24.5, -120]).mv('p40', 8.6, 9, [-68, 36.5, -70]).mv('saw', 8.9, 9.7, [-190, 0, -60], [0, 0, -PI / 2]);
    A.fx((t, I) => { if (t > 2.7 && t < 5.6 || t > 6.4 && t < 8.6) I.saw.position.z += 34 * Math.sin(t * 7.5); }); A.rest('R', 9.9, 10.8);
    A.add('jar', acrylic(25, 23, 98), [-75, 25, 30]); A.show('jar', 9.4); A.mv('p30', 9.6, 10.4, [-125, 36.5, -70]).mv('p40', 9.6, 10.4, [-80, 36.5, -70]);
    A.arrow(2.8, 5.6, [-60, 88, -40], [0, 0, 1]); A.tag(.8, 5.4, 'p30', [15, 13, 0], '30 mm').tag(.8, 8.4, 'p40', [20, 13, 0], '40 mm').tag(.8, 8.4, 'p80', [40, 13, 0], '80 mm').tag(9.6, 13, 'p30', [15, 13, 0], '30 mm').tag(9.6, 13, 'p40', [20, 13, 0], '40 mm').tag(9.6, 13, 'p80', [40, 13, 0], '80 mm').tag(9.6, 13, 'jar', [49, 25, 0], 'Jar, 98 mm');
  });
function solidRag() { return alongX(pipe([[13, -30], [17.5, -30], [18.5, -10], [16.8, 4], [18.4, 18], [17, 30], [13, 30]], cloth)); }

step('Smooth the edges', 8, 'Fine sandpaper, water', 'The cut pieces', [[0, 'Rub every cut edge until it feels smooth, inside and outside.'], [4.6, 'A sharp edge scrapes the spring and drops plastic into the spice, so rinse off all the dust and dry the pieces.']],
  [[0, [-40, 230, 290], [-10, 70, -60]], [3, [-30, 190, 200], [-30, 78, -50]], [8, [-10, 190, 210], [-25, 78, -50]]], A => {
    A.add('t', acrylic(12.5, 10.5, 80), [0, 13, -30]); A.add('p', G(box(3, 44, 44, wood2, 0, 0, 0, 1), box(1.2, 44, 44, sand, 2, 0, 0)), [-120, 24, -50]);
    A.L(.1, .9, 't', [52, 0, 0], pose.wrap(12.5)).mv('t', 1, 1.9, [-28, 84, -50]).R(.1, .9, 'p', [-2, -16, -8], p(5, 1), { f: [.93, -.1, .3], n: [.1, .9, .3] }).mv('p', 1, 2, [-31, 84, -50]);
    A.fx((t, I) => { if (t > 2.1 && t < 6.6) { I.p.position.y += 10 * Math.sin(t * 9); I.p.position.z += 10 * Math.cos(t * 9); } }); A.turn(2.2, 6.4, [-58, 84, -50], [1, 0, 0], .9);
    A.mv('p', 6.8, 7.6, [-120, 24, -50]);
  });

step('Drill the end cap', 14, 'Drill, step drill bit, clamp', '25 mm end cap', [[0, 'Put the cap in the clamp, never in your fingers. Closed side up.'], [3, 'Drill slowly through the centre until the hole is 8 mm wide. The motor shaft goes through here.'], [7, 'Turn the cap on its side. Mark a point 10 mm from the closed end.'], [9.2, 'Drill the side hole 10 mm wide. Later you reach a screw through it. Brush out all the chips.']],
  [[0, [-30, 260, 330], [10, 70, -60]], [3, [40, 150, 190], [0, 45, -60]], [6.8, [40, 150, 190], [0, 45, -60]], [8.6, [30, 175, 170], [0, 38, -60]], [14, [50, 165, 165], [0, 40, -60]]], A => {
    A.add('clamp', clampy(), [0, 0, -70]); const c = G(cap(0, 0)), c1 = G(cap(1, 0)), c2 = G(cap(1, 1)); A.add('c', G(c, c1, c2), [0, 40, -70], [0, 0, -PI / 2]); A.add('dr', drill(), [-150, 30, -110], [0, 0, 0]);
    A.fx((t, I) => { c.visible = t < 5.2; c1.visible = t >= 5.2 && t < 11; c2.visible = t >= 11; if (t > 2.8 && t < 6 || t > 9.2 && t < 12) I.dr.rotateOnAxis(V(0, 1, 0), 0); const s = I.dr.userData.o.children; for (const k of [0, 2]) s[k].rotation.y = t > 2.8 && t < 6 || t > 9.2 && t < 12 ? t * 40 : 0; });
    A.L(.2, 1, 'clamp', [30, 14, 46], p(18, 1)).turn(1, 2.6, [30, 14, 62], [0, 0, 1], .6);
    A.R(.3, 1.3, 'dr', [0, 158, -74], pose.wrap(17), { f: [.5, -.8, .1], n: [.85, .5, 0] }).mv('dr', 1.6, 2.8, [0, 43, -70]).mv('dr', 3, 5.6, [0, 22, -70]).mv('dr', 5.8, 6.8, [-130, 70, -90]);
    A.L(6.6, 7.2, 'c', [15, 0, 0], p(26, 1)).mv('c', 7.3, 7.8, [0, 78, -70]).mv('c', 7.8, 8.5, [-15, 78, -70], [0, 0, 0]).mv('c', 8.5, 9, [-15, 36, -70]).L(9.1, 9.7, 'clamp', [30, 14, 46], p(18, 1));
    A.mv('dr', 8.4, 9.4, [-1.5, 55, -70]).mv('dr', 9.5, 11.6, [-1.5, 24, -70]).mv('dr', 11.9, 12.8, [-140, 50, -100]).rest('R', 13, 14);
    A.arrow(3, 5.6, [44, 100, -40], [0, -1, 0]).arrow(9.6, 11.6, [44, 100, -40], [0, -1, 0]); A.tag(5.4, 7.2, 'c', [3, 0, 0], 'Centre hole, 8 mm').tag(7.4, 9.4, 'c', [13.5, 15, 0], '10 mm from the closed end').tag(12, 14, 'c', [13.5, 15, 0], 'Side hole, 10 mm');
  });

step('Bolt down the bracket, then the motor', 15, '2, 2.5 and 3 mm hex keys', 'L-bracket, motor, 4 short M3 screws', [[0, 'Screw the empty bracket to the wood first. Once the motor is on, you cannot reach these two screws.'], [5, 'Push the motor against the bracket so its shaft comes out through the big hole.'], [7.6, 'Put in four short M3 screws from the front. Start all four by hand, then tighten them.']],
  [[0, [-40, 280, 360], [60, 60, -60]], [2.5, [80, 230, 250], [100, 40, -60]], [5, [40, 210, 270], [90, 50, -60]], [8, [-70, 165, 175], [80, 55, -65]], [15, [-90, 175, 190], [80, 55, -65]]], A => {
    base(A, 1); A.items = A.S.items; A.S.items.bracket.userData.p.set(0, 60, 0); A.mv('bracket', 1, 1.8, [0, 0, 0]).L(0, .8, 'bracket', [1.5, 18, 0], p(50, 1)).L(2, 2.7, null, [168, 28, -70], pose.flat, { f: [-.35, -.1, .93], n: [0, -1, 0] });
    [-14, 14].forEach((z, i) => { A.add('w' + i, button(4, 10), [-22, 8, z], [0, 0, 0], 'T'); A.mv('w' + i, 2.4 + i * 1.3, 3.4 + i * 1.3, [-22, -25.4, z]); A.show('w' + i, 2.2 + i * 1.2); });
    A.add('k', driver(yellow), [-60, 9, 30], [0, 0, PI / 2]); A.R(.6, 1.6, 'k', [0, 100, 0], p(17), { tw: [2.4, 4.8] }).mv('k', 1.7, 2.3, W(-22, 11, -14), [0, 0, 0]).mv('k', 2.4, 3.4, W(-22, -23, -14)).mv('k', 3.4, 3.7, W(-22, 11, 14)).mv('k', 3.7, 4.7, W(-22, -23, 14)).mv('k', 4.8, 5.4, [-60, 60, -60]).spin('k', 2.4, 3.4, [0, 1, 0], -3).spin('k', 3.7, 4.7, [0, 1, 0], -3);
    A.add('motor', motor(), [-84, -25, -110], [0, 0, 0], 'T'); A.L(4.7, 5.4, 'motor', [-22, 0, 0], p(43, 1)).mv('motor', 5.4, 6.2, [-40, 0, 0]).mv('motor', 6.2, 7, [0, 0, 0]); A.arrow(5.4, 7, [150, 90, -40], [-1, 0, 0]);
    let i = 0; for (const [y, z] of [[15.5, 15.5], [-15.5, -15.5], [15.5, -15.5], [-15.5, 15.5]]) { const a = 7.6 + i * 1.6, n = 's' + i++; A.add(n, up(button(2.8, 8)).rotateZ(-PI), [40, y, z], [0, 0, 0], 'T'); A.show(n, a - .3); A.mv(n, a, a + .5, [14, y, z]).mv(n, a + .5, a + 1.3, [3, y, z]).mv('k', a - .5, a, W(42.5, y, z), [0, 0, PI / 2]).mv('k', a, a + .5, W(16.5, y, z)).mv('k', a + .5, a + 1.3, W(5.5, y, z)).spin('k', a + .5, a + 1.3, [0, 1, 0], -3); }
    A.S.hands.R[1].tw = [2.4, 14]; A.mv('k', 14.1, 14.8, [-60, 9, 30]); A.tag(.4, 4.6, 'bracket', [1.5, 24, 0], 'L-bracket').tag(2.6, 4.6, 'w1', [0, 2, 0], 'Foot screws first').tag(7.2, 9, 'motor', [22, 0, 0], 'Shaft').tag(9.4, 14, 's1', [0, 0, 0], 'M3 screws');
  });

step('Put the cap on the shaft', 7, 'Only your hands', 'The drilled end cap', [[0, 'Hold the cap with its closed side towards the motor and the side hole on top.'], [2.4, 'Slide it over the shaft until it sits flat against the bracket. The shaft must turn freely in the hole.']],
  [[0, [60, 230, 210], [40, 55, -60]], [7, [20, 170, 180], [70, 52, -65]]], A => { base(A, 2); A.add('cap', cap(1, 1), [110, 24, 0], [0, 0, 0], 'T'); A.R(0, .9, 'cap', [18, 0, 0], p(31, 1), { f: [.5, -.2, .8] }).L(.2, 1.2, 'motor', [-22, 0, 0], p(43, 1)).mv('cap', 1, 2.2, [40, 0, 0]).mv('cap', 2.4, 4, [0, 0, 0]).rest('R', 4.8, 5.7); A.arrow(2, 4, [30, 92, -40], [1, 0, 0]); A.tag(.6, 7, 'cap', [13.5, 15, 0], 'Side hole on top'); });

step('Twist the spring onto the coupling', 12, '2 mm hex key', 'Coupling, 150 mm steel spring', [[0, 'The coupling has two small screws at each end. Take one screw out of one end.'], [5, 'Push the spring over the coupling at that same end, and twist it in the direction that opens the coil.'], [8.6, 'Keep twisting until the spring covers the whole coupling. It should be tight.']],
  [[0, [10, 240, 230], [10, 70, -70]], [2, [12, 225, 45], [16, 78, -72]], [4.8, [10, 220, 60], [10, 78, -72]], [6.5, [-60, 230, 220], [-25, 75, -70]], [12, [-20, 215, 190], [-10, 76, -70]]], A => {
    A.add('co', coupling(0), [40, 78, -70], [0, PI, 0]); A.add('g', cylY(2, 0, 5, dark, 0, 0, 2, 12), [26.5, 80.5, -70]); A.add('sp', spring(), [-130, 18, -70], [0, PI, 0]); A.add('k', driver(yellow), [-60, 9, 30], [0, 0, PI / 2]);
    A.L(0, .8, 'co', [31, 0, 0], p(15)).L(4.2, 4.9, 'co', [30, 0, 0], p(15)); A.R(.2, 1, 'k', [0, 100, 0], p(17), { tw: [1.9, 3.4] }).mv('k', 1, 1.7, [26.5, 85.5, -70], [0, 0, 0]).mv('k', 1.9, 3.4, [26.5, 98, -70]).mv('g', 1.9, 3.4, [26.5, 93, -70]).spin('k', 1.9, 3.4, [0, 1, 0], 4).mv('k', 3.5, 4.4, [-60, 9, 30], [0, 0, PI / 2]).mv('g', 3.5, 4.2, [70, 2, 0]);
    A.R(4.8, 5.5, 'sp', [96, 0, 0], p(19, 1)); A.mv('sp', 5.5, 6.6, [12, 78, -70]).mv('sp', 6.8, 10.8, [40, 78, -70]).spin('sp', 6.8, 10.8, [1, 0, 0], 4.6); A.S.hands.R.at(-1).tw = [6.8, 10.8, 1]; A.turn(6.8, 10.8, [-74, 78, -70], [1, 0, 0], .8);
    A.tag(.8, 3.4, 'g', [0, 5, 0], 'Take this one out').tag(5.4, 12, 'sp', [130, 9, 0], 'Spring, 2 mm wire').tag(.8, 4.6, 'co', [22, -7, 0], 'Coupling');
  });

step('Fix the coupling to the motor', 11, '2 mm hex key', 'Coupling with spring', [[0, 'Slide the coupling into the cap and onto the shaft until it touches the bottom. Then pull it back 1 to 2 mm so nothing rubs.'], [4.6, 'The cap is drawn see-through here. Turn the spring until the small screw is under the side hole.'], [7, 'Reach through the side hole with the hex key and tighten the screw firmly onto the shaft.']],
  [[0, [-120, 200, 270], [20, 60, -65]], [4, [30, 150, 150], [75, 52, -65]], [7, [55, 130, 105], [80, 52, -68]], [11, [60, 125, 105], [80, 54, -68]]], A => {
    base(A, 3); A.S.items.T.add(A.S.items.cap); A.add('rot', G(coupling(0), spring()), [150, 14, 0], [PI, 0, 0], 'T'); A.R(0, .8, 'rot', [110, 0, 0], p(19, 1)).L(.2, 1, 'motor', [-22, 0, 0], p(43, 1)).mv('rot', .9, 2, [40, 0, 0]).mv('rot', 2, 3.3, [-2, 0, 0]).mv('rot', 3.6, 4.2, [0, 0, 0]).spin('rot', 4.6, 6.2, [1, 0, 0], -1); A.S.hands.R.at(-1).tw = [4.6, 6.2, 1];
    A.add('k', driver(yellow), [-60, 9, 30], [0, 0, PI / 2]); A.R(6.3, 7, 'k', [0, 100, 0], p(17), { tw: [7.9, 9.8] }).mv('k', 7, 7.8, W(13.5, 7.2), [0, 0, 0]).spin('k', 7.9, 9.8, [0, 1, 0], -2.5).mv('k', 10, 10.8, [-60, 9, 30], [0, 0, PI / 2]); A.S.items.rot.children[0].children[0].add(cylY(2, 6.6, 7.3, dark, 13.5, 0, 2, 14)); A.S.items.rot.children[0].children[0].children.at(-1).rotation.x = 0;
    A.arrow(1, 3.3, [20, 96, -40], [1, 0, 0]).arrow(3.5, 4.3, [30, 96, -40], [-1, 0, 0], .7).turn(4.7, 6.2, [-30, 46, -70], [1, 0, 0], .8); A.tag(3.4, 6, 'rot', [8, -8, 0], 'Gap of 1 to 2 mm').tag(7, 11, 'cap', [18, -13, 0], 'Side hole');
  });

step('Lock the spring', 11, '2.5 mm hex key', 'M4 x 6 button-head screw, tape', [[0, 'Turn the spring half a turn. The empty screw hole is now under the side hole.'], [2.8, 'Put the short M4 screw through the hole, between two coils, and tighten it. Its head presses the spring down.'], [7.4, 'Cover the side hole with tape, so spice stays in and dust stays out.']],
  [[0, [40, 150, 150], [78, 52, -68]], [3, [55, 130, 105], [80, 54, -68]], [7, [50, 140, 120], [80, 54, -68]], [11, [20, 170, 180], [70, 54, -68]]], A => {
    base(A, 3); A.add('rot', G(coupling(0), spring()), [0, 0, 0], [PI, 0, 0], 'T'); A.L(0, .7, 'motor', [-22, 0, 0], p(43, 1)).R(0, .7, 'rot', [90, 0, 0], p(19, 1), { tw: [.9, 2.2, 1] }).spin('rot', .9, 2.2, [1, 0, 0], .5).turn(.9, 2.3, [-30, 46, -70], [1, 0, 0], .8);
    A.add('sc', button(3.8, 5), [-57.7, 9, 30], [0, 0, PI / 2]); A.add('k', driver(red), [-60, 9, 30], [0, 0, PI / 2]); A.R(2.4, 3.1, 'k', [0, 100, 0], p(17), { tw: [4.3, 6] }); for (const [n, d] of [['sc', 0], ['k', 2.3]]) A.mv(n, 3.2, 4.2, W(13.5, 17 + d), [0, 0, 0]).mv(n, 4.3, 6, W(13.5, 8.6 + d)).spin(n, 4.3, 6, [0, 1, 0], -3); A.mv('k', 6.3, 7, [-60, 9, 30], [0, 0, PI / 2]);
    A.add('tp', G(box(24, .5, 24, std(0xe0b45c, .7), 0, 0, 0)), [-30, 60, -10]); A.show('tp', 7, 9); A.add('tw', G(alongX(tube(16.1, 15.6, 5, 22, std(0xe0b45c, .7)))), [0, 0, 0], [0, 0, 0], 'T'); A.show('tw', 9); A.R(7.1, 7.7, 'tp', [-6, 0, 0], p(3)).mv('tp', 7.8, 8.8, W(13.5, 16)).R(8.9, 9.5, null, W(13.5, 18), p(26, 1)).rest('R', 10, 11);
    A.tag(3, 7, 'sc', [0, 2, 0], 'M4 x 6 button head').tag(9, 11, 'T', [13.5, 16, 0], 'Tape over the hole');
  });

step('Push the tubes together', 14, 'PTFE tape, no glue', '30 mm tube, clear tee, 80 mm outlet tube', [[0, 'Wrap white PTFE tape around the tube ends, two or three turns, until they fit tightly.'], [3.6, 'Push the 30 mm tube over the spring and 10 mm into the cap.'], [6.4, 'Push on the clear tee, with its open side up.'], [9.2, 'Push in the 80 mm outlet tube. The spring must end 2 to 3 mm inside it. Trim the tube if needed.'], [12, 'Turn the spring with your fingertips. It may touch the tube, but nothing should stop it.']],
  [[0, [-150, 270, 130], [-112, 84, -98]], [2.8, [-150, 270, 130], [-112, 84, -98]], [3.8, [-90, 200, 270], [20, 55, -65]], [9, [-90, 190, 260], [10, 55, -65]], [12, [-70, 190, 150], [-40, 50, -68]], [14, [-80, 180, 140], [-45, 48, -68]]], A => {
    base(A, 4); A.add('tw', G(alongX(tube(16.1, 15.6, 5, 22, std(0xe0b45c, .7)))), [0, 0, 0], [0, 0, 0], 'T'); const T1 = G(acrylic(12.5, 10.5, 30)), band = G(alongX(tube(13, 12.4, 1, 10, white)), alongX(tube(13, 12.4, 20, 29, white))); T1.add(band); A.add('a', T1, [200, 40, 30], [0, 0, 0], 'T'); A.add('r', roll(16), [...W(205, 66, 6)], [0, 0, PI / 2]);
    A.R(-.6, -.1, 'a', [22, 0, 0], p(25, 1)).L(-.6, -.1, 'r', [0, 0, 0], p(33, 1)); A.fx((t, I) => { band.children[0].visible = t > 1.4; band.children[1].visible = t > 2.4; const q = Math.min(1, Math.max(0, (t - .8) / 2.2)); if (q < 1 && t > .8) { const a = q * 6 * PI; I.r.position.x += q > .5 ? -20 : 0; I.r.position.y += 34 * (Math.cos(a) - 1) * .5; I.r.position.z += 30 * Math.sin(a) * .5; } }); A.mv('r', 3, 3.6, [150, 40, 40]).show('r', 0, 3.6).L(3.2, 4, 'motor', [-22, 0, 0], p(43, 1)).turn(.9, 3, [-105, 112, -100], [1, 0, 0], .9);
    A.mv('a', 3.4, 4.2, [168, 0, 0]).mv('a', 4.2, 5.8, [18, 0, 0]); A.add('tee', tee(), [181, -31, -110], [0, 0, 0], 'T'); A.R(6, 6.6, 'tee', [84, 0, 0], p(31, 1)).mv('tee', 6.6, 7.2, [130, 0, 0]).mv('tee', 7.2, 8.6, [0, 0, 0]); A.add('o', acrylic(12.5, 10.5, 80), [96, -34, -130], [0, 0, 0], 'T'); A.R(8.8, 9.4, 'o', [50, 0, 0], p(25, 1)).mv('o', 9.4, 10, [165, 0, 0]).mv('o', 10, 11.4, [80, 0, 0]);
    A.R(12, 12.6, 'rot', [156, 0, 0], p(17), { f: [.3, -.4, .85] }).spin('rot', 12.7, 13.8, [1, 0, 0], -.6); A.S.hands.R.at(-1).tw = [12.7, 13.8, 1];
    A.arrow(4.2, 5.8, [-40, 100, -40], [1, 0, 0]).arrow(7.2, 8.6, [-50, 104, -40], [1, 0, 0]).arrow(10, 11.4, [-60, 100, -40], [1, 0, 0]); A.tag(4, 6, 'a', [15, 13, 0], '30 mm tube').tag(6.6, 9, 'tee', [90, 15, 0], 'Clear tee').tag(9.4, 11.8, 'o', [55, 13, 0], '80 mm outlet').tag(11.6, 14, 'rot', [158, 9, 0], 'Spring ends 2 to 3 mm inside');
  });

step('Add the jar and fill it', 15, 'PTFE tape, no glue', '40 mm neck, reducer, 98 mm jar, lid, silica bag', [[0, 'Push the 40 mm neck into the top of the tee.'], [2.8, 'Press the reducer onto the neck, wide side up.'], [5.4, 'Set the jar into the reducer.'], [8, 'Pour in dry spice. Wash and fully dry every part before the first fill.'], [11.6, 'Drop in a food-safe silica bag and put the lid on. One tube is ready.']],
  [[0, [-100, 240, 330], [20, 90, -65]], [5, [-120, 270, 420], [20, 130, -65]], [11, [-90, 330, 430], [25, 155, -65]], [15, [-130, 280, 470], [10, 130, -65]]], A => {
    base(A, 5); const cx = PX - 65, J = (n, o, x, y) => A.add(n, o, [x, y, 30]); J('neck', up(acrylic(12.5, 10.5, 40)), -96, 1); J('red', reducer(), -48, 0); J('jar', up(acrylic(25, 23, 98)), -215, 0); J('lid', lid(), 150, 0);
    A.L(0, .8, 'motor', [-22, 0, 0], p(43, 1)); const go = (n, a, gy, w, y) => A.R(a, a + .6, n, [0, gy, 0], p(w, 1)).mv(n, a + .6, a + 1.3, [cx, y + 60, PZ]).mv(n, a + 1.3, a + 2, [cx, y, PZ]).arrow(a + 1.2, a + 2, [cx - 50, y + 60, -40], [0, -1, 0], .8); go('neck', .1, 24, 25, AY + 14); go('red', 2.7, 48, 60, AY + 39); go('jar', 5.3, 62, 50, AY + 76);
    const m = spiceMat(2); A.add('pack', G(box(58, 84, 26, std(0xd9c7a0, .8), 0, 0, 0, 7), box(44, 34, 27, red, 0, -4, 0, 3), cylY(9, 42, 50, white)), [-150, 42, 40]); A.R(7.7, 8.4, 'pack', [0, -8, 0], p(32, 1)).mv('pack', 8.4, 9.2, [cx - 52, AY + 212, PZ], [0, 0, -1.95]).mv('pack', 10.7, 11.3, [-150, 42, 40], [0, 0, 0]);
    const fill = mesh(new THREE.CylinderGeometry(22.4, 22.4, 1, 36).translate(0, .5, 0), m, cx, AY + 74, PZ), cone = mesh(new THREE.CylinderGeometry(22.4, 10.2, 16, 36), m, cx, AY + 66, PZ), nk = cylY(10.2, AY, AY + 58, m, cx, PZ), bed = alongX(cylY(10.1, 34, 158, m)); bed.scale.x = .62; bed.position.set(96, -3.6, 0); A.add('sp', G(fill, cone, nk)); A.S.items.T.add(bed);
    const N = 90, fl = new THREE.InstancedMesh(new THREE.TetrahedronGeometry(1.5), std(0xa3240f, .9), N), o = new THREE.Object3D(); fl.frustumCulled = false; A.add('fl', fl); A.show('fl', 9.1, 10.9);
    A.fx(t => { const k = Math.min(1, Math.max(0, (t - 9.4) / 1.4)); fill.visible = k > .3; fill.scale.y = Math.max(.1, 78 * (k - .3) / .7); cone.visible = k > .16; nk.visible = k > .06; bed.visible = k > .06; for (let i = 0; i < N; i++) { const q = (t * 2.4 + i / N) % 1; o.position.set(cx - 6 + 5 * q + 5 * Math.sin(i * 9), AY + 196 - q * q * 95, PZ + 5 * Math.cos(i * 7)); o.rotation.set(i, q * 9, i); o.updateMatrix(); fl.setMatrixAt(i, o.matrix); } fl.instanceMatrix.needsUpdate = true; });
    A.add('bag', box(20, 5, 16, white, 0, 0, 0, 2), [90, 3, 40]); A.show('bag', 0, 13.6); A.R(11.3, 11.8, 'bag', [0, 0, 0], p(5)).mv('bag', 11.8, 12.4, [cx, AY + 190, PZ]).mv('bag', 12.4, 12.8, [cx, AY + 158, PZ]).L(11.4, 12.2, 'lid', [0, 9, 0], p(56, 1)).mv('lid', 12.3, 13, [cx, AY + 210, PZ]).mv('lid', 13, 13.8, [cx, AY + 160, PZ]).rest('R', 12.8, 13.8).rest('L', 14, 15);
    A.tag(.6, 2.6, 'neck', [0, 40, 0], '40 mm neck').tag(3, 5.2, 'red', [0, 59, 0], 'Reducer 50 to 25 mm').tag(5.8, 7.8, 'jar', [0, 98, 0], '98 mm jar').tag(12, 15, 'lid', [0, 18, 0], 'Lid');
  });

step('How every frame joint works', 13, '3 mm hex key', 'Corner bracket, 2 T-nuts, 2 M5 screws', [[0, 'A T-nut goes into the groove of the rail.'], [2.6, 'Put the corner bracket on top, with its hole over the T-nut.'], [5, 'Turn the screw. The T-nut twists, grips under the groove and pulls the bracket tight.'], [8.6, 'Do the same on the second rail. Every joint of the frame is made this way.']],
  [[0, [-60, 220, 260], [0, 50, -60]], [2, [-50, 170, 160], [0, 45, -60]], [13, [60, 180, 170], [0, 50, -60]]], A => {
    const r1 = rail(200), r2 = rail(120); r1.rotation.y = PI / 2; A.add('r1', r1, [10, 10, -70]); r2.rotation.x = PI / 2; A.add('r2', r2, [40, 80, -70]); A.add('tn', tnut(), [-60, 60, -20]); A.add('gu', gusset(26), [-20, 0, 20], [0, PI, 0]);
    A.L(0, .8, 'r2', [0, 30, 0], p(20, 1)); A.R(0, .7, 'tn', [0, 0, 0], p(6)).mv('tn', .8, 1.6, [16, 38, -70]).mv('tn', 1.6, 2.2, [16, 16, -70]).R(2.5, 3.1, 'gu', [12, 8, 0], p(17)).mv('gu', 3.2, 4, [30, 50, -70]).mv('gu', 4, 4.6, [30, 20, -70]);
    A.add('s', button(4.4, 8), [-67.7, 9, 20], [0, 0, PI / 2]); A.add('k', driver(red), [-70, 9, 20], [0, 0, PI / 2]); A.R(4.7, 5.2, 'k', [0, 100, 0], p(17), { tw: [6, 8] }); A.S.hands.R.at(-1).tw = [6, 8]; for (const [n, d] of [['s', 0], ['k', 2.3]]) A.mv(n, 5.2, 5.9, [16, 32 + d, -70], [0, 0, 0]).mv(n, 6, 8, [16, 22.6 + d, -70]).spin(n, 6, 8, [0, 1, 0], -3); A.spin('tn', 6, 6.8, [0, 1, 0], -.25);
    A.add('s2', button(4.4, 8), [-70, 37, -70], [0, 0, PI / 2]); A.show('s2', 8.6); A.mv('k', 8.2, 9, [-72, 37, -70], [0, 0, PI / 2]).mv('s2', 9, 9.8, [10, 37, -70]).mv('k', 9, 9.8, [7.7, 37, -70]).mv('s2', 10, 11.8, [27.4, 37, -70]).mv('k', 10, 11.8, [25.1, 37, -70]).spin('k', 10, 11.8, [0, 1, 0], -3); A.S.hands.R.at(-1).tw = [6, 11.8]; A.mv('k', 12, 12.8, [-70, 9, 20]);
    A.arrow(1.5, 2.3, [-20, 60, -40], [0, -1, 0], .7).turn(6, 8, [16, 80, -70], [0, -1, 0], .7); A.tag(.4, 2.4, 'tn', [0, 2, 0], 'T-nut').tag(2.8, 5, 'gu', [12, 14, 0], 'Corner bracket').tag(5, 8.4, 's', [0, 2, 0], 'M5 screw').tag(8.8, 13, 'r1', [-80, 10, 0], '2020 rail');
  });

// ---------------------------------------------------------------- the frame, in the machine's own coordinates (5 mm feet)
const F = 5, RX = [0, PI / 2, 0], gg = (A, list) => list.forEach(([t, x, y, z, ry, rz, rx = 0]) => { const n = 'g' + Object.keys(A.S.items).length; A.add(n, gusset(17), [x, y + F, z], [rx, ry, rz]); A.show(n, t); });
const r5 = () => rail(500), r3 = () => rail(300), r1 = () => rail(100);
function bottom(A) { A.add('b1', r5(), [0, 10 + F, -160], RX); A.add('b2', r5(), [0, 10 + F, 160], RX); A.add('b3', r3(), [0, 10 + F, 0]); A.add('b4', r3(), [-185, 10 + F, 0]); }
function upper(A) { for (const x of [-240, 240]) for (const z of [-160, 160]) A.add('l' + x + z, r1(), [x, 70 + F, z], [PI / 2, 0, 0]); A.add('u1', r5(), [0, 130 + F, -160], RX); A.add('u2', r5(), [0, 130 + F, 160], RX); [-195, -53, 53, 195].forEach((x, i) => A.add('c' + i, r3(), [x, 130 + F, 0])); }
const two = (A, n, a, b, ln, o) => A.R(a, b, n, ln < 0 ? [0, 0, ln] : [-ln, 0, 0], p(20, 1), o).L(a, b, n, ln < 0 ? [0, 0, -ln] : [ln, 0, 0], p(20, 1), o);

step('Build the bottom of the frame', 11, '3 mm hex key', 'Two 500 mm rails, two 300 mm rails, brackets', [[0, 'Lay one 500 mm rail at the back and one at the front.'], [4, 'Join them with a 300 mm rail exactly in the middle. It will carry the scale.'], [7, 'Put the second 300 mm rail on the side of the electronics box. Fix each end with brackets.']],
  [[0, [-120, 500, 760], [0, 60, -40]], [11, [-300, 480, 680], [-20, 20, -10]]], A => {
    A.add('b1', r5(), [0, 90, -120], RX); A.add('b2', r5(), [0, 60, 120], RX); A.show('b2', 1.9); A.add('b3', r3(), [140, 90, 20]); A.show('b3', 3.9); A.add('b4', r3(), [-230, 110, 0]); A.show('b4', 6.7);
    const hz = (n, a) => A.R(a, a + .5, n, [0, 0, -150], p(20, 1)).L(a, a + .5, n, [0, 0, 150], p(20, 1)); hz('b1', 0); A.mv('b1', .6, 1.6, [0, 15, -160]); hz('b2', 1.9); A.mv('b2', 2.5, 3.6, [0, 15, 160]);
    const al = { f: [0, -.5, .85] }; A.R(4, 4.5, 'b3', [0, 4, -90], p(20, 1), { f: [.6, -.5, .6] }).L(4, 4.5, 'b3', [0, 4, 30], p(20, 1), { f: [-.5, -.5, .7] }).mv('b3', 4.6, 5.8, [0, 15, 0]); A.R(6.8, 7.3, 'b4', [0, 4, 0], p(20, 1), { f: [.2, -.5, .8] }).rest('L', 6.6, 7.4).mv('b4', 7.4, 8.6, [-185, 15, 0]).rest('R', 9.4, 10.4);
    for (const [t, x] of [[6.2, 0], [9, -185]]) for (const s of [-1, 1]) gg(A, [[t, x + 10, 10, 150 * s, 0, s > 0 ? -PI / 2 : 0, PI / 2]]); A.tag(2, 6, 'b2', [0, 10, 120], '500 mm').tag(4.6, 11, 'b3', [0, 10, 60], '300 mm, exactly in the middle').tag(7.6, 11, 'b4', [0, 10, 40], '300 mm, under the box');
  });

step('Fit the scale', 17, '2.5 mm hex key, 3.2 mm drill bit, a few sheets of paper', 'Load cell, M3 screws, washers, 100 mm acrylic plate', [[0, 'The load cell is a small metal bar that bends a tiny bit under weight. The end with the cable is screwed to the middle rail.'], [3, 'Put 3 to 4 mm of washers under the cable end only. The other end must hang free, with its arrow pointing down.'], [7.6, 'Put a short M4 screw under the free end. Five sheets of paper give the right gap, about 0.5 mm. Pull the paper out afterwards.'], [11.6, 'Screw the plate on top of the free end, on spacer nuts. Drill its two holes first, 3.2 mm wide.'], [15, 'Only the load cell may touch the plate.']],
  [[0, [90, 260, 330], [0, 30, 0]], [3, [75, 150, 150], [0, 30, 0]], [7.2, [60, 140, 150], [0, 30, 0]], [8.6, [-95, 90, 125], [2, 30, 6]], [11.4, [-95, 90, 125], [2, 30, 6]], [12.8, [-130, 190, 200], [0, 35, 0]], [17, [-150, 130, 210], [0, 35, 0]]], A => {
    bottom(A); gg(A, [[0, 10, 10, -150, 0, 0, PI / 2], [0, 10, 10, 150, 0, -PI / 2, PI / 2]]); A.add('ws', box(12, 4, 11, M.bracket, 0, 0, 0), [60, 50, -30]); const c = mc.cell.children[0].clone(); c.position.set(0, 0, 0); A.add('ce', G(c, box(12.6, 7, 15, M.gum, 0, 3, 0, 1), box(1.2, 5, 3, red, 6.2, 3, 18)), [-50, 70, -40]);
    A.R(.1, .8, 'ws', [0, 0, 0], p(12)).mv('ws', .9, 1.8, [0, 27, -17.5]).R(2.2, 2.8, 'ce', [0, 3, -16], p(12.5), { f: [.6, -.35, .7] }).mv('ce', 2.9, 3.8, [0, 29, 0]);
    A.add('k', driver(yellow), [-28, 9, -60], [0, 0, PI / 2]); A.mv('k', 3.95, 4.15, null, [0, 0, 0]); [-14, -21].forEach((z, i) => { const a = 4.2 + i * 1.4, n = 'q' + i; A.add(n, button(2.7, 12), [0, 66, z]); A.show(n, a); A.mv(n, a, a + .5, [0, 42, z]).mv(n, a + .5, a + 1.2, [0, 35, z]).mv('k', a - .2, a, [0, 68.3, z]).mv('k', a, a + .5, [0, 44.3, z]).mv('k', a + .5, a + 1.2, [0, 37.3, z]).spin('k', a + .5, a + 1.2, [0, 1, 0], -3); }); A.R(3.7, 4, 'k', [0, 100, 0], p(17), { tw: [4.6, 7] }); A.mv('k', 7.1, 7.7, [-28, 9, -60], [0, 0, PI / 2]);
    A.add('stop', cylY(3, 0, 3.4, M.red, 0, 0, 3, 16), [0, 25, 17.5]); A.show('stop', 7.4); A.add('pp', G(...[0, 1, 2, 3, 4].map(i => box(30, .16, 26, white, i * .8, i * .2, 0))), [70, 28.5, 17.5]); A.show('pp', 7.8, 11.5); A.L(7.6, 8.2, 'pp', [13, .4, 0], p(2), { f: [-.8, -.2, .55] }).mv('pp', 8.3, 9, [5, 28.5, 17.5]).mv('pp', 10.4, 11.2, [90, 40, 10]).rest('R', 7.8, 8.6);
    A.add('sn', G(cylY(3, 0, 4, M.steel, 0, 14, 3, 6), cylY(3, 0, 4, M.steel, 0, 21, 3, 6)), [0, 35, 0]); A.show('sn', 11.6); A.add('pl', mc.plate.children[0].clone(), [0, 40, 0]); A.S.items.pl.children[0].position.set(0, 0, 0); A.show('pl', 11.6); A.S.items.pl.userData.p.set(0, 100, 10); A.L(11.5, 12, 'pl', [42, 0, -10], p(3), { f: [-.7, -.3, .6] }).mv('pl', 12.1, 12.9, [0, 40, 0]);
    [14, 21].forEach((z, i) => { const a = 13.2 + i * .9, n = 'e' + i; A.add(n, button(2.7, 9), [0, 62, z]); A.show(n, a); A.mv(n, a, a + .7, [0, 41, z]).mv('k', a - .2, a, [0, 64.3, z]).mv('k', a, a + .7, [0, 43.3, z]).spin('k', a, a + .7, [0, 1, 0], -2); }); A.R(12.2, 12.8, 'k', [0, 100, 0], p(17), { tw: [13.2, 15] }); A.mv('k', 12.85, 13, null, [0, 0, 0]).mv('k', 15.2, 15.9, [-28, 9, -60], [0, 0, PI / 2]).rest('L', 15.2, 16);
    A.arrow(9.4, 11.2, [60, 60, 40], [1, 0, 0], .7); A.tag(1, 3, 'ws', [0, 2, 0], 'Washers, 3 to 4 mm').tag(3.2, 7.4, 'ce', [6, 6, -20], 'Cable end: fixed').tag(3.2, 7.4, 'ce', [6, 6, 20], 'Other end: free').tag(7.8, 11.4, 'stop', [3, 1, 0], 'Stop screw').tag(12.4, 17, 'pl', [45, 1, 30], 'Acrylic plate');
  });

step('Add the legs and the top', 12, '3 mm hex key', 'Four 100 mm legs, two 500 mm rails, four 300 mm rails', [[0, 'Stand one 100 mm leg on each corner. Use two brackets where a leg meets a rail.'], [4.4, 'Put the other two 500 mm rails on top.'], [7.4, 'Lay four 300 mm rails across. The inner two are 53 mm from the middle, the outer two about 195 mm.']],
  [[0, [-260, 560, 800], [0, 80, -30]], [12, [260, 540, 740], [0, 80, -10]]], A => {
    bottom(A); for (const o of ['plate', 'cell', 'sc']) { const c = mc[o].clone(); A.add('z' + o, c, [0, F, 0]); if (o === 'cell') A.S.items.zcell.visible = false; } A.S.items.zcell.userData.win = [98, 99];
    const legs = [[-240, -160], [240, -160], [-240, 160], [240, 160]]; legs.forEach(([x, z], i) => { const n = 'l' + i, a = .1 + (i >> 1) * 2, s = i & 1 ? 'L' : 'R'; A.add(n, r1(), [x * .8, 130, z * .6 - 30], [PI / 2, 0, 0]); A.show(n, a); A.hand(s, a + .1, a + .6, n, [0, 0, -30], p(20, 1), { f: [s === 'R' ? -.1 : .1, -.4, .9] }).mv(n, a + .7, a + 1.7, [x, 75, z]); });
    const hz = (n, a) => A.R(a, a + .5, n, [0, 0, -150], p(20, 1)).L(a, a + .5, n, [0, 0, 150], p(20, 1)); A.add('u1', r5(), [0, 230, -130], RX); A.show('u1', 4.2); hz('u1', 4.2); A.mv('u1', 4.7, 5.5, [0, 135, -160]); A.add('u2', r5(), [0, 230, 90], RX); A.show('u2', 5.8); hz('u2', 5.8); A.mv('u2', 6.3, 7.1, [0, 135, 160]);
    [[-195, 'R'], [195, 'L'], [-53, 'R'], [53, 'L']].forEach(([x, s], i) => { const a = 7.5 + (i >> 1) * 1.7, n = 'c' + i; A.add(n, r3(), [x, 220, -20]); A.show(n, a); A.hand(s, a, a + .5, n, [0, 4, -40], p(20, 1), { f: [0, -.45, .9] }).mv(n, a + .6, a + 1.4, [x, 135, 0]); }); A.rest('R', 11, 12).rest('L', 11, 12);
    for (const z of [-160, 160]) gg(A, [[2 + (z > 0 ? 2 : 0), -230, 20, z, 0, 0], [2 + (z > 0 ? 2 : 0), 230, 20, z, PI, 0], [z > 0 ? 7.2 : 5.6, -230, 120, z, 0, -PI / 2], [z > 0 ? 7.2 : 5.6, 230, 120, z, PI, -PI / 2]]); for (const [x, t] of [[-195, 9], [195, 9], [-53, 10.7], [53, 10.7]]) for (const s of [-1, 1]) gg(A, [[t, x + 10, 130, 150 * s, 0, s > 0 ? -PI / 2 : 0, PI / 2]]);
    A.tag(.8, 4, 'l0', [0, 0, 0], '100 mm leg').tag(9, 12, 'c2', [0, 10, 60], '53 mm from the middle').tag(9, 12, 'c1', [0, 10, 60], '195 mm from the middle');
  });

const frameAll = A => { A.S.mc = true; };
const only = (...v) => { const s = new Set(v); return n => s.has(n); };
step('Fix the touch screen', 8, 'Strong tape, or two M4 screws', 'Touch screen', [[0, 'Set the touch screen on the front rail, leaning back a little so it is easy to read.'], [3.6, 'Tape or screw it on. Leave the space below it free: that is where the bowl slides in.']],
  [[0, [-160, 400, 720], [0, 110, 40]], [3, [-90, 270, 520], [0, 130, 140]], [8, [110, 250, 500], [0, 125, 140]]], A => {
    frameAll(A); const s = mc.scr.clone(); s.position.set(0, 0, 0); s.rotation.set(0, 0, 0); A.add('s', s, [0, 260, 60], [-.42, 0, 0]); const g = p(18, 1); A.R(0, .9, 's', [-54, 10, 0], g, { f: [.15, -.35, .9], n: [.2, -.9, -.3] }).L(0, .9, 's', [54, 10, 0], g, { f: [-.15, -.35, .9], n: [-.2, -.9, -.3] }).mv('s', 1, 2.2, [0, 210, 170]).mv('s', 2.2, 3.2, [0, 173, 184]).rest('R', 5, 6.2).rest('L', 5, 6.2); A.arrow(2, 3.2, [90, 220, 190], [0, -1, 0]); A.tag(3.6, 8, null, [0, 60, 170], 'The bowl goes in here').tag(1, 3.4, 's', [30, 40, 8], '4.3 inch touch screen'); A.S.see = t => only('fr', 'sc', 'pl'); A.S.noBowl = true;
  });

step('Prepare the control board', 16, 'Small screwdriver, multimeter', 'MKS TinyBee board, five TMC2209 drivers, heat sinks', [[0, 'Power is off and unplugged. Under each driver socket set the three small switches: 1 ON, 2 ON, 3 OFF.'], [4.6, 'Press in the five drivers. Match the pin names EN, DIR and GND. A driver put in backwards burns out.'], [10, 'Stick a heat sink on each one. Later, with power on and no motors plugged in, turn the tiny screw until the meter shows about 1.0 V.'], [13.2, 'Screw on the WiFi antenna, and leave the memory card slot empty.']],
  [[0, [-30, 190, 190], [0, 15, -65]], [1.6, [-25, 100, 70], [-15, 8, -78]], [4.6, [-25, 110, 80], [-10, 8, -76]], [7, [0, 170, 150], [0, 10, -68]], [16, [40, 160, 140], [0, 10, -68]]], A => {
    const b = board(); A.add('b', b, [0, 1, -70]); A.L(0, .8, 'b', [52, 1, 10], p(4), { f: [-.8, -.25, .5] }); A.add('k', driver(red, 70), [-78, 9, -20], [0, 0, PI / 2]); A.mv('k', .85, 1.35, null, [0, 0, 0]); A.R(.1, .8, 'k', [0, 108, 0], p(17)); [-38, -19, 0].forEach((x, i) => { const a = 1.4 + i * 1; A.mv('k', a - .5, a, [x - 3, 9, -80]).mv('k', a, a + .3, [x - 3, 7.4, -77]).mv('k', a + .3, a + .45, [x + .5, 9, -80]).mv('k', a + .45, a + .7, [x + .5, 7.4, -77]); }); A.mv('k', 4.1, 4.7, [-78, 9, -20], [0, 0, PI / 2]);
    A.fx(t => { for (const [s, k, i] of b.dips) { const a = 1.4 + Math.min(i, 2) * 1 + (i > 2 ? .4 : 0) + (k ? .6 : .2), q = k < 2 ? Math.min(1, Math.max(0, (t - a) / .12)) : 0; s.position.z = -10.4 + 0 + 2.6 * (1 - q); } });
    [-38, -19, 0, 19, 38].forEach((x, i) => { const a = 5 + i * 1, n = 'd' + i, d = drv(); d.sink.visible = true; A.add(n, d, [-95, 40, -30]); A.show(n, a - .1); A.R(a - .1, a + .15, n, [0, 1, 0], p(20, 0)).mv(n, a + .15, a + .5, [x, 36, -78]).mv(n, a + .5, a + .85, [x, 14.6, -78]); A.fx(t => { d.sink.position.y = t < 10.2 + i * .5 ? 60 : 4.4 + 34 * Math.max(0, 1 - (t - 10.2 - i * .5) / .45); d.sink.visible = t > 10.2 + i * .5; }); });
    [-38, -19, 0, 19, 38].forEach((x, i) => A.R(10 + i * .5, 10.2 + i * .5, 'd' + i, [0, 9 + 0, 0], p(9))); A.add('an', cylY(3.4, 0, 58, dark, 0, 0, 2.6), [-95, 20, -60]); A.show('an', 13.2); A.R(13.2, 13.7, 'an', [0, 34, 0], p(7), { tw: [14.5, 15.8] }).mv('an', 13.8, 14.5, [49, 3, -40]).spin('an', 14.5, 15.8, [0, 1, 0], 3); A.tag(1, 4.6, 'b', [-38, 7, -9], '1 ON, 2 ON, 3 OFF').tag(5, 9.8, 'd1', [0, 4, 0], 'Driver').tag(10.2, 13.2, 'd4', [0, 10, 0], 'Heat sink').tag(12.4, 14.4, 'd2', [5.4, 2, 7.2], 'Tiny screw: about 1.0 V');
  });

step('Put the five tubes on the frame', 17, '2, 2.5 and 3 mm hex keys', 'Five brackets, motors, tubes and pipe clips', [[0, 'Bolt all five empty brackets to the outer rails first: three on one side, two on the other. The outer pair of the three turns inward by 18 degrees.'], [4, 'Then build each tube on its own bracket, exactly as in steps 5 to 11: motor, cap, spring, clear tubes.'], [10.4, 'Hold each outlet with a pipe clip on the inner rail. Put washers under it until the tube is level or points slightly up.'], [13.4, 'Add the jars. All five outlets must hang over the bowl without touching each other.']],
  [[0, [-330, 480, 700], [-20, 130, 0]], [4, [-380, 420, 580], [-40, 150, 0]], [11, [320, 470, 600], [0, 150, 0]], [17, [-280, 520, 850], [0, 170, 0]]], A => {
    frameAll(A); A.S.see = () => only('fr', 'sc', 'pl', 'scr', 'tubes'); A.S.noBowl = true; const T = mc.tubes;
    const st = [[[5, 6], .2, .55, V(0, 50, 0)], [[0, 1, 2, 3, 4, 7, 8, 9, 10, 11], 4.2, .8, V(-110, 0, 0)]];
    A.S.tubeFx = t => { T.forEach((u, i) => { const g = u.g, c = g.children, mot = c[0], ease = k => { k = Math.min(1, Math.max(0, k)); return k * k * (3 - 2 * k); }; const set = (o, a, dx, dy) => { const k = ease((t - a) / .7); o.visible = t > a; return [dx * (1 - k), dy * (1 - k)]; }; const a0 = .5 + i * .6, a1 = 4.2 + i * .7;
        mot.children.forEach((m, k) => { m.userData.h ||= m.position.clone(); const br = k === 5 || k === 6, [dx, dy] = set(m, br ? a0 : k > 7 ? a1 + .5 : a1, br ? 0 : k > 7 ? 40 : -90, br ? 70 : 0); m.position.copy(m.userData.h).add(V(dx, dy, 0)); });
        const later = [[1, a1 + .7, 90, 0], [2, a1 + .5, 60, 0], [3, a1 + 1.1, 110, 0], [4, a1 + 1.5, 120, 0], [8, 10.4 + i * .4, 0, 60], [5, 13.2 + i * .35, 0, 90], [6, 13.4 + i * .35, 0, 110], [7, 13.7 + i * .35, 0, 130], [9, 14, 0, 0], [10, 14, 0, 0], [11, 14, 0, 0]]; for (const [k, a, dx, dy] of later) { const o = c[k]; o.userData.home ||= o.position.clone(); const [x, y] = set(o, a, dx, dy); o.position.copy(o.userData.home).add(V(x, y, 0)); if (k > 8) o.visible = t > 14.3 + i * .3; } u.rot.rotation.x = 0; u.bed.offset.set(0, 0); u.fill.scale.y = 80; u.heap.position.y = 154.7; }); };
    const Wp = (i, x, y, z = 0) => { const g = T[i].g; g.updateMatrixWorld(true); const v = V(x, y, z).applyMatrix4(g.matrix); return [v.x, v.y + F, v.z]; }, h = i => i > 2 ? 'L' : 'R', fo = i => ({ f: [i > 2 ? .25 : -.25, -.4, .9] });
    for (let i = 0; i < 5; i++) { const s = h(i), a0 = .5 + i * .6, a1 = 4.2 + i * .7; A.hand(s, a0 - .45, a0, null, Wp(i, 1, 70), p(50, 1), fo(i)).hand(s, a0, a0 + .65, null, Wp(i, 1, 14), p(50, 1), fo(i)); }
    for (let i = 0; i < 5; i++) { const s = h(i), a1 = 4.2 + i * .7; if (i === 3) A.rest('R', a1 + .4, a1 + 1.4); if (i > 0 && i < 5) A.hand(s, a1 - .3, a1, null, Wp(i, i > 2 ? -60 : -70, 0), p(43, 1), fo(i)).hand(s, a1, a1 + .4, null, Wp(i, -22, 0), p(43, 1), fo(i)); else A.hand(s, a1 - .3, a1, null, Wp(i, -70, 0), p(43, 1), fo(i)).hand(s, a1, a1 + .4, null, Wp(i, -22, 0), p(43, 1), fo(i)); }
    [0, 1, 2, 3, 4].forEach(i => { const s = h(i), b = 10.4 + i * .4; A.hand(s, b - .25, b + .3, null, Wp(i, 125, 14), p(28, 1), { f: [i > 2 ? -.3 : .3, -.5, .8] }); }); [0, 1, 2, 3, 4].forEach(i => { const s = h(i), b = 13.4 + i * .35; A.hand(s, b - .3, b + .3, null, Wp(i, 65, 170), p(50, 1), { f: [0, -.3, .95] }); }); A.rest('R', 14.9, 15.8).rest('L', 15.7, 16.5);
    A.tag(1, 4, null, Wp(2, 1, 25), 'Brackets first').tag(5.4, 9, null, Wp(2, -22, 22), 'Motor').tag(10.8, 13, null, Wp(2, 125, 14), 'Pipe clip').tag(14.6, 17, null, Wp(2, 65, 178), 'Jar');
  });

step('Connect the wires', 17, 'Small screwdriver, multimeter', 'Motor cables, 4 jumper wires, 2-wire cable, power brick', [[0, 'Nothing is plugged into the wall yet. Set the board in its box under the motors.'], [3, 'Push each motor cable into its own socket, in this order: X, Y, Z1, E0, E1.'], [8.6, 'Four thin wires join the scale chip to the EXP2 socket. With the motor plugs at the top: DT top left, SCK top right, GND bottom left, VCC bottom right.'], [12, 'Two wires carry 24 V to the screen. Check plus and minus with the multimeter first.'], [14.6, 'The power socket goes in last: plus to plus, minus to minus.']],
  [[0, [-520, 380, 560], [-150, 90, 0]], [3, [-540, 250, 330], [-190, 85, 0]], [8.4, [-520, 270, 330], [-170, 80, 0]], [10, [-260, 270, 400], [-90, 40, -30]], [12.4, [-330, 280, 470], [-100, 80, 60]], [17, [-560, 330, 480], [-210, 60, -20]]], A => {
    frameAll(A); A.S.see = () => only('fr', 'sc', 'pl', 'scr', 'tubes', 'eb', 'wires', 'brick'); A.S.noBowl = true; const w = [...mc.wires, mc.hw, mc.sw, mc.bw], T = [3.2, 4.2, 5.2, 6.2, 7.2, 9, 12.2, 14.8], len = [.9, .9, .9, .9, .9, 2.2, 1.8, 1.2]; A.S.grow = t => w.map((_, i) => Math.min(1, Math.max(0, (t - T[i]) / len[i])));
    A.S.ebY = t => 1 - Math.min(1, Math.max(0, (t - .8) / 1.4)); const E = { f: [.1, -.45, .88] };
    A.R(0, .8, null, [-245, 110, -30], p(43, 1), E).R(.8, 2.2, null, [-245, 62, -30], p(43, 1), E); w.forEach((m, i) => { const c = m.userData.curve, a = T[i], q = k => { const v = c.getPoint(k); return [v.x, v.y + F, v.z]; }; for (let s = 0; s <= 5; s++) A.R(a - .3 + s * len[i] / 5, a + .001 + s * len[i] / 5, null, q(s / 5), p(4), { f: [.25, -.5, .83] }); });
    A.rest('R', 16.1, 16.9); A.tag(3, 8.4, null, [-223, 48, 0], 'Motor sockets X, Y, Z1, E0, E1').tag(9, 12, null, [0, 34, -75], 'Scale chip HX711').tag(12, 14.4, null, [-20, 155, 178], 'Screen power, 24 V').tag(14.6, 17, null, [-330, 33, -150], '24 V power brick');
  });

step('Load the software and start', 13, 'Computer, USB-C cable, 50 g weight', 'Bowl, power brick', [[0, 'Plug in the power brick. Upload the two programs from your computer; the written guide shows each click.'], [4, 'On the screen, set the scale to zero, then teach it with the 50 g weight.'], [7.4, 'Slide the bowl in, tap a recipe and press START.'], [10.4, 'Start with one tube. When paprika and basil come out well, build the other four.']],
  [[0, [-460, 400, 700], [-60, 110, 0]], [4, [60, 300, 460], [0, 120, 120]], [7.6, [180, 270, 520], [0, 100, 120]], [13, [40, 440, 1120], [0, 250, -100]]], A => {
    frameAll(A); A.S.see = () => only('fr', 'sc', 'pl', 'scr', 'tubes', 'eb', 'wires', 'brick'); A.S.on = 1.6; const E = { f: [.1, -.5, .85] }; A.R(0, .8, null, [-300, 60, -120], p(20, 1), E).R(.9, 1.6, null, [-277, 20, -148], p(20, 1), E).rest('R', 2.4, 3.2);
    A.add('w', G(cylY(9, 0, 22, M.brass), cylY(4, 22, 25, M.brass), cylY(6, 25, 30, M.brass)), [120, 0, 215]); A.show('w', 3.4, 7.4); A.L(3.6, 4.4, 'w', [0, 27, 0], p(11), { f: [-.2, -.2, 1] }).mv('w', 4.5, 5.2, [20, 60, 175]).mv('w', 5.2, 5.8, [0, 41, 20]).mv('w', 6.6, 7.2, [120, 0, 215]);
    A.S.bowlZ = t => { const k = Math.min(1, Math.max(0, (t - 8) / 1.4)); return t < 7.3 ? null : (1 - k * k * (3 - 2 * k)) * 270; }; A.L(7.4, 8, null, [52, 92, 262], p(8, 1), { f: [-.1, -.3, .95] }).L(8, 9.4, null, [52, 92, 2], p(8, 1), { f: [-.1, -.3, .95] }).rest('L', 9.6, 10.4); A.R(9.2, 9.9, null, [-22, 178, 203], pose.point, { f: [.25, -.7, .66], n: [0, -.65, -.75] }).R(10.6, 11.6, null, [-190, 350, -170], pose.up, { f: [.25, .3, .9], n: [1, .1, -.2] }).L(10.8, 11.8, null, [190, 350, -170], pose.up, { f: [-.25, .3, .9], n: [-1, .1, -.2] });
    A.tag(4.4, 7, 'w', [0, 28, 0], '50 g weight').tag(1.6, 4, null, [-330, 33, -150], 'Plug in last');
  });
