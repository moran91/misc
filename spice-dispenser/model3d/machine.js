// machine.js - the machine in real millimetres. x = left/right, y = up, z = towards you.
import * as THREE from './lib/three.module.min.js';
import { RoundedBoxGeometry } from './lib/RoundedBoxGeometry.js';
export const AXIS = 168, PITCH = 6, L = 160;
const V = (x, y, z) => new THREE.Vector3(x, y, z);
// [motor x, motor z, outlet x, outlet z] from the collision-checked layout: salt, sugar, paprika, oregano, basil
const dx = Math.sqrt(L * L - 50 * 50);
export const PLACE = [[-20 - dx, -88, -20, -38], [-180, 0, -20, 0], [-20 - dx, 88, -20, 38], [180, -34, 20, -34], [180, 34, 20, 34]];

// ---------------------------------------------------------------- materials
const std = (color, rough = .5, metal = 0, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal, ...o });
const glass = (color, opacity) => new THREE.MeshPhysicalMaterial({ color, roughness: .06, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false, envMapIntensity: 1.5, clearcoat: 1 });
export const M = {
  alu: std(0xc3c8cb, .36, .85), bracket: std(0xaeb4b8, .4, .85), black: std(0x2a2d30, .55, .05), motor: std(0x34383c, .45, .3), steel: std(0xe3e6e8, .2, 1), cap: std(0xdfe3e2, .45), coup: std(0xb9402c, .3, .75),
  pvc: std(0xe9ebea, .38), acr: glass(0xe4f3f6, .1), tee: glass(0xd6ecf1, .13), plate: glass(0xd6eef2, .4), cell: std(0xd4d8da, .3, .9), gum: std(0xf2efe6, .7), brass: std(0xc99b3f, .3, .9),
  pcb: std(0x14181b, .55, .1), red: std(0xb3261a, .5), white: std(0xf2f0ea, .5), bowl: new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: .16, transparent: true, opacity: .2, side: THREE.DoubleSide, depthWrite: false, clearcoat: 1, envMapIntensity: 1.3 }),
  box: glass(0xcfd8da, .2), case: std(0x17181a, .5, .1), green: std(0x2f7a3a, .5)
};
const rnd = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
export const SPICE = [['#f7f6f2', '#dcdad4', '#ffffff'], ['#fffdf6', '#e9e2cf', '#ffffff'], ['#a3240f', '#7d1808', '#c23a1a'], ['#6f7a3a', '#4b5626', '#98a059'], ['#3f6a33', '#274a20', '#6b8f4b']];
function speckle([a, b, c], leaf) {
  const k = document.createElement('canvas'); k.width = k.height = 256; const g = k.getContext('2d'); g.fillStyle = a; g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < (leaf ? 1500 : 5200); i++) { g.fillStyle = [b, c, a][i % 3]; g.globalAlpha = .75; const x = rnd() * 256, y = rnd() * 256; if (leaf) { g.save(); g.translate(x, y); g.rotate(rnd() * 6); g.fillRect(-6, -2, 6 + rnd() * 9, 3 + rnd() * 2); g.restore(); } else g.fillRect(x, y, 2.4, 2.4); }
  const t = new THREE.CanvasTexture(k); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}

