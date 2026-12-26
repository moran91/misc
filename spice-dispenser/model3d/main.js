// main.js - scene, camera work, moving spice and controls
import * as THREE from './lib/three.module.min.js';
import { OrbitControls } from './lib/OrbitControls.js';
import { RoomEnvironment } from './lib/RoomEnvironment.js';
import { machine, SPICE, PLACE, AXIS, PITCH, L } from './machine.js';
import { build, at, caption, RECIPES, NAMES, PLUGS, spoon } from './timeline.js';
const $ = s => document.querySelector(s), V = (x, y, z) => new THREE.Vector3(x, y, z), cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), ease = k => { k = cl(k); return k * k * (3 - 2 * k); };
const film = new URLSearchParams(location.search).has('film'); if (film) document.body.classList.add('film');
const stage = $('#stage'), ren = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: film });
ren.setPixelRatio(film ? devicePixelRatio : Math.min(devicePixelRatio, innerWidth < 700 ? 1.75 : 2)); ren.shadowMap.enabled = true; ren.shadowMap.type = THREE.PCFSoftShadowMap; ren.toneMapping = THREE.ACESFilmicToneMapping; ren.toneMappingExposure = .98;
stage.prepend(ren.domElement); ren.domElement.tabIndex = 0; ren.domElement.setAttribute('aria-label', 'Drag to turn the machine, pinch or scroll to zoom');
const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(32, 1.6, 5, 6000);
const pm = new THREE.PMREMGenerator(ren); scene.environment = pm.fromScene(new RoomEnvironment(), .04).texture;

// ------------------------------------------------ kitchen: blurred room behind, wooden worktop below
{
  const k = document.createElement('canvas'); k.width = 1024; k.height = 512; const g = k.getContext('2d'), s = document.createElement('canvas'); s.width = 96; s.height = 48; const q = s.getContext('2d');
  const gr = q.createLinearGradient(0, 0, 0, 48); gr.addColorStop(0, '#f3e6cd'); gr.addColorStop(.5, '#dcc6a2'); gr.addColorStop(.62, '#8c6d4c'); gr.addColorStop(1, '#5a4430'); q.fillStyle = gr; q.fillRect(0, 0, 96, 48);
  for (const [x, w, c] of [[4, 11, '#fffaf0'], [19, 9, '#b99d78'], [31, 5, '#c98d4a'], [40, 13, '#fffdf6'], [57, 8, '#a98a66'], [68, 6, '#8fa06a'], [78, 12, '#fff6e2']]) { q.fillStyle = c; q.globalAlpha = .75; q.fillRect(x, 11, w, 13); }
  q.globalAlpha = .6; q.fillStyle = '#7c5c3e'; q.fillRect(0, 26, 96, 2);
  g.imageSmoothingQuality = 'high'; const s2 = document.createElement('canvas'); s2.width = 24; s2.height = 24; const q2 = s2.getContext('2d'); q2.imageSmoothingQuality = 'high'; q2.drawImage(s, 0, 0, 24, 24); g.drawImage(s2, 0, 0, 24, 24, -20, 0, 1064, 512); g.globalAlpha = .45; g.drawImage(s, 0, 0, 1024, 512);
  const t = new THREE.CanvasTexture(k); t.colorSpace = THREE.SRGBColorSpace; const dome = new THREE.Mesh(new THREE.SphereGeometry(3000, 40, 24), new THREE.MeshBasicMaterial({ map: t, side: THREE.BackSide, toneMapped: false })); dome.position.y = 200; scene.add(dome);
  const w = document.createElement('canvas'); w.width = w.height = 1024; const p = w.getContext('2d'); let sd = 3; const rn = () => (sd = (sd * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 8; i++) { const y = i * 128, h = 29 + rn() * 5, l = 48 + rn() * 9; p.fillStyle = `hsl(${h} 42% ${l}%)`; p.fillRect(0, y, 1024, 128); for (let j = 0; j < 70; j++) { p.strokeStyle = `hsla(${h - 4} 45% ${l - 8 - rn() * 14}% / ${.08 + rn() * .2})`; p.lineWidth = .6 + rn() * 2.4; const a = y + rn() * 128; p.beginPath(); p.moveTo(0, a); p.bezierCurveTo(300, a + rn() * 18 - 9, 700, a + rn() * 18 - 9, 1024, a); p.stroke(); } p.fillStyle = 'rgba(50,28,12,.5)'; p.fillRect(0, y, 1024, 2); }
  const wt = new THREE.CanvasTexture(w); wt.colorSpace = THREE.SRGBColorSpace; wt.wrapS = wt.wrapT = THREE.RepeatWrapping; wt.repeat.set(3.4, 2.2); wt.anisotropy = 8;
  const top = new THREE.Mesh(new THREE.BoxGeometry(2400, 40, 1500), new THREE.MeshStandardMaterial({ map: wt, roughness: .52 })); top.position.y = -25.2; top.receiveShadow = true; scene.add(top);
}
const sun = new THREE.DirectionalLight(0xfff0d8, 2.7); sun.position.set(-330, 720, 480); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, { left: -480, right: 480, top: 420, bottom: -420, near: 100, far: 1700 }); sun.shadow.bias = -.0006; sun.shadow.normalBias = 1.2; sun.shadow.radius = 5; const fill = new THREE.DirectionalLight(0xfff4e4, 1.25); fill.position.set(260, 380, -620); scene.add(sun, fill, new THREE.HemisphereLight(0xfff6e6, 0x9a7a58, .8));
const m = machine(); scene.add(m.root);

