import { VOXEL } from './carve.js';

// Clearing up after the dural knife, and after the burr where it has gone through dura with no bone on it.
//
// The knife opens dura along the cuts and under the flaps they make (knifeReflect in main.js). That can leave a piece
// that is cut off all the way round, by cuts, by the edges of openings already there, or by both. Here the dura round the
// openings is joined up again, and any piece that no longer reaches the rest of it goes, whatever its size. Away from the
// openings the triangles of its mesh do for that. Beside them each is gone over as points close together, and points near
// one another hold together.

const STEP = 0.55;   // mm between the points
const LINK = 0.8;    // mm: points this near one another hold together. Less than the width of the knife's cut
const REACH = 1.1;   // mm round a point that goes
const PAD = 3;       // mm of dura looked at round the openings
const AROUND = 10;  // mm
const TOUCH = 1.4;   // mm from an opening within which a piece counts as cut
const BLOCK = 3;     // cells to a side of the blocks that tell what lies beside an opening
const OPEN = 0.5;
const FRAYED = 0.3;  // how far open dura may be and still hold. The knife's cut is little wider than a cell: between two cells it is not open all the way

/**
 * Take away dura that hangs on nothing. `torn` must have an operation begun, if it is to be undone.
 * @param meshes the parts of the dura, each a MeshBVH
 * @param around a box of cells of `torn`: look only within AROUND of it. A piece that runs on past that is left
 * @returns mm2 of dura that went (one face), roughly
 */
export function clearDura(renderer, torn, meshes, around = null) {
  if (!torn.active || torn.bounds.isEmpty()) return 0;
  const { min, max } = torn.bounds;
  const lo = [min.x - PAD, min.y - PAD, min.z - PAD], hi = [max.x + PAD, max.y + PAD, max.z + PAD];
  if (around) {
    ['x', 'y', 'z'].forEach((k, i) => {
      lo[i] = Math.max(lo[i], torn.min[k] + around[`${k}0`] * VOXEL - AROUND);
      hi[i] = Math.min(hi[i], torn.min[k] + (around[`${k}1`] + 1) * VOXEL + AROUND);
    });
  }
  const near = beside(torn), gone = [];
  let area = 0;
  for (const bvh of meshes) area += cutOff(bvh, lo, hi, torn, near, gone);
  if (gone.length) open(renderer, torn, gone);
  return area;
}

/** Says of a box in viewer space whether it comes within a block of anything open. */
function beside(torn) {
  const b = torn.boundsBox(), { nx, ny, data } = torn, at = (v) => Math.floor(v / BLOCK);
  const x0 = at(b.x0) - 1, y0 = at(b.y0) - 1, z0 = at(b.z0) - 1, w = at(b.x1) + 2 - x0, h = at(b.y1) + 2 - y0, d = at(b.z1) + 2 - z0;
  const mark = new Uint8Array(w * h * d);
  for (let z = b.z0; z <= b.z1; z++) {
    for (let y = b.y0; y <= b.y1; y++) {
      const row = (y + z * ny) * nx;
      for (let x = b.x0; x <= b.x1; x++) {
        if (!data[row + x]) continue;
        const o = at(x) - x0 + w * (at(y) - y0 + h * (at(z) - z0));
        if (mark[o] !== 1) for (let c = -1; c <= 1; c++) for (let e = -1; e <= 1; e++) for (let a = -1; a <= 1; a++) { const k = o + a + w * (e + h * c); if (mark[k] !== 1) mark[k] = a || e || c ? 2 : 1; }
      }
    }
  }
  const block = (v, m, o, n) => Math.min(n, Math.max(-1, at((v - m) / VOXEL) - o));
  return (ax, ay, az, bx, by, bz) => {
    const i1 = block(bx, torn.min.x, x0, w), j1 = block(by, torn.min.y, y0, h), k1 = block(bz, torn.min.z, z0, d);
    for (let k = Math.max(0, block(az, torn.min.z, z0, d)); k <= Math.min(d - 1, k1); k++) {
      for (let j = Math.max(0, block(ay, torn.min.y, y0, h)); j <= Math.min(h - 1, j1); j++) {
        for (let i = Math.max(0, block(ax, torn.min.x, x0, w)); i <= Math.min(w - 1, i1); i++) if (mark[i + w * (j + h * k)]) return true;
      }
    }
    return false;
  };
}

