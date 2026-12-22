// A run as it can be played back: for each stroke, the cells of the bone grid it changed, and
// how the tool and the camera moved. It is bone, not pictures, so a run of a hundred strokes is
// small, whoever watches can turn the head, and nothing can be shown that is not this head.
// Dura that was opened, brain that was taken and pia that was opened are kept the same way. Of a vessel that was coagulated only the place is kept:
// what goes with it follows from that (src/bipolar.js).
//
// A stroke's cells are runs along x: the first cell's number (4 bytes, low first), how many
// there are (1 byte), and their new values.
//
// Beside that goes how it was done, so that it can be played at the speed it was made: where the
// tool was and when (Recorder), and what the camera, the layers and the health bar did in between.
// The cells are what counts. The movement only says in which order they go, so a recording whose
// movement is wrong still ends every stroke with exactly the bone that was scored. Times are ms since the run began. Lengths are kept in
// hundredths of a mm, and each row as its difference from the one before, which packs small.

import { base64 } from './store.js';

/** The cells changed by `op` (an undo record of CarveVolume, which holds them as they were). */
export function encode(carve, op) {
  if (!op || !op.box) return '';
  const { box: b, data: before } = op, { nx, ny, data } = carve, out = [];
  const w = b.x1 - b.x0 + 1;
  let o = 0;
  for (let z = b.z0; z <= b.z1; z++) {
    for (let y = b.y0; y <= b.y1; y++, o += w) {
      const row = b.x0 + y * nx + z * nx * ny;
      for (let x = 0; x < w; x++) {
        if (data[row + x] === before[o + x]) continue;
        const first = x;
        while (x < w && x - first < 255 && data[row + x] !== before[o + x]) x++;
        const i = row + first;
        out.push(i & 255, (i >> 8) & 255, (i >> 16) & 255, i >>> 24, x - first);
        for (let k = first; k < x; k++) out.push(data[row + k]);
        x--;
      }
    }
  }
  return base64(Uint8Array.from(out));
}

export function decode(cut) {
  const s = atob(cut), out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}

/** Write strokes (from decode) into the volume and show them. They come from other people: nothing is taken on trust. */
export function apply(carve, renderer, strokes) {
  const { nx, ny, nz, data } = carve;
  const b = { x0: nx, y0: ny, z0: nz, x1: -1, y1: -1, z1: -1 };
  for (const s of strokes) {
    for (let at = 0; at < s.length;) {
      const i = s[at] + s[at + 1] * 256 + s[at + 2] * 65536 + s[at + 3] * 16777216, n = s[at + 4];
      const x = i % nx, y = Math.floor(i / nx) % ny, z = Math.floor(i / (nx * ny));
      at += 5;
      if (!(n > 0) || at + n > s.length || x < 1 || x + n > nx - 1 || y < 1 || y > ny - 2 || z < 1 || z > nz - 2) throw new Error('the recording is damaged');
      for (let k = 0; k < n; k++) data[i + k] = s[at + k];
      at += n;
      if (x < b.x0) b.x0 = x; if (x + n - 1 > b.x1) b.x1 = x + n - 1;
      if (y < b.y0) b.y0 = y; if (y > b.y1) b.y1 = y;
      if (z < b.z0) b.z0 = z; if (z > b.z1) b.z1 = z;
    }
  }
  if (b.x1 < 0) return;
  carve.markChanged(b);
  carve.upload(renderer, b);
}

// ---------------------------------------------------------------- how it was done

const MM = 100, UP = 10000;  // whole numbers kept per mm, and per unit of the camera's up direction
const CAM = 10, BURR = 5, BLADE = 8, HOLE = 8; // numbers in a row: see Recorder
const CAM_MS = 50;           // the camera is looked at no more often than this
const TOOL_MS = 33;          // nor the tool, unless it is moving fast
const STILL = 0.05;          // mm a tool may drift and count as held still

