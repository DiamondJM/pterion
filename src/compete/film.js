// A run as it can be played back: for each stroke, the cells of the bone grid it changed and
// where the surgeon was looking from. It is bone, not pictures, so a run of a hundred strokes is
// small, whoever watches can turn the head, and nothing can be shown that is not this head.
// Dura that was opened is kept the same way.
//
// A stroke's cells are runs along x: the first cell's number (4 bytes, low first), how many
// there are (1 byte), and their new values.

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

/** The strokes of a stored run, checked against this atlas's grid. */
export function read(evidence, carve) {
  const f = evidence && evidence.film;
  if (!f || !Array.isArray(f.steps) || !f.steps.length) throw new Error('this run was not recorded');
  if (!f.grid || String(f.grid.size) !== String([carve.nx, carve.ny, carve.nz]) || !Array.isArray(f.grid.min)
    || !f.grid.min.every((v, i) => Math.abs(v - carve.min.getComponent(i)) < 1e-3)) throw new Error('it was recorded on another version of the atlas');
  const strokes = (Array.isArray(evidence.events) ? evidence.events : []).filter((e) => e && e.type === 'stroke' && Array.isArray(e.contacts));
  const steps = f.steps.slice(0, 5000).map((s) => ({
    t: Math.max(0, Number(s.t) || 0), n: Number(s.n) || 0, cut: decode(String(s.cut || '')), dura: decode(String(s.dura || '')),
    layers: Array.isArray(s.layers) ? s.layers : null,
    view: Array.isArray(s.view) && s.view.length === 9 && s.view.every((v) => Number.isFinite(v) && Math.abs(v) < 5000) ? s.view : null,
  }));
  return { steps, strokes };
}