// ------------------------------------------------ grains
const O = new THREE.Object3D(), geoFor = i => i < 2 ? new THREE.BoxGeometry(1, 1, 1) : i === 2 ? new THREE.TetrahedronGeometry(.8) : new THREE.BoxGeometry(2.6, .35, 1.5);
const size = [1.15, 1.35, 1, 1, 1.25]; let sr = 11; const R = () => (sr = (sr * 48271) % 2147483647) / 2147483647;
const NT = 260, MAXN = 900;
const riding = [], falling = [], mounds = [];
SPICE.forEach((c, i) => {
  const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: .85 }), cs = c.map(x => new THREE.Color(x));
  const a = new THREE.InstancedMesh(geoFor(i), mat, NT), b = new THREE.InstancedMesh(geoFor(i), mat, MAXN); a.frustumCulled = b.frustumCulled = false; b.castShadow = true;
  a.seed = Array.from({ length: NT }, () => [R() * (L - 36), R() * 2 - 1, R(), R() * 6.3, R() * 6.3]); b.seed = Array.from({ length: MAXN }, () => [R(), R() * 6.2832, R() * 6.3, R() * 6.3, R() * 2 - 1, R()]);
  for (let k = 0; k < NT; k++) a.setColorAt(k, cs[k % 3]); for (let k = 0; k < MAXN; k++) b.setColorAt(k, cs[k % 3]);
  m.tubes[i].inTube.add(a); m.bowl.add(b); riding.push(a); falling.push(b);
  const pts = []; for (let k = 0; k <= 12; k++) { const r = 1.12 * k / 12; pts.push(new THREE.Vector2(r, .5 * Math.max(0, (1 - r) + .05 * Math.cos(r * 3)) - (k === 12 ? .1 : 0))); }
  const mm = new THREE.MeshStandardMaterial({ map: m.tubes[i].tex.clone(), roughness: .95, side: THREE.DoubleSide }); mm.map.repeat.set(4, 1); const d = new THREE.Mesh(new THREE.LatheGeometry(pts, 40), mm); d.receiveShadow = d.castShadow = true; d.visible = false; d.unit = d.geometry.attributes.position.array.slice(); d.frustumCulled = false; m.bowl.add(d); mounds.push(d);
});
const FLOOR = 38.8, floorAt = r => FLOOR + (r > 36 ? (r - 36) ** 2 * .07 : 0), dens = [1.22, .85, .47, .2, .14];               // grams per millilitre, from grams per teaspoon
let T, dose = [];
function setRecipe(r) {
  T = build(r); 
  dose = T.target.map((g, i) => {
    if (!g) return null; const vol = g / dens[i] * 1000, Rm = Math.cbrt(6 * vol / Math.PI), n = Math.round(cl(vol / 6, 70, MAXN)); let segs = T.segs.filter(s => s.c === i && s.kind === 'turn');
    const te = Array.from({ length: n }, (_, k) => { const gg = (k + .5) / n * .985 * g, s = segs.find(s => gg <= s.g1) || segs[segs.length - 1]; return s.t0 + (gg - s.g0) / (s.g1 - s.g0) * (s.t1 - s.t0) + .12; });
    const [, , ox, oz] = PLACE[i]; return { n, te, Rm, cx: ox * .62, cz: oz * .5, ox, oz };
  });
  $('#chaps').innerHTML = T.chapters.map((c, i) => `<button type="button" data-t="${c.t}">${c.title}</button>`).join('');
}
function grains(t, s) {
  for (let i = 0; i < 5; i++) {
    const u = m.tubes[i], tr = s.turns[i], a = riding[i], tw = tr * PITCH;
    u.rot.rotation.x = -tr * 2 * Math.PI; u.bed.offset.set(0, 0); u.bed.offset.y = -tw / 30; const lvl = 80 - (T.target[i] ? s.got[i] / dens[i] * 1000 / 1605 : 0); u.fill.scale.y = lvl; u.heap.position.y = 75 + lvl - .3;
    if (a.tw !== tw) { a.tw = tw; for (let k = 0; k < NT; k++) { const d = a.seed[k], len = L - 38, x = ((d[0] + tw) % len + len) % len, ph = ((x - tw) % PITCH + PITCH) % PITCH / PITCH, h = -.2 + 2.6 * (1 - ph) * (1 - d[1] * d[1] * .5) * d[2]; const drop = x > len - 6 ? (x - len + 6) * .9 : 0; O.position.set(34 + x, h - drop, d[1] * Math.sqrt(Math.max(4, 100 - h * h)) * .93); O.rotation.set(d[3], d[4], 0); O.scale.setScalar(size[i]); O.updateMatrix(); a.setMatrixAt(k, O.matrix); } a.instanceMatrix.needsUpdate = true; }
    const b = falling[i], D = dose[i], md = mounds[i]; if (!D) { b.count = 0; md.visible = false; continue; }
    let landed = 0, c = 0; const H = .3, y0 = AXIS - 11;
    for (let k = 0; k < D.n; k++) {
      const age = t - D.te[k]; if (age < 0) break; const d = b.seed[k], f = Math.cbrt((k + 1) / D.n), Rf = Math.max(4, D.Rm * f), r = Rf * Math.sqrt(d[0]) * 1.06, gx = D.cx + r * Math.cos(d[1]), gz = D.cz + r * Math.sin(d[1]), q0 = Math.min(1, 46 / Math.hypot(gx, gz)), rx = gx * q0, rz = gz * q0, base = floorAt(Math.hypot(rx, rz)), ry = base + Math.max(.4, .5 * Rf * (1 - r / Rf)) + .4, fall = age / H;
      if (fall >= 1) { landed++; O.position.set(rx, ry, rz); } else { const q = fall * fall; O.position.set(D.ox + (rx - D.ox) * q * .75 - Math.sign(D.ox) * fall * 5 + d[4] * 2.6, y0 + (ry - y0) * q, D.oz + (rz - D.oz) * q * .75 + d[4] * 5 * (.5 + d[5] * .5)); }
      O.rotation.set(d[2] + (fall < 1 ? fall * 9 : 0), d[3], fall < 1 ? fall * 6 : d[2] * .1); O.scale.setScalar(size[i]); O.updateMatrix(); b.setMatrixAt(c++, O.matrix);
    }
    b.count = c; b.instanceMatrix.needsUpdate = true; const f = Math.cbrt(landed / D.n) * D.Rm; md.visible = landed > 3; if (md.visible && md.f !== f + i * 1e3 + D.n) { md.f = f + i * 1e3 + D.n; const p = md.geometry.attributes.position, u0 = md.unit; for (let k = 0; k < p.count; k++) { const x = D.cx + u0[k * 3] * f, z = D.cz + u0[k * 3 + 2] * f, q = Math.min(1, 46 / Math.max(1, Math.hypot(x, z))), base = floorAt(Math.hypot(x, z) * q); p.setXYZ(k, x * q, base + Math.max(.05, u0[k * 3 + 1] * f), z * q); } p.needsUpdate = true; md.geometry.computeVertexNormals(); }
  }
}

