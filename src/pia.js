import { VOXEL } from './carve.js';

// Tidying the pia that is left standing, while the aspirator works.
//
// Where brain has been taken from under it, pia stays until it is opened (`pial` in main.js), and what a round tip
// leaves of it is moth-eaten: shreds, islands, a ragged edge. Here the film is looked at cell by cell, and what would not
// hold is opened as well:
//   - what is held to standing brain nowhere, or only by a neck (narrower than twice REACH, or see HOLD);
//   - shreds and spikes narrower than that;
//   - at the edge of an opening, cells with more opening round them than pia, so that the edge runs smoothly.
// It only ever opens: nothing that is gone comes back, and pia with no opening near it is left alone.
// Crumbs of brain a fraction of a cell thick that cling to such pia go with it.

const REACH = 2;      // cells (1.6 mm)
const HOLD = 0.5;     // a piece has to be held along at least this share of its width (the root of its area)
const PASSES = 3;     // of smoothing the edge
const SOLID = 64;     // brain: a cell with less than this taken stands (CUT in braingrid.js)
const GONE = 127;
const OPEN = 1, BARE = 2, BACKED = 3; // what the film is in a cell: opened, standing alone, on brain that is there

/**
 * Tidy the pia inside a box of cells. Both volumes must have an operation begun, if it is to be undone. What runs on past
 * the box is taken to hold there. Returns the number of cells opened.
 * @param brain the BrainGrid; its volume is what has been taken of the brain
 * @param pial the volume of opened pia, on the same grid
 * @param own whether a part is a gyrus: where two of them meet, there is pia between them
 */