/** Send the pieces of one part of the dura that hold on to nothing to `gone`, as points over them. Returns how much of one face that is, mm2. */
function cutOff(bvh, lo, hi, torn, near, gone) {
  const { pos, idx } = bvh;
  const xyz = [], size = [];            // the points, and the area each stands for: negative where it is too far open to hold
  const corner = new Map(), far = [];   // points of the corners of the triangles away from any opening, and those triangles
  const add = (x, y, z, a) => { xyz.push(x, y, z); size.push(a); return size.length - 1; };
  const vertex = (v, a) => {
    let i = corner.get(v);
    if (i === undefined) corner.set(v, i = add(pos[3 * v], pos[3 * v + 1], pos[3 * v + 2], 0));
    size[i] += a;
    return i;
  };
  /** Call f(x, y, z, area) for points over a triangle. */
  const over = (t, f) => {
    const a = 3 * idx[3 * t], b = 3 * idx[3 * t + 1], c = 3 * idx[3 * t + 2];
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2];
    const vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const n = Math.max(1, Math.ceil(Math.max(Math.hypot(ux, uy, uz), Math.hypot(vx, vy, vz), Math.hypot(ux - vx, uy - vy, uz - vz)) / STEP));
    const each = Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) / ((n + 1) * (n + 2));
    for (let i = 0; i <= n; i++) for (let j = 0; j <= n - i; j++) f(pos[a] + (ux * i + vx * j) / n, pos[a + 1] + (uy * i + vy * j) / n, pos[a + 2] + (uz * i + vz * j) / n, each);
  };
  bvh.inBox([...lo, ...hi], (t) => {
    const a = idx[3 * t], b = idx[3 * t + 1], c = idx[3 * t + 2];
    const least = (k) => Math.min(pos[3 * a + k], pos[3 * b + k], pos[3 * c + k]), most = (k) => Math.max(pos[3 * a + k], pos[3 * b + k], pos[3 * c + k]);
    if (near(least(0), least(1), least(2), most(0), most(1), most(2))) {
      over(t, (x, y, z, each) => { const v = torn.sample(x, y, z); if (v <= OPEN) add(x, y, z, v > FRAYED ? -each : each); });
    } else {
      let twice = 0;
      over(t, (x, y, z, each) => { twice += each; });
      far.push(t, vertex(a, twice / 3), vertex(b, twice / 3), vertex(c, twice / 3));
    }
  });
  const n = size.length;
  if (!n) return 0;

  const up = new Int32Array(n);
  for (let i = 0; i < n; i++) up[i] = i;
  const find = (i) => { while (up[i] !== i) i = up[i] = up[up[i]]; return i; };
  const join = (i, j) => { const a = find(i), b = find(j); if (a !== b) up[a] = b; };
  for (let k = 0; k < far.length; k += 4) { join(far[k + 1], far[k + 2]); join(far[k + 1], far[k + 3]); }
  // Points by the cube they are in, in a chain for each.
  const cube = (i, k) => Math.floor((xyz[3 * i + k] - from[k]) / LINK), from = [Infinity, Infinity, Infinity], to = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < 3 * n; i++) { from[i % 3] = Math.min(from[i % 3], xyz[i]); to[i % 3] = Math.max(to[i % 3], xyz[i]); }
  const nx = Math.floor((to[0] - from[0]) / LINK) + 1, ny = Math.floor((to[1] - from[1]) / LINK) + 1, nz = Math.floor((to[2] - from[2]) / LINK) + 1;
  const head = new Int32Array(nx * ny * nz).fill(-1), next = new Int32Array(n);
  /** Call f(j) for the points so far in their chains within LINK of point i. */
  const round = (i, f) => {
    const x = xyz[3 * i], y = xyz[3 * i + 1], z = xyz[3 * i + 2], cx = cube(i, 0), cy = cube(i, 1), cz = cube(i, 2);
    for (let c = Math.max(0, cz - 1); c <= Math.min(nz - 1, cz + 1); c++) {
      for (let b = Math.max(0, cy - 1); b <= Math.min(ny - 1, cy + 1); b++) {
        for (let a = Math.max(0, cx - 1); a <= Math.min(nx - 1, cx + 1); a++) {
          for (let j = head[a + nx * (b + ny * c)]; j >= 0; j = next[j]) {
            if ((xyz[3 * j] - x) ** 2 + (xyz[3 * j + 1] - y) ** 2 + (xyz[3 * j + 2] - z) ** 2 <= LINK * LINK) f(j);
          }
        }
      }
    }
  };
  for (let i = 0; i < n; i++) {
    if (size[i] < 0) continue;
    round(i, (j) => join(i, j));
    const c = cube(i, 0) + nx * (cube(i, 1) + ny * cube(i, 2));
    next[i] = head[c];
    head[c] = i;
  }

  // What runs on past the box looked at is the rest of the dura.
  const held = new Uint8Array(n), cut = new Uint8Array(n), count = new Int32Array(n);
  let any = false, largest = -1;
  for (let i = 0; i < n; i++) {
    if (size[i] < 0) continue;
    const x = xyz[3 * i], y = xyz[3 * i + 1], z = xyz[3 * i + 2], r = find(i);
    if (x < lo[0] + 1 || y < lo[1] + 1 || z < lo[2] + 1 || x > hi[0] - 1 || y > hi[1] - 1 || z > hi[2] - 1) any = held[r] = 1;
    count[r]++;
    if (largest < 0 || count[r] > count[largest]) largest = r;
    if (!cut[r]) cut[r] = touches(torn, x, y, z);
  }
  if (!any && largest >= 0) held[largest] = 1; // a part that lies in the box as a whole: its largest piece is the rest of it
  const loose = (i) => { const r = find(i); return cut[r] && !held[r]; };
  let area = 0;
  for (let i = 0; i < n; i++) {
    if (size[i] >= 0) {
      if (loose(i)) { gone.push(xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]); area += size[i]; }
      continue;
    }
    // The frayed edge of what goes goes with it, and so do specks that are nothing but edge.
    let by = false;
    round(i, (j) => { if (!by && !loose(j)) by = true; });
    if (!by) gone.push(xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]);
  }
  for (let k = 0; k < far.length; k += 4) if (loose(far[k + 1])) over(far[k], (x, y, z) => gone.push(x, y, z));
  return area / 2;
}

