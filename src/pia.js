import { VOXEL } from './carve.js';

// Smoothing the edge of an opening in the pia, once a tool has made one.
//
// Where brain has been taken from under it, pia stays until it is opened (`pial` in main.js), and what a round tip
// leaves of it is moth-eaten: shreds, islands, a ragged edge. So where the pia has just been opened, the film round that
// opening is looked at cell by cell, and this is opened as well:
//   - shreds and spikes narrower than twice NECK beside it;
//   - at its edge, cells with more opening round them than pia, so that the edge runs smoothly;
//   - scraps it has cut off, held to nothing, of SCRAP cells at most.
// It never opens pia of itself: with no new opening there is nothing to do, however much brain is taken from under the pia,
// and but for the scraps it goes no further than REACH from what the tool opened. Nothing that is gone comes back.
// Crumbs of brain a fraction of a cell thick that cling to such pia go with it.

const REACH = 2;      // cells (1.6 mm)
const NECK = 1;       // cells
const SCRAP = 40;     // cells (about 25 mm2, less than a 6 mm tip opens)
const PASSES = 3;     // of smoothing the edge
const PAD = 12;       // cells looked at round what was opened
const SOLID = 64;     // brain: a cell with less than this taken stands (CUT in braingrid.js)
const GONE = 127;
const OPEN = 1, BARE = 2, BACKED = 3; // what the film is in a cell: opened, standing alone, on brain that is there

/**
 * Tidy the pia round what has just been opened of it. Both volumes must have an operation begun, if it is to be undone. What
 * runs on past the box looked at is taken to hold there. Returns the number of cells opened.
 * @param brain the BrainGrid; its volume is what has been taken of the brain
 * @param pial the volume of opened pia, on the same grid
 * @param fresh what was opened: balls { x, y, z, r } in mm, and lists of cells { cells, box }
 * @param own whether a part is a gyrus: where two of them meet, there is pia between them
 */