// ---------------------------------------------------------------- helpers
function mesh(geo, mat, x = 0, y = 0, z = 0, cast = true) { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); const see = mat.transparent; m.castShadow = cast && !see; m.receiveShadow = !see; return m; }
const box = (w, h, d, mat, x, y, z, r = 0) => mesh(r ? new RoundedBoxGeometry(w, h, d, 3, r) : new THREE.BoxGeometry(w, h, d), mat, x, y, z);
const cylY = (r, y1, y2, mat, x = 0, z = 0, r2 = r, n = 40) => mesh(new THREE.CylinderGeometry(r2, r, y2 - y1, n), mat, x, (y1 + y2) / 2, z);
const cylX = (r, x1, x2, mat, n = 40) => { const m = mesh(new THREE.CylinderGeometry(r, r, x2 - x1, n), mat, (x1 + x2) / 2, 0, 0); m.rotation.z = Math.PI / 2; return m; };
function pipe(pts, mat, n = 48) { return mesh(new THREE.LatheGeometry(pts.map(p => new THREE.Vector2(...p)), n), mat); }      // around y
const tube = (ro, ri, a, b, mat) => pipe([[ri, a], [ro, a], [ro, b], [ri, b], [ri, a]], mat);
const alongX = m => { m.rotation.z = -Math.PI / 2; return m; };
class Helix extends THREE.Curve { constructor(r, len) { super(); this.r = r; this.len = len; } getPoint(t, o = new THREE.Vector3()) { const s = t * this.len, a = 2 * Math.PI * s / PITCH; return o.set(s, this.r * Math.cos(a), this.r * Math.sin(a)); } }
export const springGeo = new THREE.TubeGeometry(new Helix(8, 149), 560, 1, 8);
let railGeo = {};
function rail(len) {
  if (!railGeo[len]) { const s = new THREE.Shape(), p = [], q = [[10, -3], [6, -3], [6, 3], [10, 3], [10, 10]]; for (let k = 0; k < 4; k++) for (const [x, y] of q) { const c = [1, 0, -1, 0][k], d = [0, 1, 0, -1][k]; p.push([x * c - y * d, x * d + y * c]); } p.forEach((v, i) => i ? s.lineTo(...v) : s.moveTo(...v)); railGeo[len] = new THREE.ExtrudeGeometry(s, { depth: len, bevelEnabled: false }).translate(0, 0, -len / 2); }
  return mesh(railGeo[len], M.alu);
}
function wire(pts, color, r = 1.3) { const c = new THREE.CatmullRomCurve3(pts, false, 'catmullrom', .25), m = mesh(new THREE.TubeGeometry(c, 90, r, 7), std(color, .6)); m.userData.curve = c; return m; }
function label(text, w, h, bg, fg, size = 44) { const k = document.createElement('canvas'); k.width = 512; k.height = Math.round(512 * h / w); const g = k.getContext('2d'); g.fillStyle = bg; g.fillRect(0, 0, k.width, k.height); g.fillStyle = fg; g.font = `600 ${size}px Barlow,Arial`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 256, k.height / 2); const t = new THREE.CanvasTexture(k); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshStandardMaterial({ map: t, roughness: .6 }), 0, 0, 0, false); }