// ------------------------------------------------ the touch screen picture (same design as firmware/screen/ui.cpp)
let drawn = '';
function screenFace(t, s) {
  const id = s.chapter.id, pg = t < T.tap1 + .5 ? 'home' : t < T.tap2 + .45 ? 'recipe' : t < T.done + .3 ? 'run' : 'done', key = pg + T.r + (pg === 'run' ? s.got.map(g => g.toFixed(2)) : '') + (id === 'tap' ? Math.round(t * 20) : ''); if (key === drawn) return; drawn = key;
  const g = m.can.getContext('2d'), tx = (x, y, str, sz, col = '#2a211c', al = 'left') => { g.font = `500 ${sz}px Montserrat,Arial`; g.fillStyle = col; g.textAlign = al; g.textBaseline = 'middle'; g.fillText(str, x, y); }, bx = (x, y, w, h, f, st) => { g.beginPath(); g.roundRect(x, y, w, h, 10); g.fillStyle = f; g.fill(); if (st) { g.lineWidth = 2; g.strokeStyle = '#ddd2c2'; g.stroke(); } };
  g.fillStyle = '#f6f1e7'; g.fillRect(0, 0, 800, 480); const name = RECIPES[T.r][0]; let tap = null;
  if (pg === 'home') { tx(24, 38, 'What are you cooking?', 28); [...RECIPES.map(r => r[0]), 'Custom mix'].forEach((n, i) => { const x = 24 + i % 4 * 190, y = 84 + (i >> 2) * 156; bx(x, y, 180, 144, i === 7 ? '#fff' : i === T.r && t > T.tap1 ? '#6f1d10' : '#a93420', i === 7); const w = n.split(' '); const c = i === 7 ? '#2a211c' : '#fff'; if (n.length > 11) { tx(x + 90, y + 58, w[0], 24, c, 'center'); tx(x + 90, y + 88, w.slice(1).join(' '), 24, c, 'center'); } else tx(x + 90, y + 72, n, 24, c, 'center'); }); bx(24, 410, 150, 54, '#fff', 1); tx(99, 437, 'Setup', 20, '#2a211c', 'center'); tap = [24 + T.r % 4 * 190 + 90, 84 + (T.r >> 2) * 156 + 72, T.tap1]; }
  if (pg === 'recipe') { tx(94, 38, name, 28); bx(16, 12, 60, 52, '#fff', 1); tx(46, 38, '‹', 34, '#2a211c', 'center'); bx(24, 82, 500, 380, '#fff', 1); NAMES.forEach((n, i) => { const y = 92 + i * 73; tx(44, y + 32, n, 24); for (const [x, c] of [[204, '−'], [440, '+']]) { bx(x, y + 2, 64, 60, '#fff', 1); tx(x + 32, y + 32, c, 30, '#2a211c', 'center'); } tx(354, y + 32, spoon(T.eighths[i]), 24, T.eighths[i] ? '#2a211c' : '#6b5f56', 'center'); }); ['x 1/2', 'x 1', 'x 2', 'x 3'].forEach((n, i) => { const x = 548 + i % 2 * 118, y = 82 + (i >> 1) * 70; bx(x, y, 110, 60, i === 1 ? '#2a211c' : '#fff', 1); tx(x + 55, y + 30, n, 20, i === 1 ? '#fff' : '#2a211c', 'center'); }); ['Put the empty cup on', 'the platform, then', 'press START.'].forEach((n, i) => tx(548, 246 + i * 24, n, 20, '#6b5f56')); bx(548, 352, 228, 110, t > T.tap2 ? '#24400a' : '#3f6212'); tx(662, 407, 'START', 36, '#fff', 'center'); tap = [662, 407, T.tap2]; }
  if (pg === 'run' || pg === 'done') { tx(24, 38, pg === 'run' ? name : 'Done. Take the cup.', 28); bx(24, 82, 752, 262, '#fff', 1); T.used.forEach((c, k) => { const y = 114 + k * 50, f = cl(s.got[c] / T.target[c]); tx(44, y, NAMES[c], 20); bx(164, y - 11, 380, 22, '#ddd2c2'); if (f > .03) bx(164, y - 11, 380 * f, 22, '#3f6212'); tx(564, y, pg === 'run' ? spoon(T.eighths[c]) : `${s.got[c].toFixed(2)} of ${T.target[c].toFixed(2)} g`, 20); }); const run = pg === 'run'; if (run) tx(24, 406, 'Do not touch the cup.', 20, '#6b5f56'); bx(526, 362, 250, 100, run ? '#a93420' : '#2a211c'); tx(651, 412, run ? 'STOP' : 'OK', 36, '#fff', 'center'); }
  if (tap) { const k = (t - tap[2] + .9) / 1.35; if (k > 0 && k < 1) { const pr = cl((t - tap[2] + .1) / .5); g.beginPath(); g.arc(tap[0], tap[1] + (1 - cl(k / .5)) * 60, 30, 0, 7); g.fillStyle = 'rgba(244,180,31,.75)'; g.fill(); g.lineWidth = 5; g.strokeStyle = '#231815'; g.stroke(); if (pr > 0) { g.beginPath(); g.arc(tap[0], tap[1], 30 + pr * 60, 0, 7); g.globalAlpha = 1 - pr; g.lineWidth = 10; g.stroke(); g.globalAlpha = 1; } } }
  m.ct.needsUpdate = true;
}

