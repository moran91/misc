// person.js - the builder: a body, and two hands with 16 bones each that can grip a part of any size.
import * as THREE from './lib/three.module.min.js';
const V = (x, y, z) => new THREE.Vector3(x, y, z), Qt = () => new THREE.Quaternion(), rad = d => d * Math.PI / 180, cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const SKIN = 0xc98f6b;

// ---------------------------------------------------------------- solid shapes from distance functions ("surface nets")
export const smin = (a, b, k) => { const h = Math.max(k - Math.abs(a - b), 0) / k; return Math.min(a, b) - h * h * k / 4; };
export function capsule(x, y, z, a, b, r1, r2 = r1) { const bx = b.x - a.x, by = b.y - a.y, bz = b.z - a.z, px = x - a.x, py = y - a.y, pz = z - a.z, h = cl((px * bx + py * by + pz * bz) / (bx * bx + by * by + bz * bz)); return Math.hypot(px - bx * h, py - by * h, pz - bz * h) - r1 - (r2 - r1) * h; }
export const ellip = (x, y, z, rx, ry, rz) => { const k0 = Math.hypot(x / rx, y / ry, z / rz), k1 = Math.hypot(x / rx / rx, y / ry / ry, z / rz / rz); return k1 ? k0 * (k0 - 1) / k1 : -Math.min(rx, ry, rz); };
export const rbox = (x, y, z, a, b, c, r) => { const X = Math.abs(x) - a + r, Y = Math.abs(y) - b + r, Z = Math.abs(z) - c + r; return Math.hypot(Math.max(X, 0), Math.max(Y, 0), Math.max(Z, 0)) + Math.min(Math.max(X, Y, Z), 0) - r; };
export function solid(f, lo, hi, h) {
  const n = lo.map((a, i) => Math.ceil((hi[i] - a) / h) + 1), [nx, ny, nz] = n, g = new Float32Array(nx * ny * nz), id = (i, j, k) => i + nx * (j + ny * k), pos = [], ix = new Int32Array(nx * ny * nz).fill(-1), tri = [];
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) g[id(i, j, k)] = f(lo[0] + i * h, lo[1] + j * h, lo[2] + k * h);
  const E = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]], c = new Float32Array(8);
  for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    let m = 0; for (let q = 0; q < 8; q++) { c[q] = g[id(i + (q & 1), j + (q >> 1 & 1), k + (q >> 2))]; if (c[q] < 0) m |= 1 << q; } if (!m || m === 255) continue;
    let x = 0, y = 0, z = 0, w = 0; for (const [a, b] of E) if ((c[a] < 0) !== (c[b] < 0)) { const t = c[a] / (c[a] - c[b]); x += (a & 1) + ((b & 1) - (a & 1)) * t; y += (a >> 1 & 1) + ((b >> 1 & 1) - (a >> 1 & 1)) * t; z += (a >> 2) + ((b >> 2) - (a >> 2)) * t; w++; }
    ix[id(i, j, k)] = pos.length / 3; pos.push(lo[0] + (i + x / w) * h, lo[1] + (j + y / w) * h, lo[2] + (k + z / w) * h);
  }
  const quad = (a, b, c2, d, flip) => { if (a < 0 || b < 0 || c2 < 0 || d < 0) return; flip ? tri.push(a, c2, b, a, d, c2) : tri.push(a, b, c2, a, c2, d); };
  for (let k = 1; k < nz - 1; k++) for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) {
    const s = g[id(i, j, k)] < 0;
    if (s !== g[id(i + 1, j, k)] < 0) quad(ix[id(i, j - 1, k - 1)], ix[id(i, j, k - 1)], ix[id(i, j, k)], ix[id(i, j - 1, k)], !s);
    if (s !== g[id(i, j + 1, k)] < 0) quad(ix[id(i - 1, j, k - 1)], ix[id(i - 1, j, k)], ix[id(i, j, k)], ix[id(i, j, k - 1)], !s);
    if (s !== g[id(i, j, k + 1)] < 0) quad(ix[id(i - 1, j - 1, k)], ix[id(i, j - 1, k)], ix[id(i, j, k)], ix[id(i - 1, j, k)], !s);
  }
  const nor = new Float32Array(pos.length), e = h * .3; for (let q = 0; q < pos.length; q += 3) { for (let it = 0; it < 2; it++) { const x = pos[q], y = pos[q + 1], z = pos[q + 2], d = f(x, y, z); let a = f(x + e, y, z) - f(x - e, y, z), b = f(x, y + e, z) - f(x, y - e, z), c3 = f(x, y, z + e) - f(x, y, z - e); const l = Math.hypot(a, b, c3) || 1; a /= l; b /= l; c3 /= l; nor[q] = a; nor[q + 1] = b; nor[q + 2] = c3; if (!it) { const st = cl(d, -h / 2, h / 2); pos[q] -= a * st; pos[q + 1] -= b * st; pos[q + 2] -= c3 * st; } } }
  const G = new THREE.BufferGeometry(); G.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); G.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); G.setIndex(tri); return G;
}