const pack = (rows) => {
  const out = [];
  let last = null;
  for (const row of rows) { for (let k = 0; k < row.length; k++) out.push(last ? row[k] - last[k] : row[k]); last = row; }
  return out;
};
/** Rows of `width` numbers as pack() was given them, or null if that is not what this is. */
function unpack(flat, width, most = 200000) {
  if (!Array.isArray(flat) || flat.length % width || flat.length > most * width) return null;
  const rows = [];
  let last = null;
  for (let i = 0; i < flat.length; i += width) {
    const row = flat.slice(i, i + width);
    for (let k = 0; k < width; k++) {
      if (!Number.isInteger(row[k])) return null;
      if (last) row[k] += last[k];
      if (Math.abs(row[k]) > 1e8) return null;
    }
    if (last && row[0] < last[0]) return null; // time only goes forward
    rows.push(last = row);
  }
  return rows;
}
const mm = (v) => Math.round(v * MM);

/** Keeps the movement of a run as it is made. Every `t` is ms since the run began. */
export class Recorder {
  constructor() {
    this.cam = [];     // [t, position, up, target]
    this.layers = [];  // [t, names shown]
    this.health = [];  // [t, the health that harm has left; what time drains is not in it]
    this.now = null;   // the stroke under way: { from, tool, r, path, spare, open }
  }

  /** Where the camera is and which layers show. Cheap when nothing has changed; `force` to have it on record at this moment. */
  look(t, camera, target, shown, force = false) {
    t = Math.round(t);
    const was = this.layers[this.layers.length - 1];
    if (!was || was[1].join() !== shown.join()) this.layers.push([t, shown]);
    const last = this.cam[this.cam.length - 1];
    if (last && (force ? t <= last[0] : t - last[0] < CAM_MS)) return;
    const row = [t, ...camera.position.toArray().map(mm), ...camera.up.toArray().map((v) => Math.round(v * UP)), ...target.toArray().map(mm)];
    if (last && row.every((v, k) => k === 0 || Math.abs(v - last[k]) < 8)) return;
    this.cam.push(row);
  }

  /**
   * The tool is cutting: the burr at `a`, or the craniotome's blade from `a` to `b`. `on` says
   * that it cut its way here from where it was last, rather than being put down here.
   */
  tool(t, tool, r, a, b, on) {
    t = Math.round(t);
    const s = this.stroke(t, tool, r);
    const row = [t, ...a.toArray().map(mm), ...(b ? b.toArray().map(mm) : []), on && s.path.length ? 1 : 0];
    const last = s.path[s.path.length - 1];
    if (!last || !row[row.length - 1]) { this.settle(); s.path.push(row); return; }
    const gone = Math.hypot(row[1] - last[1], row[2] - last[2], row[3] - last[3]) / MM;
    if (gone < STILL) { s.spare = row; return; }
    // After it has been held still, the move starts now and not when it was last seen to move.
    if (s.spare && t - last[0] > 3 * TOOL_MS) { const held = s.spare[0]; this.settle(); if (held >= t) return; }
    if (t - s.path[s.path.length - 1][0] >= TOOL_MS || gone >= r / 2) { s.path.push(row); s.spare = null; } else s.spare = row;
  }
  settle() {
    const s = this.now;
    if (s.spare) s.path.push(s.spare);
    s.spare = null;
  }
  stroke(t, tool, r) {
    return this.now || (this.now = { from: t, tool, r, path: [], spare: null, open: [] });
  }

  /** The dura gave way between `from` and `to`, `r` wide. */
  dura(t, from, to, r) {
    if (this.now) this.now.open.push([Math.round(t), ...from.toArray().map(mm), ...to.toArray().map(mm), mm(r)]);
  }

  hurt(t, health) { this.health.push([Math.round(t), Math.round(health * 10) / 10]); }

  /** The stroke is over: what goes into its step. */
  end(t) {
    const s = this.now;
    if (!s) return {};
    this.settle();
    this.now = null;
    return { from: s.from, to: Math.round(t), tool: s.tool, r: s.r, path: pack(s.path), ...(s.open.length ? { open: pack(s.open) } : {}) };
  }