export function tidyPia(renderer, brain, pial, fresh, own) {
  const { nx, ny, nz, min, data: took } = brain.vol, sl = nx * ny, film = pial.data, owner = brain.owner;
  const cell = (v, o) => Math.floor((v - o) / VOXEL);
  const box = widened(PAD, ...fresh.map((f) => f.box || { x0: cell(f.x - f.r, min.x), y0: cell(f.y - f.r, min.y), z0: cell(f.z - f.r, min.z),
    x1: cell(f.x + f.r, min.x), y1: cell(f.y + f.r, min.y), z1: cell(f.z + f.r, min.z) }));
  if (!box) return 0;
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

  // What the tool itself opened, and the bare film within reach of that: nothing else is touched.
  const made = new Uint8Array(n);
  for (const f of fresh) {
    if (f.cells) {
      for (const i of f.cells) made[(i % nx) - x0 + ((((i / nx) | 0) % ny) - y0) * w + (((i / sl) | 0) - z0) * wh] = 1;
      continue;
    }
    const cx = (f.x - min.x) / VOXEL - 0.5 - x0, cy = (f.y - min.y) / VOXEL - 0.5 - y0, cz = (f.z - min.z) / VOXEL - 0.5 - z0, r = f.r / VOXEL + 0.5;
    for (let z = Math.max(0, Math.ceil(cz - r)); z <= Math.min(d - 1, cz + r); z++) {
      for (let y = Math.max(0, Math.ceil(cy - r)); y <= Math.min(h - 1, cy + r); y++) {
        for (let x = Math.max(0, Math.ceil(cx - r)); x <= Math.min(w - 1, cx + r); x++) {
          if ((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2 <= r * r) made[x + y * w + z * wh] = 1;
        }
      }
    }
  }
  const zone = spread(open.filter((o) => made[o]), REACH, (j) => is[j] === BARE);

  // Bare film further than NECK from any opening is the body of it, and is kept with what lies within NECK of it.
  // So a neck, a spike or a shred too narrow to have a body goes.
  const near = spread(open, NECK, (j) => is[j] === BARE);
  const keep = spread(bare.filter((o) => !near[o]), NECK, (j) => is[j] === BARE);
  const gone = [];
  // Right beside brain that stands, a cell's width stays: the edge is drawn back to the brain and no further.
  for (const o of bare) {
    if (!zone[o] || keep[o] || rim(o)) continue;
    let by = false;
    round(o, (j) => { if (is[j] === BACKED) by = true; });
    if (!by) gone.push(o);
  }
  for (const o of gone) is[o] = OPEN;
  for (let pass = 0; pass < PASSES; pass++) {
    const more = [];
    for (const o of bare) {
      if (!zone[o] || is[o] !== BARE || rim(o)) continue;
      let a = 0, b = 0;
      round(o, (j) => { if (is[j] === OPEN) a++; else b++; });
      if (a > b) more.push(o);
    }
    if (!more.length) break;
    for (const o of more) { is[o] = OPEN; gone.push(o); }
  }
  // Scraps: small pieces beside the new opening that hang on nothing at all.
  const seen = new Uint8Array(n);
  for (const first of bare) {
    if (!zone[first] || is[first] !== BARE || seen[first]) continue;
    const one = [first];
    let held = false;
    seen[first] = 1;
    for (let k = 0; k < one.length; k++) {
      if (rim(one[k])) held = true;
      round(one[k], (j) => { if (is[j] === BACKED) held = true; else if (is[j] === BARE && !seen[j]) { seen[j] = 1; one.push(j); } });
    }
    if (!held && one.length <= SCRAP) for (const o of one) { is[o] = OPEN; gone.push(o); }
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

/**
 * The pia that a crumb of brain cut loose carries off with it: only film that hangs on nothing else. Where the film runs
 * on past the crumb it stays, and the crumb comes off it. Returns the cells of it.
 * @param piece { cells, box }, as from BrainGrid.freePieces; the others as for tidyPia
 */
export function bornePia(brain, pial, piece, own) {
  const { nx, ny } = brain.vol, sl = nx * ny, film = pial.data, owner = brain.owner, { x0, y0, z0, x1, y1, z1 } = piece.box;
  for (let z = z0 - 2; z <= z1 + 2; z++) for (let y = y0 - 2; y <= y1 + 2; y++) brain.column(y + z * ny);
  const gyrus = brain.gyri ||= new Uint8Array([0, ...brain.parts.map((p) => (own(p) ? 1 : 0))]);
  const STEP = [1, -1, nx, -nx, sl, -sl];
  const isFilm = (i) => {
    const a = owner[i];
    if (!a || film[i] > GONE) return false;
    for (const s of STEP) { const b = owner[i + s]; if (b !== a && (!b || (gyrus[a] && gyrus[b]))) return true; }
    return false;
  };
  const mine = new Set(piece.cells), seen = new Set(), out = [];
  for (const first of piece.cells) {
    if (seen.has(first) || !isFilm(first)) continue;
    const one = [first];
    let held = false;
    seen.add(first);
    for (let k = 0; k < one.length; k++) {
      for (let c = -1; c <= 1; c++) for (let b = -1; b <= 1; b++) for (let a = -1; a <= 1; a++) {
        const j = one[k] + a + b * nx + c * sl;
        if (seen.has(j) || !isFilm(j)) continue;
        if (!mine.has(j)) { held = true; continue; }
        seen.add(j);
        one.push(j);
      }
    }
    if (!held) out.push(...one);
  }
  return out;
}

/** A box of cells round one or more others, `pad` cells wider. */
function widened(pad, ...boxes) {
  const some = boxes.filter(Boolean);
  if (!some.length) return null;
  const least = (k) => Math.min(...some.map((b) => b[k])) - pad, most = (k) => Math.max(...some.map((b) => b[k])) + pad;
  return { x0: least('x0'), y0: least('y0'), z0: least('z0'), x1: most('x1'), y1: most('y1'), z1: most('z1') };
}