// ---------------------------------------------------------------- hand. Wrist at 0, fingers along +y, palm faces +z, right thumb on +x.
const FN = [[27, 86, 0, 42, 25, 20, -11], [8, 91, 1, 46, 28, 21, -3], [-11, 87, 0, 42, 26, 21, 6], [-28, 78, -1, 33, 20, 18, 15]], FR = [8.6, 7.6, 7];
const TB = V(23, 20, 6), TL = [43, 32, 26], TR = [12.5, 9.4, 8], TD = [V(.66, .7, .28).normalize(), V(.6, .78, .18).normalize(), V(.52, .84, .12).normalize()], Y = V(0, 1, 0);
const segs = [];                                                   // [bone, a, b, r1, r2, finger]
FN.forEach(([x, y, z, a, b, c, sp], f) => { let p = V(x, y, z); const d = V(-Math.sin(rad(sp)), Math.cos(rad(sp)), 0); [a, b, c].forEach((l, i) => { const q = p.clone().addScaledVector(d, l); segs.push([1 + f * 3 + i, p, q, FR[i] + .5 - (f === 3 ? 1.2 : 0), (FR[i + 1] || 6.2) - (f === 3 ? 1.2 : 0), f]); p = q; }); });
{ let p = TB.clone(); TL.forEach((l, i) => { const q = p.clone().addScaledVector(TD[i], l); segs.push([13 + i, p, q, TR[i], TR[i + 1] || 6.6, 4]); p = q; }); }
function palm(x, y, z) { const w = 26 + 12 * cl(y / 70), d = rbox(x, y - 44, z, w, 46, 12.5 + 1.5 * cl(1 - y / 60), 11.5), wr = ellip(x, y + 1, z, 26, 25, 19); return smin(smin(d, wr, 24), capsule(x, y, z, V(20, 24, 8), V(34, 52, 11), 13, 9), 12); }
const chain = (x, y, z, f) => { let d = 1e9; for (const s of segs) if (s[5] === f) d = smin(d, capsule(x, y, z, s[1], s[2], s[3], s[4]), 3); return d; };
let handGeo;
function makeHandGeo() {
  const f = (x, y, z) => { const p = palm(x, y, z); let d = p; for (let i = 0; i < 5; i++) d = Math.min(d, smin(chain(x, y, z, i), p, i === 4 ? 9 : 6)); return d; };
  const g = solid(f, [-62, -46, -26], [98, 194, 40], 2.1), P = g.attributes.position, n = P.count, si = new Uint16Array(n * 4), sw = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) { const x = P.getX(i), y = P.getY(i), z = P.getZ(i); let own = 0, bd = 1e9; for (let k = 0; k < 5; k++) { const d = chain(x, y, z, k); if (d < bd) { bd = d; own = k; } } const w = [[0, Math.exp(-Math.max(0, palm(x, y, z)) / 3)]]; for (const s of segs) if (s[5] === own) w.push([s[0], Math.exp(-Math.max(0, capsule(x, y, z, s[1], s[2], s[3], s[4])) / 2.6)]); const T = w.reduce((a, b) => a + b[1], 0) || 1; w.forEach(([b, v], k) => { si[i * 4 + k] = b; sw[i * 4 + k] = v / T; }); }
  g.setAttribute('skinIndex', new THREE.BufferAttribute(si, 4)); g.setAttribute('skinWeight', new THREE.BufferAttribute(sw, 4)); return g;
}
const qx = a => Qt().setFromAxisAngle(V(1, 0, 0), rad(a)), qz = a => Qt().setFromAxisAngle(V(0, 0, 1), rad(a));
const restT = TD.map(d => Qt().setFromUnitVectors(Y, d));
function thumb(tip) {                                                // aim the thumb so that its tip touches `tip`
  const to = tip.clone().sub(TB), m = TD[0].clone().lerp(to.clone().normalize(), .62).normalize(), a = TB.clone().addScaledVector(m, TL[0]), d = tip.clone().sub(a), l = cl(d.length(), 14, TL[1] + TL[2] - .5), dir = d.normalize(), A = Math.acos(cl((TL[1] ** 2 + l * l - TL[2] ** 2) / (2 * TL[1] * l), -1, 1)), pole = V(.75, -.1, .55); pole.addScaledVector(dir, -pole.dot(dir)).normalize();
  const s1 = dir.clone().multiplyScalar(Math.cos(A)).addScaledVector(pole, Math.sin(A)), b = a.clone().addScaledVector(s1, TL[1]), s2 = a.clone().addScaledVector(dir, l).sub(b).normalize(), G = [m, s1, s2].map((v, i) => Qt().setFromUnitVectors(TD[i], v).multiply(restT[i]));
  return [G[0], G[0].clone().invert().multiply(G[1]), G[1].clone().invert().multiply(G[2])];
}
const fingers = (A, sp = .35) => A.flatMap(([a, b, c], f) => [qz(FN[f][6] * sp).multiply(qx(a)), qx(b), qx(c)]);
const tipOf = (f, a, b, c) => { const [x, y, z, l, m, n] = FN[f], r = rad; return V(x, y + l * Math.cos(r(a)) + m * Math.cos(r(a + b)) + n * .8 * Math.cos(r(a + b + c)), z + l * Math.sin(r(a)) + m * Math.sin(r(a + b)) + n * .8 * Math.sin(r(a + b + c))); };
const memo = {}, keep = (k, f) => memo[k] || (memo[k] = f());
export const pose = {
  // tips of thumb and index (or all fingers) either side of something `w` mm thick
  pinch: (w, all) => keep('p' + w + all, () => { const k = cl(w / 42, 0, 1.15), a = 50 - 15 * k, b = 45 - 10 * k, c = 25 - 10 * k, t = tipOf(0, a, b, c), th = V(16, t.y - w - 14.5, t.z - 1), o = all ? [[a - 1, b, c], [a - 1, b + 1, c], [a + 4, b + 3, c]] : [[a + 9, b + 14, c + 6], [a + 14, b + 24, c + 10], [a + 18, b + 28, c + 12]]; return { q: [...fingers([[a, b, c], ...o]), ...thumb(th)], c: V(all ? 14 : 20, t.y - w / 2 - 7.2, t.z - 1) }; }),
  // whole hand wrapped around a bar of radius r lying across the palm
  wrap: r => keep('w' + r, () => { const yc = 70 + r * .25, zc = 13.5 + r, A = FN.map(([, y0, z0, ...L], f) => { let y = y0, z = z0, s = 0; const out = []; L.forEach((l, i) => { let best = 0; for (let a = 0; a <= 100; a += 2) { const y2 = y + l * Math.cos(rad(s + a)), z2 = z + l * Math.sin(rad(s + a)), h = cl(((yc - y) * (y2 - y) + (zc - z) * (z2 - z)) / (l * l)), d = Math.hypot(y + (y2 - y) * h - yc, z + (z2 - z) * h - zc); if (d < r + FR[i] - .8 && a > 4) break; best = a; } out.push(best); s += best; y += l * Math.cos(rad(s)); z += l * Math.sin(rad(s)); }); return out; }); return { q: [...fingers(A, .15), ...thumb(V(30, yc - (r + 8) * .45, zc + (r + 8) * .85))], c: V(0, yc, zc) }; }),
  flat: { q: [...fingers([[8, 12, 8], [6, 10, 8], [8, 12, 8], [12, 14, 8]], .7), ...thumb(V(72, 92, 14))], c: V(0, 70, 14) },
  point: { q: [...fingers([[6, 8, 4], [70, 85, 45], [74, 88, 45], [76, 88, 45]]), ...thumb(V(16, 78, 44))], c: V(24, 170, 2) },
  up: { q: [...fingers([[78, 92, 50], [78, 94, 50], [78, 94, 50], [78, 94, 50]]), ...thumb(V(66, 92, 10))], c: V(0, 70, 20) }
};
export function hand(left) {
  handGeo ||= makeHandGeo(); const mat = new THREE.MeshStandardMaterial({ color: SKIN, roughness: .62, envMapIntensity: .6 }), m = new THREE.SkinnedMesh(handGeo, mat), B = Array.from({ length: 16 }, () => new THREE.Bone()); m.add(B[0]);
  FN.forEach(([x, y, z, a, b], f) => { const i = 1 + f * 3; B[0].add(B[i]); B[i].add(B[i + 1]); B[i + 1].add(B[i + 2]); B[i].position.set(x, y, z); B[i].quaternion.copy(qz(FN[f][6])); B[i + 1].position.y = a; B[i + 2].position.y = b; });
  B[0].add(B[13]); B[13].add(B[14]); B[14].add(B[15]); B[13].position.copy(TB); B[14].position.y = TL[0]; B[15].position.y = TL[1]; B[13].quaternion.copy(restT[0]); B[14].quaternion.copy(restT[0].clone().invert().multiply(restT[1])); B[15].quaternion.copy(restT[1].clone().invert().multiply(restT[2]));
  m.updateMatrixWorld(true); m.bind(new THREE.Skeleton(B)); m.frustumCulled = false; m.castShadow = m.receiveShadow = true;
  const nail = new THREE.MeshStandardMaterial({ color: 0xe9bfa6, roughness: .3 }); [3, 6, 9, 12, 15].forEach((b, i) => { const s = new THREE.Mesh(new THREE.SphereGeometry(1, 16, 10), nail); s.scale.set(i === 4 ? 5.6 : 4.5, i === 4 ? 7 : 6, 1.6); s.position.set(0, i === 4 ? 19 : [15, 16, 16, 13][i], i === 4 ? -6.4 : -5.6 + (i === 3 ? 1 : 0)); B[b].add(s); });
  const g = new THREE.Group(); g.add(m); if (left) m.scale.x = -1;
  return { g, set(q) { q.forEach((v, i) => B[i + 1].quaternion.copy(v)); }, left };
}

