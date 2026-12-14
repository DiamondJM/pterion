// A small bounding-volume hierarchy over one indexed triangle mesh.
//
// It answers a single question quickly: does a ray meet this mesh before a given distance?
// The bone tools ask it of the brain and dura on every pointer move, to decide whether soft
// tissue is in the way of the bone under the cursor. three.js's own ray test walks every
// triangle of a mesh, which is too slow for that on a million triangles.

const LEAF = 6; // triangles per leaf

export class MeshBVH {
  /** @param {Float32Array} pos xyz per vertex  @param {Uint16Array|Uint32Array} idx three per triangle */
  constructor(pos, idx) {
    const n = idx.length / 3;
    this.pos = pos;
    this.idx = idx;
    const tri = this.tri = new Uint32Array(n);
    const cen = new Float32Array(n * 3);
    for (let t = 0; t < n; t++) {
      tri[t] = t;
      const a = idx[3 * t] * 3, b = idx[3 * t + 1] * 3, c = idx[3 * t + 2] * 3;
      cen[3 * t] = (pos[a] + pos[b] + pos[c]) / 3;
      cen[3 * t + 1] = (pos[a + 1] + pos[b + 1] + pos[c + 1]) / 3;
      cen[3 * t + 2] = (pos[a + 2] + pos[b + 2] + pos[c + 2]) / 3;
    }
    const cap = Math.max(1, 2 * n);
    const box = this.box = new Float32Array(cap * 6);
    const first = this.first = new Int32Array(cap); // leaf: offset into tri; inner: left child (right is +1)
    const count = this.count = new Int32Array(cap); // leaf: triangles; inner: 0
    let nodes = 1;
    const stack = [0, 0, n];
    while (stack.length) {
      const end = stack.pop(), start = stack.pop(), node = stack.pop();
      let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
      let cx0 = Infinity, cy0 = Infinity, cz0 = Infinity, cx1 = -Infinity, cy1 = -Infinity, cz1 = -Infinity;
      for (let i = start; i < end; i++) {
        const t = tri[i];
        for (let k = 0; k < 3; k++) {
          const v = idx[3 * t + k] * 3, x = pos[v], y = pos[v + 1], z = pos[v + 2];
          if (x < x0) x0 = x; if (x > x1) x1 = x;
          if (y < y0) y0 = y; if (y > y1) y1 = y;
          if (z < z0) z0 = z; if (z > z1) z1 = z;
        }
        const x = cen[3 * t], y = cen[3 * t + 1], z = cen[3 * t + 2];
        if (x < cx0) cx0 = x; if (x > cx1) cx1 = x;
        if (y < cy0) cy0 = y; if (y > cy1) cy1 = y;
        if (z < cz0) cz0 = z; if (z > cz1) cz1 = z;
      }
      box.set([x0, y0, z0, x1, y1, z1], node * 6);
      if (end - start <= LEAF) { first[node] = start; count[node] = end - start; continue; }
      // Split the longest side of the box of centroids at its middle.
      const ex = cx1 - cx0, ey = cy1 - cy0, ez = cz1 - cz0;
      const axis = ex >= ey && ex >= ez ? 0 : ey >= ez ? 1 : 2;
      const split = axis === 0 ? (cx0 + cx1) / 2 : axis === 1 ? (cy0 + cy1) / 2 : (cz0 + cz1) / 2;
      let i = start, j = end - 1;
      while (i <= j) {
        if (cen[3 * tri[i] + axis] < split) i++;
        else { const s = tri[i]; tri[i] = tri[j]; tri[j] = s; j--; }
      }
      if (i === start || i === end) i = (start + end) >> 1; // all centroids together: just halve
      const left = nodes;
      nodes += 2;
      first[node] = left;
      count[node] = 0;
      stack.push(left, start, i, left + 1, i, end);
    }
  }

  /**
   * True if the ray from (ox, oy, oz) along the unit direction (dx, dy, dz) meets the mesh at a
   * distance t with 0 < t < tMax and accept(t) true (accept is optional).
   */
  anyHit(ox, oy, oz, dx, dy, dz, tMax, accept) {
    const { pos, idx, tri, box, first, count } = this;
    const ix = 1 / dx, iy = 1 / dy, iz = 1 / dz;
    const stack = STACK;
    let top = 0;
    stack[top++] = 0;
    while (top) {
      const node = stack[--top], b = node * 6;
      // Slab test against the node's box.
      let t0 = (box[b] - ox) * ix, t1 = (box[b + 3] - ox) * ix;
      let lo = t0 < t1 ? t0 : t1, hi = t0 < t1 ? t1 : t0;
      t0 = (box[b + 1] - oy) * iy; t1 = (box[b + 4] - oy) * iy;
      let a = t0 < t1 ? t0 : t1, z = t0 < t1 ? t1 : t0;
      if (a > lo) lo = a; if (z < hi) hi = z;
      t0 = (box[b + 2] - oz) * iz; t1 = (box[b + 5] - oz) * iz;
      a = t0 < t1 ? t0 : t1; z = t0 < t1 ? t1 : t0;
      if (a > lo) lo = a; if (z < hi) hi = z;
      if (!(hi >= lo) || hi < 0 || lo > tMax) continue; // also rejects NaN
      const c = count[node];
      if (c === 0) { stack[top++] = first[node]; stack[top++] = first[node] + 1; continue; }
      for (let i = first[node], e = i + c; i < e; i++) {
        const t3 = tri[i] * 3;
        const p = idx[t3] * 3, q = idx[t3 + 1] * 3, r = idx[t3 + 2] * 3;
        const ax = pos[p], ay = pos[p + 1], az = pos[p + 2];
        const e1x = pos[q] - ax, e1y = pos[q + 1] - ay, e1z = pos[q + 2] - az;
        const e2x = pos[r] - ax, e2y = pos[r + 1] - ay, e2z = pos[r + 2] - az;
        const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x;
        const det = e1x * px + e1y * py + e1z * pz;
        if (det > -1e-12 && det < 1e-12) continue;
        const inv = 1 / det;
        const sx = ox - ax, sy = oy - ay, sz = oz - az;
        const u = (sx * px + sy * py + sz * pz) * inv;
        if (u < 0 || u > 1) continue;
        const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
        const v = (dx * qx + dy * qy + dz * qz) * inv;
        if (v < 0 || u + v > 1) continue;
        const t = (e2x * qx + e2y * qy + e2z * qz) * inv;
        if (t > 1e-6 && t < tMax && (!accept || accept(t))) return true;
      }
    }
    return false;
  }
}

const STACK = new Int32Array(256);