export function tidyPia(renderer, brain, pial, box, own) {
  const { nx, ny, nz, data: took } = brain.vol, sl = nx * ny, film = pial.data, owner = brain.owner;
  const x0 = Math.max(2, box.x0), y0 = Math.max(2, box.y0), z0 = Math.max(2, box.z0);
  const x1 = Math.min(nx - 3, box.x1), y1 = Math.min(ny - 3, box.y1), z1 = Math.min(nz - 3, box.z1);
  if (x0 > x1 || y0 > y1 || z0 > z1) return 0;
  for (let z = z0 - 1; z <= z1 + 1; z++) for (let y = y0 - 1; y <= y1 + 1; y++) brain.column(y + z * ny);
  const w = x1 - x0 + 1, h = y1 - y0 + 1, d = z1 - z0 + 1, wh = w * h, n = wh * d;
  const gyrus = brain.gyri ||= new Uint8Array([0, ...brain.parts.map((p) => (own(p) ? 1 : 0))]);
  const STEP = [1, -1, nx, -nx, sl, -sl];

  // What the film is in each cell. It is the outermost layer of cells of the brain, and of each gyrus where two meet.
  const is = new Uint8Array(n), bare = [], open = [];
  for (let z = 0, o = 0; z < d; z++) {
    for (let y = 0; y < h; y++) {
      let i = x0 + (y + y0) * nx + (z + z0) * sl;
      for (let x = 0; x < w; x++, i++, o++) {
        const a = owner[i];
        if (!a) continue;
        let edge = false, held = took[i] <= SOLID;
        for (let s = 0; s < 6; s++) {
          const j = i + STEP[s], b = owner[j];
          if (b === a) { if (took[j] <= SOLID && took[i] <= GONE) held = true; continue; }
          if (!b || (gyrus[a] && gyrus[b])) edge = true;
          else if (took[j] <= SOLID && took[i] <= GONE) held = true;
        }
        if (!edge) continue;
        if (film[i] > GONE) { is[o] = OPEN; open.push(o); } else if (held) is[o] = BACKED; else { is[o] = BARE; bare.push(o); }
      }
    }
  }
  if (!open.length || !bare.length) return 0;

  const NEAR = [];
  for (let c = -1; c <= 1; c++) for (let b = -1; b <= 1; b++) for (let a = -1; a <= 1; a++) if (a || b || c) NEAR.push([a, b, c, a + b * w + c * wh]);
  /** Call f(j) for the film cells round cell o. */
  const round = (o, f) => {
    const x = o % w, y = ((o / w) | 0) % h, z = (o / wh) | 0;
    for (const [a, b, c, s] of NEAR) {
      if (x + a < 0 || x + a >= w || y + b < 0 || y + b >= h || z + c < 0 || z + c >= d) continue;
      if (is[o + s]) f(o + s);
    }
  };
  const rim = (o) => { const x = o % w, y = ((o / w) | 0) % h, z = (o / wh) | 0; return !x || !y || !z || x === w - 1 || y === h - 1 || z === d - 1; };
  /** The cells of the film within `reach` steps of `from`, those of `from` marked too, going only over cells that pass. */
  const spread = (from, reach, pass) => {
    const seen = new Uint8Array(n);
    let now = from;
    for (const o of from) seen[o] = 1;
    for (let k = 0; k < reach && now.length; k++) {
      const next = [];
      for (const o of now) round(o, (j) => { if (!seen[j] && pass(j)) { seen[j] = 1; next.push(j); } });
      now = next;
    }
    return seen;
  };

  // Bare film out of reach of an opening is the body of it. Each stretch of body that is held to standing brain is kept,
  // and what lies within reach of it. So a neck, a spike or a shred too narrow to have a body goes.
  const near = spread(open, REACH, (j) => is[j] === BARE);
  const holds = new Uint8Array(n), seen = new Uint8Array(n), bodies = [];
  for (const o of bare) if (!near[o]) { let k = rim(o); if (!k) round(o, (j) => { if (is[j] === BACKED) k = true; }); if (k) holds[o] = 1; }
  for (const first of bare) {
    if (near[first] || seen[first]) continue;
    const one = [first];
    let held = 0;
    seen[first] = 1;
    for (let k = 0; k < one.length; k++) {
      held += holds[one[k]];
      round(one[k], (j) => { if (is[j] === BARE && !near[j] && !seen[j]) { seen[j] = 1; one.push(j); } });
    }
    if (held > HOLD * Math.sqrt(one.length)) for (const o of one) bodies.push(o);
  }
  const keep = spread(bodies, REACH, (j) => is[j] === BARE);
  const gone = [];
  // Right beside brain that stands, a cell's width stays: the edge is drawn back to the brain and no further.
  for (const o of bare) {
    if (keep[o] || rim(o)) continue;
    let by = false;
    round(o, (j) => { if (is[j] === BACKED) by = true; });
    if (!by) gone.push(o);
  }
  for (const o of gone) is[o] = OPEN;
  for (let pass = 0; pass < PASSES; pass++) {
    const more = [];
    for (const o of bare) {
      if (is[o] !== BARE || rim(o)) continue;
      let a = 0, b = 0;
      round(o, (j) => { if (is[j] === OPEN) a++; else b++; });
      if (a > b) more.push(o);
    }
    if (!more.length) break;
    for (const o of more) { is[o] = OPEN; gone.push(o); }
  }
  if (!gone.length) return 0;

  // Write it down. Between the cells the opening is graded by how much of the film round about is open, which rounds the
  // steps of the grid off; a cell of film that stays is never graded past the half at which it would go.
  let bx0 = w, by0 = h, bz0 = d, bx1 = 0, by1 = 0, bz1 = 0;
  for (const o of gone) {
    const x = o % w, y = ((o / w) | 0) % h, z = (o / wh) | 0;
    if (x < bx0) bx0 = x; if (x > bx1) bx1 = x;
    if (y < by0) by0 = y; if (y > by1) by1 = y;
    if (z < bz0) bz0 = z; if (z > bz1) bz1 = z;
  }
  const b = { x0: x0 + bx0 - 1, y0: y0 + by0 - 1, z0: z0 + bz0 - 1, x1: x0 + bx1 + 1, y1: y0 + by1 + 1, z1: z0 + bz1 + 1 };
  pial.remember(b);
  brain.vol.remember(b);
  let crumbs = false;
  const at = (o) => x0 + (o % w) + (y0 + ((o / w) | 0) % h) * nx + (z0 + ((o / wh) | 0)) * sl;
  const done = new Uint8Array(n);
  for (const o of gone) {
    const i = at(o);
    film[i] = 255;
    if (took[i] > SOLID && took[i] <= GONE) { took[i] = 255; crumbs = true; }
  }
  for (const o of gone) {
    const x = o % w, y = ((o / w) | 0) % h, z = (o / wh) | 0;
    for (const [a, c, e, s] of NEAR) {
      const j = o + s;
      if (x + a < 0 || x + a >= w || y + c < 0 || y + c >= h || z + e < 0 || z + e >= d || done[j] || is[j] === OPEN) continue;
      done[j] = 1;
      let p = 0, q = 0;
      round(j, (k) => { if (is[k] === OPEN) p++; else q++; });
      const v = Math.min(is[j] ? 120 : 255, Math.round(255 * p / (p + q)));
      const i = at(j);
      if (v > film[i]) film[i] = v;
    }
  }
  pial.markChanged(b);
  pial.upload(renderer, b);
  if (crumbs) { brain.vol.markChanged(b); brain.vol.upload(renderer, b); }
  return gone.length;
}

/** A box of cells round one or more others, `pad` cells wider. */
export function widened(pad, ...boxes) {
  const some = boxes.filter(Boolean);
  if (!some.length) return null;
  const least = (k) => Math.min(...some.map((b) => b[k])) - pad, most = (k) => Math.max(...some.map((b) => b[k])) + pad;
  return { x0: least('x0'), y0: least('y0'), z0: least('z0'), x1: most('x1'), y1: most('y1'), z1: most('z1') };
}
/** mm to cells. */
export const cellsIn = (mm) => Math.ceil(mm / VOXEL);
