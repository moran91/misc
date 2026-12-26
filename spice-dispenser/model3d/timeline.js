// timeline.js - the whole film as a pure function of time, so it can be scrubbed.
// Numbers match firmware/dispenser/doser.h: 75% first, then small top-ups, then a quarter turn back.
export const NAMES = ['Salt', 'Sugar', 'Paprika', 'Oregano', 'Basil'];
export const PLUGS = ['X', 'Y', 'Z1', 'E0', 'E1'];
export const PER_TSP = [6, 4.2, 2.3, 1, .7];
export const PER_TURN = [.73, .51, .28, .12, .085];
export const RECIPES = [
  ['Pizza sauce', [4, 4, 0, 8, 8]], ['Roast chicken', [8, 2, 16, 4, 0]], ['Potato wedges', [6, 0, 8, 4, 0]],
  ['Tomato pasta', [6, 2, 0, 4, 8]], ['Greek salad', [2, 0, 0, 6, 0]], ['BBQ rub', [8, 16, 24, 2, 0]], ['Shakshuka', [4, 2, 8, 1, 1]]];
const F = ['', '1/8', '1/4', '3/8', '1/2', '5/8', '3/4', '7/8'];
export const spoon = e => !e ? 'none' : e >= 24 && e % 24 === 0 ? e / 24 + ' tbsp' : e < 8 ? F[e] + ' tsp' : e % 8 ? `${e >> 3} ${F[e % 8]} tsp` : e / 8 + ' tsp';

export function build(r) {
  const eighths = RECIPES[r][1], target = eighths.map((e, i) => e / 8 * PER_TSP[i]);
  const used = target.map((g, i) => i).filter(i => target[i]);
  const T = { r, eighths, target, used, segs: [], ch: [], chapters: [] };
  let t = 0;
  const chap = (id, title) => T.chapters.push({ id, title, t });
  chap('whole', 'The machine'); t += 6;
  chap('apart', 'The parts'); T.apart = [t + .4, t + 2.6, t + 7.6, t + 9.6]; t += 10;
  chap('tap', 'Tap a recipe'); T.tap1 = t + 2; T.tap2 = t + 5.2; t += 6.2;
  chap('signal', 'The signal'); T.sig = [t + .3, t + 4.6]; t += 5;
  let prev = 0;
  used.forEach((c, k) => {
    const turns = target[c] / PER_TURN[c], slow = k === 0, g = target[c];
    const add = (kind, d, da, g0, g1) => { T.segs.push({ c, kind, t0: t, t1: t + d, da, g0, g1 }); t += d; };
    if (k === 1) chap('rest', 'The other spices');
    T.ch[c] = { t0: t };
    if (slow) {
      chap('push', 'The spring pushes'); add('turn', Math.min(8.5, Math.max(5, turns * .75 / .75)), .75 * turns, 0, .75 * g);
      chap('weigh', 'The scale checks'); add('weigh', 5.5, 0, .75 * g, .75 * g);
      chap('top', 'Small top-ups'); add('turn', 1.8, .17 * turns, .75 * g, .92 * g); add('weigh', 1.4, 0, .92 * g, .92 * g);
      add('turn', 1.1, .065 * turns, .92 * g, .985 * g); add('weigh', 1.4, 0, .985 * g, .985 * g);
      T.back = t; add('back', 1.6, -.25, .985 * g, .985 * g); t += .4;
    } else {
      add('move', .7, 0, 0, 0);
      add('turn', Math.min(3.4, 1.6 + turns * .12), .75 * turns, 0, .75 * g); add('weigh', .5, 0, .75 * g, .75 * g);
      add('turn', .7, .235 * turns, .75 * g, .985 * g); add('weigh', .5, 0, .985 * g, .985 * g); add('back', .35, -.25, .985 * g, .985 * g);
    }
    T.ch[c].t1 = t; prev = c;
  });
  chap('done', 'Done'); T.done = t; T.out = [t + 2.6, t + 4.6]; t += 7.5;
  T.end = t;
  return T;
}

export function at(T, t) {
  const s = { turns: [0, 0, 0, 0, 0], got: [0, 0, 0, 0, 0], c: -1, kind: 'idle' };
  for (const g of T.segs) {
    if (t < g.t0) break;
    let k = Math.min(1, (t - g.t0) / (g.t1 - g.t0));
    s.turns[g.c] += g.da * k; s.got[g.c] = g.g0 + (g.g1 - g.g0) * k;
    if (k < 1) { s.c = g.c; s.kind = g.kind; }
  }
  s.total = s.got.reduce((a, b) => a + b, 0);
  s.chapter = T.chapters.filter(c => c.t <= t + 1e-6).pop() || T.chapters[0];
  return s;
}

export function caption(T, t, s) {
  const c = T.used[0], n = NAMES[c].toLowerCase(), f = x => x.toFixed(2) + ' g', id = s.chapter.id;
  if (id === 'whole') return 'Five clear tubes, one for each spice. All five pour into one bowl, and the bowl stands on a scale.';
  if (id === 'apart') return 'Each tube is a motor, a steel spring, a clear tube and a jar on top. Nothing is glued, so it comes apart for washing.';
  if (id === 'tap') return t < T.tap1 ? 'You choose a recipe on the touch screen.' : t < T.tap2 ? `${RECIPES[T.r][0]}: every amount is shown, and you can change it by 1/8 teaspoon.` : 'You press START.';
  if (id === 'signal') return `The screen sends the recipe by radio to the control board in the box. The board switches on the ${n} motor.`;
  if (id === 'push') return `The motor turns the spring. Its coils push the ${n} along the tube until it falls into the bowl. This first run gives about three quarters of the dose.`;
  if (id === 'weigh') return `The motor stops. The weight bends a small metal bar under the bowl, and the bar’s signal becomes a number: ${f(s.got[c])}. The board wants ${f(T.target[c])}.`;
  if (id === 'top') return t >= T.back ? `${f(s.got[c])} is within 3% of ${f(T.target[c])}, so it stops. The spring turns back a quarter turn and nothing drips.` : s.kind === 'turn' ? `A small turn adds a little more: ${f(s.got[c])}.` : `Stop and weigh again: ${f(s.got[c])} of ${f(T.target[c])}.`;
  if (id === 'rest') return s.c < 0 ? 'The next spice starts by itself.' : `${NAMES[s.c]}: ${f(s.got[s.c])} of ${f(T.target[s.c])}. The same steps for each spice, shown faster here.`;
  return t < T.out[0] ? 'All spices are weighed, and the screen shows what was really poured.' : 'Take the bowl and cook.';
}