// ---------------------------------------------------------------- body
const std = (c, r = .8) => new THREE.MeshStandardMaterial({ color: c, roughness: r, envMapIntensity: .6 });
export function person() {
  const root = new THREE.Group(), up = new THREE.Group(), add = (p, g, m, x = 0, y = 0, z = 0) => { const o = new THREE.Mesh(g, m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = true; p.add(o); return o; }; root.add(up); up.position.set(0, -140, -400);
  // `up` turns around the hips, 540 mm below the shoulders
  const shirt = std(0xe8e2d5, .9), apron = std(0x9c2f1c, .85), torso = (x, y, z) => { let d = ellip(x, y - 330, z, 172, 200, 108); d = smin(d, ellip(x, y - 90, z, 150, 210, 104), 60); return smin(d, capsule(x, y, z, V(-150, 478, -6), V(150, 478, -6), 50), 60); };
  add(up, solid((x, y, z) => Math.max(torso(x, y, z), y - 548), [-230, 0, -140], [230, 560, 140], 9), shirt);
  add(up, solid((x, y, z) => Math.max(torso(x, y, z) - 5, 4 - z, y - 430, Math.abs(x) - (y > 330 ? 92 + (430 - y) * .5 : 150)), [-190, 0, -10], [190, 440, 140], 7), apron);
  for (const s of [-1, 1]) { const st = new THREE.TubeGeometry(new THREE.CatmullRomCurve3([V(s * 84, 424, 96), V(s * 78, 500, 58), V(s * 62, 540, 0)]), 20, 8, 8); add(up, st, apron).scale.z = 1; }
  const head = new THREE.Group(); head.position.set(0, 540, 6); up.add(head); const sk = std(SKIN, .62);
  const hf = (x, y, z) => { const X = Math.abs(x); let d = ellip(x, y - 118, z - 6, 74, 92, 86); d = smin(d, ellip(x, y - 72, z - 24, 52, 52, 56), 34); d = smin(d, capsule(x, y, z, V(0, -30, -10), V(0, 60, -6), 47, 44), 20); d = smin(d, capsule(x, y, z, V(0, 122, 86), V(0, 98, 97), 6, 10.5), 12); return smin(d, ellip(X - 76, y - 108, z + 4, 9, 22, 14), 6); };
  add(head, solid(hf, [-95, -45, -95], [95, 220, 120], 4.5), sk);
  add(head, solid((x, y, z) => { const line = 150 + 10 * Math.sin(x * .04) - Math.max(0, -z) * .62 - Math.max(0, Math.abs(x) - 52) * .9; return smin(Math.max(ellip(x, y - 122, z + 2, 81, 101, 93), line - y + (z > 40 ? 12 : 0)), ellip(x - 22, y - 200, z - 48, 46, 22, 36), 24); }, [-95, 10, -110], [95, 240, 110], 4.5), std(0x2b1c14, .75));
  const dark = std(0x1d1512, .35); for (const s of [-1, 1]) { const e = add(head, new THREE.SphereGeometry(1, 20, 14), dark, s * 27, 122, 82); e.scale.set(6.2, 8, 4); const w = add(head, new THREE.SphereGeometry(1, 10, 8), std(0xffffff), s * 27 + 2, 125, 85.6); w.scale.setScalar(1.7); const b = add(head, new THREE.CapsuleGeometry(2.6, 20, 4, 8), std(0x2b1c14), s * 28, 141, 81); b.rotation.set(0, s * .3, Math.PI / 2 + s * .1); }
  const mo = add(head, new THREE.TorusGeometry(17, 2.2, 8, 24, 2), std(0x8a3f2f), 0, 88, 78); mo.rotation.set(-.12, 0, Math.PI + .57);
  const gl = new THREE.Group(); head.add(gl); const fr = std(0x20262b, .4), le = new THREE.MeshPhysicalMaterial({ color: 0xdff4f8, transparent: true, opacity: .26, roughness: .05, depthWrite: false }); for (const s of [-1, 1]) { const o = add(gl, new THREE.TorusGeometry(23, 2.4, 8, 36), fr, s * 28, 122, 95); o.scale.y = .8; o.rotation.y = s * .16; const l = add(gl, new THREE.CircleGeometry(22, 30), le, s * 28, 122, 95); l.scale.y = .8; l.castShadow = false; const a = add(gl, new THREE.CapsuleGeometry(2.2, 88, 4, 8), fr, s * 66, 122, 46); a.rotation.set(Math.PI / 2, 0, s * .28); } add(gl, new THREE.CapsuleGeometry(2.2, 8, 4, 8), fr, 0, 126, 98).rotation.z = Math.PI / 2;

  const L1 = 290, L2 = 262, arm = s => { const lathe = (p, m) => { const o = new THREE.Mesh(new THREE.LatheGeometry(p.map(([a, b]) => new THREE.Vector2(a, b)), 32), m); o.castShadow = o.receiveShadow = true; return o; }; const a = new THREE.Group(), b = new THREE.Group(); root.add(a, b); a.add(lathe([[0, -44], [22, -39], [38, -26], [46, -6], [49, 24], [46, 140], [42, L1], [36, L1 + 26], [20, L1 + 38], [0, L1 + 41]], shirt)); b.add(lathe([[0, -40], [28, -32], [41, -6], [43, 40], [42, 112], [45, 114], [45, 134], [36, 136]], shirt), lathe([[38, 118], [36, 150], [30, 200], [25.5, 238], [24, 258], [21, 270], [12, 280], [0, 283]], sk)); b.children[1].scale.z = .84; return { a, b, h: hand(s > 0), s }; };
  const R = arm(-1), L = arm(1); root.add(R.h.g, L.h.g);
  const S = V(0, 0, 0), W = V(0, 0, 0), D = V(0, 0, 0);
  return {
    root, up, head, glasses: gl, R, L,
    place(look, t) {                                                 // hands are already set: lean in as far as needed and bend the elbows
      let need = 0; for (const A of [R, L]) { const w = A.h.g.position; need = Math.max(need, Math.hypot(w.x - A.s * 186, w.y - 338, w.z + 404) - 505); } const lean = cl(need / 360, .04, .62); up.rotation.x = lean; up.updateMatrixWorld(true);
      for (const A of [R, L]) {
        S.set(A.s * 178, 470, -4).applyMatrix4(up.matrixWorld); W.copy(A.h.g.position); D.copy(W).sub(S); const d = Math.min(D.length(), L1 + L2 - 1), full = D.length(); D.normalize(); const c = cl((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1, 1), P = V(A.s * .8, -.75, -.3); P.addScaledVector(D, -P.dot(D)).normalize(); const E = S.clone().addScaledVector(D, L1 * c).addScaledVector(P, L1 * Math.sqrt(1 - c * c));
        A.a.position.copy(S); A.a.quaternion.setFromUnitVectors(Y, E.clone().sub(S).normalize()); const f = W.clone().sub(E); A.b.position.copy(E); A.b.scale.y = f.length() / L2; A.b.quaternion.setFromUnitVectors(Y, f.normalize()); A.over = full - (L1 + L2);
      }
      const hp = V(0, 0, 0).setFromMatrixPosition(head.matrixWorld), v = look.clone().sub(hp); head.rotation.set(cl(Math.atan2(-v.y - 60, Math.hypot(v.x, v.z)), -.2, .85) - lean * .9, cl(Math.atan2(v.x, v.z), -.7, .7), Math.sin(t * .7) * .015);
    }
  };
}