// ------------------------------------------------ signals: radio rings and pulses in the wires
const glow = c => new THREE.MeshBasicMaterial({ color: c, toneMapped: false, transparent: true, depthTest: false, depthWrite: false }), rings = [0, 1, 2, 3].map(() => { const r = new THREE.Mesh(new THREE.TorusGeometry(1, .09, 8, 60), glow(0x0a5cff)); r.renderOrder = 9; scene.add(r); return r; });
const dots = Array.from({ length: 14 }, () => { const d = new THREE.Mesh(new THREE.SphereGeometry(3, 14, 10), glow(0xffd23a)); d.renderOrder = 9; scene.add(d); return d; });
const FROM = V(0, 214, 176), TO = V(-133, 150, 82), radio = new THREE.QuadraticBezierCurve3(FROM, V(-60, 290, 170), TO);
function signals(t, s) {
  const on = t > T.sig[0] && t < T.sig[1], k = t - T.sig[0];
  rings.forEach((r, i) => { const p = (k * .62 - i * .2); r.visible = on && p > 0 && p < 1; if (r.visible) { radio.getPoint(p, r.position); r.scale.setScalar(12 + 30 * p); r.lookAt(radio.getPoint(Math.min(1, p + .05)).addScalar(.001)); r.material.opacity = Math.sin(p * Math.PI) * .95; } });
  m.esp.emissiveIntensity = on ? cl(k - 1.4) * (1.1 + .5 * Math.sin(t * 14)) : 0;
  let c = -1; if (on && k > 2) c = T.used[0]; else if (s.kind === 'turn' || s.kind === 'back') c = s.c;
  m.leds.forEach((l, i) => l.emissiveIntensity = i === c ? 2.6 : 0);
  const n = 8; dots.forEach((d, j) => { let cv = null, p = 0; if (j < n) { if (c >= 0) { cv = m.wires[c].userData.curve; p = 1 - ((t * (c > 2 ? .35 : .8) + j / n) % 1); if (on) { p = 1 - ((k - 2) * .7 - j * .06); if (p > 1 || p < 0) cv = null; } } } else if (s.kind === 'weigh') { cv = m.hw.userData.curve; p = (t * .7 + j / 6) % 1; } d.visible = !!cv && apartK < .02; if (cv) cv.getPoint(cl(p), d.position); d.material.color.set(j < n ? 0xffc21a : 0x37d0ff); });
}

