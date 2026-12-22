// One stroke of a recording, part of the way through. The tool goes over the bone again along its
// recorded path, but can take from a cell no more than the stroke took in the end: what is
// shown is always on the way from the bone before the stroke to the bone after it.

import { VOXEL } from '../carve.js';

const FILL = 1; // mm between the places a moving blade is put down

/** The cells of a volume that one stroke changes, as they were and as they will be. */
class Patch {
  constructor(carve, cut) {
    this.carve = carve;
    const { nx, ny, nz, data } = carve, sl = nx * ny;
    const b = { x0: nx, y0: ny, z0: nz, x1: -1, y1: -1, z1: -1 }, runs = [];
    for (let at = 0; at + 5 <= cut.length;) {
      const i = cut[at] + cut[at + 1] * 256 + cut[at + 2] * 65536 + cut[at + 3] * 16777216, n = cut[at + 4];
      const x = i % nx, y = Math.floor(i / nx) % ny, z = Math.floor(i / sl);
      // What does not fit is for apply() in film.js to refuse, at the end of the stroke.
      if (!(n > 0) || at + 5 + n > cut.length || x < 1 || x + n > nx - 1 || y < 1 || y > ny - 2 || z < 1 || z > nz - 2) break;
      runs.push([x, y, z, at + 5, n]);
      if (x < b.x0) b.x0 = x; if (x + n - 1 > b.x1) b.x1 = x + n - 1;
      if (y < b.y0) b.y0 = y; if (y > b.y1) b.y1 = y;
      if (z < b.z0) b.z0 = z; if (z > b.z1) b.z1 = z;
      at += 5 + n;
    }
    this.box = runs.length ? b : null;
    this.fresh = null; // the part changed since the last upload
    if (!this.box) return;
    this.w = b.x1 - b.x0 + 1; this.h = b.y1 - b.y0 + 1;
    this.before = carve.copyBox(b);
    this.after = this.before.slice();
    for (const [x, y, z, from, n] of runs) {
      this.after.set(cut.subarray(from, from + n), (x - b.x0) + (y - b.y0) * this.w + (z - b.z0) * this.w * this.h);
    }
    this.data = data;
  }

  /** Take away what lies within r of the line from a to b, as CarveVolume.capsule does. */
  take(a, b, r) {
    const { box, carve } = this;
    if (!box) return;
    const { min, nx, ny } = carve, pad = r + 2 * VOXEL, lo = [], hi = [];
    const least = [box.x0, box.y0, box.z0], most = [box.x1, box.y1, box.z1], m = [min.x, min.y, min.z];
    for (let k = 0; k < 3; k++) {
      lo[k] = Math.max(least[k], Math.floor((Math.min(a[k], b[k]) - pad - m[k]) / VOXEL));
      hi[k] = Math.min(most[k], Math.ceil((Math.max(a[k], b[k]) + pad - m[k]) / VOXEL));
      if (lo[k] > hi[k]) return;
    }
    const ex = b[0] - a[0], ey = b[1] - a[1], ez = b[2] - a[2], len2 = ex * ex + ey * ey + ez * ez || 1, per = 127.5 / VOXEL;
    for (let z = lo[2]; z <= hi[2]; z++) {
      const pz = m[2] + (z + 0.5) * VOXEL - a[2];
      for (let y = lo[1]; y <= hi[1]; y++) {
        const py = m[1] + (y + 0.5) * VOXEL - a[1];
        let i = lo[0] + y * nx + z * nx * ny, o = (lo[0] - box.x0) + (y - box.y0) * this.w + (z - box.z0) * this.w * this.h;
        for (let x = lo[0]; x <= hi[0]; x++, i++, o++) {
          if (this.after[o] <= this.data[i]) continue;
          const px = m[0] + (x + 0.5) * VOXEL - a[0];
          const t = Math.max(0, Math.min(1, (px * ex + py * ey + pz * ez) / len2));
          const v = Math.min(this.after[o], 127.5 + (r - Math.hypot(px - t * ex, py - t * ey, pz - t * ez)) * per);
          if (v > this.data[i]) this.data[i] = v;
        }
      }
    }
    this.touched({ x0: lo[0], y0: lo[1], z0: lo[2], x1: hi[0], y1: hi[1], z1: hi[2] });
  }

  restore() {
    if (!this.box) return;
    this.carve.writeBox(this.box, this.before);
    this.touched(this.box);
  }

  touched(b) {
    const f = this.fresh;
    this.fresh = f ? {
      x0: Math.min(f.x0, b.x0), y0: Math.min(f.y0, b.y0), z0: Math.min(f.z0, b.z0),
      x1: Math.max(f.x1, b.x1), y1: Math.max(f.y1, b.y1), z1: Math.max(f.z1, b.z1),
    } : { ...b };
  }

  /** Show what has changed. True if anything had. */
  upload(renderer) {
    if (!this.fresh) return false;
    this.carve.markChanged(this.fresh);
    this.carve.upload(renderer, this.fresh);
    this.fresh = null;
    return true;
  }
}

const mix = (p, q, f) => p.map((v, k) => v + (q[k] - v) * f);
const apart = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);

export class Wear {
  /**
   * `step` is one of read()'s in film.js; the volumes are as they stood before it. The tool takes bone, or dura (the
   * knife), or brain with the pia on it (the aspirator); what else the stroke changed comes at its end.
   */
  constructor(step, { carve, torn, resect, pial }) {
    this.step = step;
    this.bone = new Patch(carve, step.cut);
    this.dura = new Patch(torn, step.dura);
    this.soft = step.tool === 'aspirator' ? [new Patch(resect, step.brain), new Patch(pial, step.pia)] : [];
    this.under = step.tool === 'knife' ? [this.dura] : step.tool === 'aspirator' ? this.soft : [this.bone]; // what the tool goes over
    this.all = [this.bone, this.dura, ...this.soft];
    this.rewind();
  }

  rewind() {
    this.t = -1;
    this.k = 0;       // how many places of the path have been reached
    this.opened = 0;  // and how many of the holes in the dura
    this.at = null;   // where the tool is: { a, b }
  }

  /** Go to time t within the stroke. True if anything changed. */
  to(t, renderer) {
    const { path, open } = this.step.how, { r } = this.step;
    if (t < this.t) { for (const p of this.all) p.restore(); this.rewind(); }
    this.t = t;
    while (this.k < path.length && path[this.k].t <= t) this.cut(path[this.k++], r);
    const last = path[this.k - 1], next = path[this.k];
    if (last && next && next.on) {
      const f = (t - last.t) / (next.t - last.t);
      this.cut({ a: mix(last.a, next.a, f), b: next.b && mix(last.b, next.b, f), on: true }, r);
    }
    while (this.opened < open.length && open[this.opened].t <= t) { const h = open[this.opened++]; this.dura.take(h.a, h.b, h.r); }
    return this.all.map((p) => p.upload(renderer)).some(Boolean);
  }

  /** Cut from where the tool is to p, or only at p if it was put down there. */
  cut(p, r) {
    const was = p.on ? this.at : null;
    const take = (a, b) => { for (const u of this.under) u.take(a, b, r); };
    if (!p.b) {
      take(was ? was.a : p.a, p.a);
    } else if (!was) {
      take(p.a, p.b);
    } else {
      const n = Math.min(50, Math.max(1, Math.ceil(Math.max(apart(was.a, p.a), apart(was.b, p.b)) / FILL)));
      for (let k = 1; k <= n; k++) take(mix(was.a, p.a, k / n), mix(was.b, p.b, k / n));
    }
    this.at = { a: p.a, b: p.b };
  }
}