/** Whether there is an opening right beside a point. */
function touches(torn, x, y, z) {
  const t = TOUCH, s = (a, b, c) => torn.sample(x + a, y + b, z + c) > OPEN;
  return s(t, 0, 0) || s(-t, 0, 0) || s(0, t, 0) || s(0, -t, 0) || s(0, 0, t) || s(0, 0, -t) ? 1 : 0;
}

/** Open the dura round these points. */
function open(renderer, torn, at) {
  const b = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  for (let i = 0; i < at.length; i += 3) for (let k = 0; k < 3; k++) { b[k] = Math.min(b[k], at[i + k]); b[k + 3] = Math.max(b[k + 3], at[i + k]); }
  const box = torn.indexBox(b[0] - REACH, b[1] - REACH, b[2] - REACH, b[3] + REACH, b[4] + REACH, b[5] + REACH);
  if (!box) return;
  const w = box.x1 - box.x0 + 1, h = box.y1 - box.y0 + 1, d = box.z1 - box.z0 + 1, mark = new Uint8Array(w * h * d);
  const lo = [torn.min.x + (box.x0 + 0.5) * VOXEL, torn.min.y + (box.y0 + 0.5) * VOXEL, torn.min.z + (box.z0 + 0.5) * VOXEL];
  const from = (v, k) => Math.max(0, Math.ceil((v - REACH - lo[k]) / VOXEL)), to = (v, k, n) => Math.min(n - 1, Math.floor((v + REACH - lo[k]) / VOXEL));
  for (let i = 0; i < at.length; i += 3) {
    const [x, y, z] = [at[i], at[i + 1], at[i + 2]];
    for (let c = from(z, 2); c <= to(z, 2, d); c++) {
      for (let e = from(y, 1); e <= to(y, 1, h); e++) {
        for (let a = from(x, 0); a <= to(x, 0, w); a++) {
          if ((lo[0] + a * VOXEL - x) ** 2 + (lo[1] + e * VOXEL - y) ** 2 + (lo[2] + c * VOXEL - z) ** 2 <= REACH * REACH) mark[a + w * (e + h * c)] = 1;
        }
      }
    }
  }
  torn.paint(renderer, box, (x, y, z) => (mark[Math.round((x - lo[0]) / VOXEL) + w * (Math.round((y - lo[1]) / VOXEL) + h * Math.round((z - lo[2]) / VOXEL))] ? 255 : 0));
}