// ------------------------------------------------ camera shots: [time, position, look-at]
let shots = [];
const world = (i, x, y, z) => V(x, y, z).applyMatrix4(m.tubes[i].g.matrixWorld);
function plan() {
  m.root.updateMatrixWorld(true); const C = id => T.chapters.find(c => c.id === id)?.t, a = T.used[0], sd = [-1, 1, 1, -1, 1][a];
  const near = (i, x, y, z, lx = 105, ly = -4) => { const q = V(x, y, 0).applyMatrix4(m.tubes[i].g.matrixWorld), k = V(lx, ly, 0).applyMatrix4(m.tubes[i].g.matrixWorld); const side = [-1, 1, 1, -1, 1][i]; q.z += side * z; return [q, k]; };
  const S = []; const add = (t, p, l) => S.push([t, p, l]);
  add(0, V(-420, 470, 860), V(-10, 105, 0)); add(C('apart') - .3, V(500, 390, 850), V(0, 110, 0));
  add(C('apart') + 2.4, V(360, 560, 1230), V(-40, 205, 60)); add(C('apart') + 7.6, V(-450, 520, 1210), V(-50, 200, 60));
  add(C('tap') + .5, V(0, 262, 372), V(0, 168, 182)); add(C('signal') - .1, V(0, 256, 356), V(0, 168, 182));
  add(C('signal') + 1.2, V(-310, 400, 560), V(-90, 125, 50)); add(C('signal') + 3, V(-470, 330, 330), V(-160, 95, 0)); add(C('push') - .5, V(-470, 330, sd * 350), V(-160, 110, sd * 20));
  const p = C('push'), w = C('weigh'), tp = C('top');
  let [q, k] = near(a, 50, 70, 215, 78, 14); add(p + 1.6, q, k);[q, k] = near(a, 120, 52, 205, 118, -12); add(p + 4, q, k);[q, k] = near(a, 175, 78, 235, 135, -44); add(w - .2, q, k);
  add(w + 1.4, V(150, 74, 205), V(0, 44, 0)); add(tp - .2, V(118, 66, 214), V(0, 46, 0));
  [q, k] = near(a, 190, 70, 225, 132, -34); add(tp + .9, q, k);[q, k] = near(a, 175, 58, 215, 128, -22); add(T.back + 1.6, q, k);
  T.used.slice(1).forEach(i => { const { t0, t1 } = T.ch[i]; if (i === 1) { add(t0 + .75, V(35, 395, 95), V(-48, 120, 0)); add(t1 - .1, V(20, 375, 85), V(-42, 115, 0)); return; } if (i === 2) { add(t0 + .75, V(62, 400, 200), V(-55, 120, 34)); add(t1 - .1, V(45, 380, 185), V(-42, 110, 32)); return; } const [a1, b1] = near(i, 150, i === 1 ? 175 : 100, i === 1 ? 240 : 285, 118, -26); add(t0 + .75, a1, b1); const [a2, b2] = near(i, 185, i === 1 ? 160 : 90, i === 1 ? 225 : 265, 126, -36); add(t1 - .1, a2, b2); });
  add(T.done + 1.1, V(60, 262, 430), V(0, 150, 150)); add(T.out[0], V(50, 268, 440), V(0, 140, 150)); add(T.out[1] + .3, V(150, 265, 640), V(0, 45, 190)); add(T.end, V(210, 300, 700), V(0, 60, 150)); shots = S;
}
const P = V(0, 0, 0), Q = V(0, 0, 0);
function camera(t) { let i = 0; while (i < shots.length - 2 && shots[i + 1][0] <= t) i++; const [a, p, l] = shots[i], [b, p2, l2] = shots[i + 1], k = ease((t - a) / (b - a)); P.lerpVectors(p, p2, k); Q.lerpVectors(l, l2, k); }