// ---------------------------------------------------------------- the machine
export function machine() {
  const root = new THREE.Group(), parts = [], out = { root, parts, tubes: [], anchors: {} };
  const put = (o, par, ...ex) => { par.add(o); if (ex.length) { o.userData.home = o.position.clone(); o.userData.ex = V(...ex); parts.push(o); } return o; };
  const group = (par, ...ex) => put(new THREE.Group(), par, ...ex);

  // frame
  const fr = group(root);
  for (const z of [-160, 160]) for (const y of [10, 130]) { const r = rail(500); r.rotation.y = Math.PI / 2; r.position.set(0, y, z); fr.add(r); }
  for (const [x, y] of [[0, 10], [-185, 10], [-195, 130], [-53, 130], [53, 130], [195, 130]]) { const r = rail(300); r.position.set(x, y, 0); fr.add(r); }
  for (const x of [-240, 240]) for (const z of [-160, 160]) { const r = rail(100); r.rotation.x = Math.PI / 2; r.position.set(x, 70, z); fr.add(r); const e = box(4, 20, 20, M.black, x + Math.sign(x) * 11.8, 10, z); fr.add(e); const e2 = e.clone(); e2.position.y = 130; fr.add(e2); }
  const gus = new THREE.ExtrudeGeometry(new THREE.Shape([[0, 0], [17, 0], [0, 17]].map(p => new THREE.Vector2(...p))), { depth: 16, bevelEnabled: false }).translate(0, 0, -8);
  const corner = (x, y, z, ry, rz) => { const g = mesh(gus, M.bracket, x, y, z); g.rotation.set(0, ry, rz); fr.add(g); };
  for (const z of [-160, 160]) { corner(-230, 20, z, 0, 0); corner(230, 20, z, Math.PI, 0); corner(-230, 120, z, 0, -Math.PI / 2); corner(230, 120, z, Math.PI, -Math.PI / 2); }
  for (const [x, y] of [[0, 10], [-185, 10], [-195, 130], [-53, 130], [53, 130], [195, 130]]) for (const s of [-1, 1]) { const g = mesh(gus, M.bracket, x + 10, y, 150 * s); g.rotation.set(Math.PI / 2 * 1, 0, s > 0 ? -Math.PI / 2 : 0); fr.add(g); }
  for (const x of [-235, 235]) for (const z of [-160, 160]) fr.add(cylY(9, -5, 0, M.black, x, z));

  // spice tubes
  const tex = SPICE.map((s, i) => speckle(s, i > 2));
  const names = ['Salt', 'Sugar', 'Paprika', 'Oregano', 'Basil'];
  PLACE.forEach(([mx, mz, ox, oz], i) => {
    const g = new THREE.Group(); g.position.set(mx, AXIS, mz); g.rotation.y = Math.atan2(-(oz - mz), ox - mx); root.add(g);
    const lat = [-1, 0, 1, -1, 1][i] * (i > 2 ? -1 : 1);
    const mot = group(g, -62, 0, 0);
    mot.add(box(40, 42.3, 42.3, M.motor, -20, 0, 0, 3), box(8, 42.6, 42.6, M.alu, -4, 0, 0, 3), box(8, 42.6, 42.6, M.alu, -36, 0, 0, 3), cylX(2.5, 0, 24, M.steel), cylX(11, 0, 2, M.alu));
    mot.add(box(3, 53, 50, M.bracket, 1.5, -1.5, 0), box(45, 2.5, 50, M.bracket, -20, -26.7, 0), box(12, 8, 18, M.white, -43, -12, 0, 1));
    for (const a of [-15.5, 15.5]) for (const b of [-15.5, 15.5]) { const s = cylX(2.8, 3, 5, M.black, 12); s.position.set(4, a, b); mot.add(s); }
    const rot = new THREE.Group(); g.add(rot);
    const spr = mesh(springGeo, M.steel, 9); rot.add(spr);
    const co = cylX(7, 8, 33, M.coup); rot.add(co); const sc = cylY(3.8, 8.6, 11, M.black, 13.5, 0, 3, 16); rot.add(sc);
    const cap = group(g, -30, 0, 0); const capMat = M.cap.clone(); capMat.transparent = true; cap.add(alongX(pipe([[4, 3], [15.5, 3], [15.5, 28], [12.6, 28], [12.6, 6], [4, 6], [4, 3]], capMat))); cap.children[0].castShadow = false;
    const tee = group(g, 0, 62, 0);
    tee.add(alongX(tube(12.5, 10.5, 18, 48, M.acr)), alongX(tube(15.5, 12.5, 28, 102, M.tee)));
    const br = tube(15.5, 12.5, 14, 37, M.tee); br.position.x = 65; tee.add(br); const nk = tube(12.5, 10.5, 14, 58, M.acr); nk.position.x = 65; tee.add(nk);
    const outl = group(g, 0, 26, 0); outl.add(alongX(tube(12.5, 10.5, 84, L, M.acr)));
    const ring = alongX(new THREE.Mesh(new THREE.TorusGeometry(11.5, 1, 8, 40), M.acr)); ring.rotation.set(0, Math.PI / 2, 0); ring.position.x = L; outl.add(ring);
    const red = group(g, 0, 78, 0); const rm = pipe([[12.5, 39], [16, 39], [16, 60], [30, 74], [30, 98], [25, 98], [25, 76], [12.5, 62], [12.5, 39]], M.pvc); rm.position.x = 65; red.add(rm);
    const jar = group(g, 0, 96, 0); const jt = tube(25, 23, 76, 174, M.acr); jt.position.x = 65; jar.add(jt);
    const lid = group(g, 0, 128, 0); const lm = pipe([[0, 178], [26, 178], [28, 176], [28, 160], [25, 160], [25, 174], [0, 174]], M.pvc); lm.position.x = 65; lid.add(lm);
    const tg = label(names[i], 44, 15, '#231815', '#ffffff', 96); tg.position.set(65, 88, 0); const tag = new THREE.Group(); tag.add(tg); red.add(tag); out.tags = out.tags || []; out.tags.push([tg, g]);
    // clip on the rail
    const clip = group(g, 0, 0, 0); clip.add(box(14, 14, 24, M.black, 125, -21, 0, 2)); const cr = mesh(new THREE.TorusGeometry(14, 1.8, 8, 40, Math.PI * 1.35), M.black, 125, 0, 0); cr.rotation.set(0, Math.PI / 2, 0); cr.rotation.z = 0; cr.rotation.x = 0; const ch = new THREE.Group(); ch.add(cr); ch.position.set(0, 0, 0); cr.rotation.set(Math.PI * 1.175 + Math.PI / 2 * 0, Math.PI / 2, 0, 'YXZ'); clip.add(box(14, 26, 2.6, M.black, 125, -4, 13.8), box(14, 26, 2.6, M.black, 125, -4, -13.8));
    // spice inside: jar, cone, neck, bed in the tube
    const sm = new THREE.MeshStandardMaterial({ map: tex[i], roughness: .95, envMapIntensity: .55 });
    const jt2 = tex[i].clone(); jt2.repeat.set(3, 1.8); const jm = new THREE.MeshStandardMaterial({ map: jt2, roughness: .95, envMapIntensity: .55 });
    const fill = mesh(new THREE.CylinderGeometry(22.6, 22.6, 1, 40).translate(0, .5, 0), jm, 65, 75, 0), heap = mesh(new THREE.SphereGeometry(22.6, 40, 10, 0, 6.2832, 0, Math.PI / 2).scale(1, .22, 1), jm, 65, 75, 0);
    const inJar = group(g, 0, 96, 0); inJar.add(fill, heap);
    const inTee = group(g, 0, 62, 0); inTee.add(cylY(10.2, 2, 62, sm, 65), cylY(10.2, 60, 75.2, sm, 65, 0, 22.6));
    const top = -.5, a0 = Math.asin(top / 10.3), sh = new THREE.Shape(); sh.absarc(0, 0, 10.3, Math.PI - a0, 2 * Math.PI + a0, false);
    const bt = tex[i].clone(); bt.repeat.set(1 / 30, 1 / 30); const bm = new THREE.MeshStandardMaterial({ map: bt, roughness: .95, envMapIntensity: .55 });
    const bed = mesh(new THREE.ExtrudeGeometry(sh, { depth: L - 38, bevelEnabled: false, curveSegments: 24 }), bm, 34, 0, 0, false); bed.rotation.y = Math.PI / 2; bed.scale.x = 1; const inTube = new THREE.Group(); inTube.add(bed); g.add(inTube);
    out.tubes.push({ g, rot, cap: capMat, fill, heap, bed: bt, inTube, tex: tex[i], map: sm, ox, oz });
  });

  // scale
  const sc = new THREE.Group(); root.add(sc);
  sc.add(box(12, 4, 11, M.bracket, 0, 22, -17.5));
  const cell = new THREE.Group(); sc.add(cell);
  const cs = new THREE.Shape(); cs.moveTo(-23.5, 0); cs.lineTo(23.5, 0); cs.lineTo(23.5, 6); cs.lineTo(-23.5, 6); for (const h of [-4.2, 4.2]) { const p = new THREE.Path(); p.absarc(h, 3, 2.35, 0, 6.2832, true); cs.holes.push(p); }
  const cg = new THREE.ExtrudeGeometry(cs, { depth: 12, bevelEnabled: false, curveSegments: 20 }); cg.translate(0, 0, -6); cg.rotateY(-Math.PI / 2);
  const cm = mesh(cg, M.cell, 0, 24, 0); cell.add(cm, box(12.6, 7, 15, M.gum, 0, 27, 0, 1));
  const pl = new THREE.Group(); root.add(pl);
  const free = group(pl); free.add(box(12, 4, 11, M.bracket, 0, 32, 17.5));
  const plate = group(pl, 0, 26, 70); plate.add(box(100, 2, 100, M.plate, 0, 35, 0)); for (const z of [14, 21]) plate.add(cylY(2.6, 36, 37.4, M.steel, 0, z, 2.2, 16));
  for (const z of [-14, -21]) sc.add(cylY(2.7, 30, 32.4, M.steel, 0, z, 2.7, 16));
  sc.add(cylY(3, 20, 23.4, M.red, 0, 17.5, 3, 16));
  const bowl = group(pl, 0, 34, 235); const pr = [[0, 36.6], [30, 36.6], [40, 38.5], [49, 46], [56, 62], [59.5, 92], [61, 93], [60.6, 94.6], [58, 93], [54.4, 63], [47.6, 47.6], [39, 40.6], [30, 38.6], [0, 38.6]];
  bowl.add(pipe(pr, M.bowl, 64));
  const hx = group(root, 0, 0, -0.01); hx.add(box(20, 2, 34, M.green, 0, 24, -75), box(9, 2, 9, M.black, 0, 26, -78), box(3, 5, 12, M.black, 0, 26, -62), box(12, 6, 3, M.black, 0, 27, -90)); 
  root.add(wire([V(3, 26, -24), V(9, 23, -38), V(-6, 24, -50), V(0, 27, -60)], 0xc8372a, .7), wire([V(-3, 26, -24), V(-9, 23, -38), V(8, 24, -50), V(3, 27, -60)], 0x2f7a3a, .7));

  // electronics box
  const eb = group(root, -150, 0, 60); eb.position.set(-185, 20, 0); eb.userData.home = eb.position.clone();
  const lidB = group(eb, 0, 0, 0); eb.add(box(120, 58, 200, M.box, 0, 30, 0, 5)); lidB.add(box(120, 3, 200, M.box, 0, 60, 0));
  const bd = new THREE.Group(); bd.position.set(0, 12, 0); eb.add(bd); bd.add(box(84, 2, 110, M.pcb, 0, 0, 0));
  const slots = [-34, -17, 0, 17, 34], leds = [];
  bd.add(...slots.flatMap((z, k) => { const led = mesh(new THREE.SphereGeometry(2, 12, 10), new THREE.MeshStandardMaterial({ color: 0x3a1512, emissive: 0xff5a2a, emissiveIntensity: 0 }), 4, 3, z + 5, false); leds.push(led.material); return [box(15, 6, 11, M.red, -20, 5, z), box(9, 7, 8, M.alu, -20, 11, z, .6), box(6, 7, 11, M.white, -38, 4, z), led]; }));
  const esp = new THREE.MeshStandardMaterial({ color: 0xc9ccd0, roughness: .3, metalness: .9, emissive: 0x3aa0ff, emissiveIntensity: 0 }); bd.add(box(25, 4, 18, esp, 26, 3, 26), box(10, 9, 22, M.black, 20, 5, -42), box(12, 11, 20, M.green, 32, 6, 0));
  const ant = cylY(3.4, 0, 62, M.black, 0, 0, 2.6); ant.position.set(52, 72, 82); eb.add(ant);

  // touch screen on the front rail
  const scr = group(root, 0, 34, 120); scr.position.set(0, 168, 184); scr.rotation.x = -.42; scr.userData.home = scr.position.clone();
  scr.add(box(116, 79, 17, M.case, 0, 0, 0, 4)); const can = document.createElement('canvas'); can.width = 800; can.height = 480; const ct = new THREE.CanvasTexture(can); ct.colorSpace = THREE.SRGBColorSpace; ct.anisotropy = 8;
  const face = mesh(new THREE.PlaneGeometry(97, 58.2), new THREE.MeshBasicMaterial({ map: ct, toneMapped: false }), 0, 0, 8.7, false); scr.add(face, box(103, 64, .6, M.black, 0, 0, 8.3)); root.add(box(26, 30, 3, M.bracket, 0, 140, 172.5));

  // wires
  const wires = [], ends = PLACE.map(([mx, mz], i) => { const g = out.tubes[i].g; g.updateMatrixWorld(); return V(-46, -13, 0).applyMatrix4(g.matrixWorld); });
  ends.forEach((e, i) => { const p = V(-223, 36, slots[i]), pts = i < 3 ? [e, V(-240, 138, e.z * .95), V(-247, 95, slots[i] * 1.6), V(-245, 45, slots[i]), p] : [e, V(236, 140, e.z * 1.2), V(226, 60, -128 + i * 2), V(150, 24, -141 + i * 3), V(-60, 24, -141 + i * 3), V(-215, 26, -128 + i * 3), V(-238, 34, -60), p]; const w = wire(pts, [0x202224, 0x2b2e31, 0x202224, 0x2b2e31, 0x202224][i], 2.1); root.add(w); wires.push(w); });
  const hw = wire([V(0, 27, -92), V(-20, 22, -120), V(-70, 14, -128), V(-120, 20, -90), V(-165, 36, -42)], 0xd79a00, 1.5); root.add(hw);
  const sw = wire([V(-20, 150, 178), V(-40, 116, 172), V(-90, 112, 170), V(-170, 80, 150), V(-185, 45, 60)], 0xc8372a, 1.4); root.add(sw);
  const brick = group(root, -40, 0, -40); brick.add(box(110, 32, 50, M.black, -330, 11, -150, 6)); brick.add(label('24 V  4 A', 60, 18, '#e8e4dc', '#231815', 90)); brick.children[1].rotation.x = -Math.PI / 2; brick.children[1].position.set(-330, 27.3, -150);
  const bw = wire([V(-275, 11, -150), V(-255, 4, -120), V(-262, 10, -60), V(-243, 34, -12)], 0x141516, 2.6), mains = wire([V(-385, 11, -150), V(-430, 0, -160), V(-520, -2, -120), V(-700, -2, -260)], 0x141516, 3.2); root.add(bw, mains);
  Object.assign(out, { fr, sc, hx, brick, scr, can, ct, pl, cell, bowl, eb, leds, esp, wires, hw, sw, bw, looms: [...wires, hw, sw, bw], plate, face });
  out.anchors = { 'Touch screen': [scr, V(40, 42, 8)], 'Motor': [out.tubes[2].g.children[0], V(-20, 22, 10)], 'Steel spring': [out.tubes[2].rot, V(120, 9, 0)], 'Spice jar': [out.tubes[2].g.children.find(c => c.userData.ex?.y === 96), V(65, 150, 18)], 'Lid': [out.tubes[3].g.children.find(c => c.userData.ex?.y === 128), V(65, 178, 0)], 'Clear tee': [out.tubes[2].g.children.find(c => c.userData.ex?.y === 62), V(98, 0, 15)], 'Bowl': [bowl, V(52, 80, 20)], 'Scale': [cell, V(6, 27, 10)], 'Control board (ESP32)': [bd, V(-20, 8, 40)], '24 V power': [brick, V(-330, 28, -130)] };
  return out;
}

export { mesh, box, cylY, cylX, pipe, tube, alongX, rail, wire, label, std, speckle };