  out() { return { cam: pack(this.cam), layers: this.layers, health: this.health }; }
}

/** The same evidence without the movement, for a run too long to send with it. */
export const still = (evidence) => ({
  ...evidence,
  film: { grid: evidence.film.grid, steps: evidence.film.steps.map(({ from, to, tool, r, path, open, ...step }) => step) },
});

const point = (row, k) => [row[k] / MM, row[k + 1] / MM, row[k + 2] / MM];

/** How a stroke was made, or null if the step does not say. */
function movement(s) {
  const blade = s.tool === 'craniotome' || s.tool === 'knife';
  if (!(blade || s.tool === 'burr' || s.tool === 'bipolar' || s.tool === 'aspirator') || !(s.r > 0 && s.r <= 20) || !Number.isInteger(s.from) || !Number.isInteger(s.to) || s.to < s.from || s.from < 0) return null;
  const path = unpack(s.path, blade ? BLADE : BURR), open = s.open ? unpack(s.open, HOLE) : [];
  if (!path || !path.length || !open) return null;
  return {
    path: path.map((p) => ({ t: p[0], a: point(p, 1), b: blade ? point(p, 4) : null, on: p[p.length - 1] === 1 })),
    open: open.map((p) => ({ t: p[0], a: point(p, 1), b: point(p, 4), r: Math.min(20, Math.abs(p[7] / MM)) })),
  };
}

const LEAP = 400; // ms for a camera move that was recorded as a jump

/** What the camera did: [{ t, glide, pos, up, target }], each reached at `t` after moving for `glide` ms. */
function cameraOf(flat) {
  const rows = unpack(flat, CAM) || [];
  return rows.map((r, k) => {
    const was = rows[k - 1], dt = was ? r[0] - was[0] : 0;
    // Two looks close together are one movement. After a pause, it began just before it was seen.
    const far = !!was && Math.hypot(r[1] - was[1], r[2] - was[2], r[3] - was[3]) / MM > 25;
    return { t: r[0], glide: dt <= 4 * CAM_MS ? dt : Math.min(dt, far ? LEAP : 2 * CAM_MS), pos: point(r, 1), up: [r[4] / UP, r[5] / UP, r[6] / UP], target: point(r, 7) };
  });
}

/** The strokes of a stored run, checked against this atlas's grid. */
export function read(evidence, carve) {
  const f = evidence && evidence.film;
  if (!f || !Array.isArray(f.steps) || !f.steps.length) throw new Error('this run was not recorded');
  if (!f.grid || String(f.grid.size) !== String([carve.nx, carve.ny, carve.nz]) || !Array.isArray(f.grid.min)
    || !f.grid.min.every((v, i) => Math.abs(v - carve.min.getComponent(i)) < 1e-3)) throw new Error('it was recorded on another version of the atlas');
  const strokes = (Array.isArray(evidence.events) ? evidence.events : []).filter((e) => e && e.type === 'stroke' && Array.isArray(e.contacts));
  let end = 0;
  const steps = f.steps.slice(0, 5000).map((s) => {
    const how = movement(s), t = Math.max(0, Number(s.t) || 0) * 1000;
    const from = Math.max(end, how ? s.from : t), to = Math.max(from, how ? s.to : t);
    end = to;
    return { n: Number(s.n) || 0, from, to, cut: decode(String(s.cut || '')), dura: decode(String(s.dura || '')), brain: decode(String(s.brain || '')), pia: decode(String(s.pia || '')), closed: Array.isArray(s.closed) ? s.closed : [], how, tool: how && s.tool, r: how && s.r };
  });
  const live = f.live && typeof f.live === 'object' ? f.live : {};
  const track = (rows, ok) => (Array.isArray(rows) ? rows.filter((r) => Array.isArray(r) && Number.isFinite(r[0]) && ok(r[1])).sort((a, b) => a[0] - b[0]) : []);
  return {
    steps, strokes, cam: cameraOf(live.cam), layers: track(live.layers, Array.isArray),
    health: track(live.health, (v) => v >= 0 && v <= 100),
  };
}