// ------------------------------------------------ put everything in place for time t
let apartK = 0, wantApart = false, handK = 0, wantNames = false;
const tagV = V(0, 0, 0), names = Object.entries(m.anchors).map(([n, [o, v]]) => { const e = document.createElement('span'); e.textContent = n; $('#labels').append(e); return { e, o, v }; });
function pose(t) {
  const s = at(T, t), A = T.apart, filmK = ease((t - A[0]) / (A[1] - A[0])) * (1 - ease((t - A[2]) / (A[3] - A[2]))); apartK = Math.max(filmK, ease(handK));
  for (const o of m.parts) o.position.copy(o.userData.home).addScaledVector(o.userData.ex, apartK);
  for (const u of m.tubes) u.inTube.visible = apartK < .03; const lk = apartK < .015; for (const w of m.looms) w.visible = lk;
  const o = ease((t - T.out[0]) / (T.out[1] - T.out[0])), bend = (Math.min(1, s.total / 14) * 2.6 + (s.total > 0 ? .5 : 0)) * (1 - cl(o * 12)); m.pl.rotation.x = bend * .012; m.pl.position.y = -bend * .55; m.cell.rotation.x = bend * .008; m.cell.position.y = -bend * .1;
  if (o > 0) { m.bowl.position.z += 268 * o; m.bowl.position.y += Math.sin(Math.min(1, o * 1.1) * Math.PI) * 9 - 41.3 * ease((o - .72) / .28); }
  m.tubes.forEach((u, i) => { u.cap.opacity = s.c === i ? .3 : 1; u.cap.depthWrite = s.c !== i; });
  grains(t, s); screenFace(t, s); signals(t, s);
  return s;
}
function tags() {
  const c = cam.position; for (const [tg, g] of m.tags) { tagV.setFromMatrixPosition(g.matrixWorld); const off = tg.parent; const w = V(65, 0, 0).applyMatrix4(g.matrixWorld), a = Math.atan2(c.x - w.x, c.z - w.z) - g.rotation.y; tg.position.set(65 + 30.6 * Math.sin(a), 86, 30.6 * Math.cos(a)); tg.rotation.y = a; }
}
function labels() {
  const show = apartK > .6 || wantNames, w = stage.clientWidth, h = stage.clientHeight, used = [];
  for (const { e, o, v } of names) { const p = v.clone().applyMatrix4(o.matrixWorld).project(cam), x = (p.x + 1) / 2 * w, y = (1 - p.y) / 2 * h, vis = show && p.z < 1 && x > 4 && x < w - 40 && y > 44 && y < h - 6; e.style.visibility = vis ? 'visible' : 'hidden'; if (!vis) continue; const bw = e.offsetWidth; let X = Math.min(w - bw - 6, Math.max(4, x - 13)), Y = y - 44; const hit = () => used.some(u => X < u[0] + u[2] + 4 && X + bw + 4 > u[0] && Math.abs(Y - u[1]) < 29); for (let n = 0; n < 2 && hit(); n++) Y -= 29; if (Y < 2 || hit()) { e.style.visibility = 'hidden'; continue; } used.push([X, Y, bw]); e.style.transform = `translate(${X.toFixed(1)}px,${Y.toFixed(1)}px)`; }
}

// ------------------------------------------------ playing and controls
const ctl = new OrbitControls(cam, ren.domElement); ctl.enableDamping = !film; ctl.minDistance = 90; ctl.maxDistance = 1900; ctl.maxPolarAngle = 1.56; ctl.enablePan = true;
let t = 0, playing = !film && !matchMedia('(prefers-reduced-motion:reduce)').matches, follow = true, last = 0, lastCap = '', pull = 1, touched = false;
function size2() { const w = stage.clientWidth, h = stage.clientHeight; if (!w || !h) return; ren.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); pull = Math.max(1, 1.62 / cam.aspect); }
const ro = new ResizeObserver(() => { size2(); if (film && T) draw(); }); ro.observe(stage);
ctl.addEventListener('start', () => { follow = false; $('#cam').hidden = false; });
function draw() {
  const s = pose(t); if (follow) { camera(t); cam.position.copy(Q).add(P.clone().sub(Q).multiplyScalar(1 + (pull - 1) * .85)); cam.lookAt(Q); ctl.target.copy(Q); } else ctl.update();
  cam.updateMatrixWorld(); scene.updateMatrixWorld(); tags(); ren.render(scene, cam); labels();
  const c = caption(T, t, s); if (c !== lastCap) { lastCap = c; $('#cap').textContent = c; } if ($('#title').textContent !== s.chapter.title) $('#title').textContent = s.chapter.title;
  const k = t / T.end; $('#seek').value = Math.round(k * 1000); $('#seek').style.setProperty('--p', (k * 100).toFixed(2) + '%');
  const i = T.chapters.indexOf(s.chapter), bs = $('#chaps').children; if (bs[i] && bs[i].getAttribute('aria-current') !== 'true') { for (const b of bs) b.removeAttribute('aria-current'); bs[i].setAttribute('aria-current', 'true'); const p = $('#chaps'); p.scrollTo({ left: bs[i].offsetLeft - p.offsetLeft - 60, behavior: 'smooth' }); }
}
const btn = () => $('#play').textContent = playing ? 'Pause' : t >= T.end ? 'Again' : 'Play';
function loop(now) { const dt = Math.min(.1, (now - last) / 1000 || 0); last = now; if (playing) { t += dt; if (t >= T.end) { t = T.end; playing = false; btn(); } } handK = cl(handK + (wantApart ? dt : -dt) * .8); draw(); requestAnimationFrame(loop); }
const go = x => { t = cl(x, 0, T.end); follow = true; $('#cam').hidden = true; };
$('#recipe').innerHTML = RECIPES.map((r, i) => `<option value="${i}"${i === 1 ? ' selected' : ''}>${r[0]}</option>`).join('');
$('#play').onclick = () => { if (t >= T.end) go(0); playing = !playing; btn(); };
$('#seek').oninput = e => { go(e.target.value / 1000 * T.end); btn(); };
$('#chaps').onclick = e => { const b = e.target.closest('button'); if (b) { go(+b.dataset.t + .01); playing = true; btn(); } };
$('#recipe').onchange = e => { setRecipe(+e.target.value); plan(); drawn = ''; for (const a of riding) a.tw = null; go(T.chapters.find(c => c.id === 'tap').t); playing = true; btn(); };
$('#cam').onclick = () => { follow = true; $('#cam').hidden = true; };
$('#apart').onclick = e => { wantApart = !wantApart; e.target.setAttribute('aria-pressed', wantApart); e.target.textContent = wantApart ? 'Put together' : 'Take apart'; if (wantApart) { playing = false; btn(); follow = false; $('#cam').hidden = false; cam.position.set(360, 560, 1230).multiplyScalar(1 + (pull - 1) * .85); ctl.target.set(-40, 205, 60); } };
$('#names').onclick = e => { wantNames = !wantNames; e.target.setAttribute('aria-pressed', wantNames); };
addEventListener('keydown', e => { if (e.target.closest('button,select,input')) return; if (e.key === ' ') { e.preventDefault(); $('#play').click(); } });
(async () => { try { await Promise.race([Promise.all([document.fonts.load('500 24px Montserrat'), document.fonts.load('600 40px Barlow')]), new Promise(r => setTimeout(r, 2500))]); } catch { } size2(); setRecipe(1); plan(); m.tags.forEach(([x]) => x.material.map.needsUpdate = true); $('#wait').remove(); btn(); window.film = { seek(x) { t = x; draw(); }, get end() { return T.end; }, T: () => T, state: () => at(T, t) }; if (film) draw(); else requestAnimationFrame(loop); })();
