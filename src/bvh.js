// A small bounding-volume hierarchy over one indexed triangle mesh.
//
// It answers three questions quickly: does a ray meet this mesh before a given distance, where
// does a line cross it, and how near is the mesh to a point. The bone tools ask the first of
// the brain and dura on every pointer move, to decide whether soft tissue is in the way of the
// bone under the cursor; the tool log asks the last, to tell what a burr touched. three.js's
// own ray test walks every triangle of a mesh, which is too slow for that on a million triangles.

const LEAF = 6; // triangles per leaf

/**
 * A mesh's whole index. On a phone a mesh may be drawn from a lighter index (main.js, lite meshes);
 * the whole one, kept in userData, is what the tools, the grids and picking work from.
 */
export const fullIndex = (g) => g.userData.fullIndex || g.index;

export class MeshBVH {
  /** @param {Float32Array} pos xyz per vertex  @param {Uint16Array|Uint32Array} idx three per triangle */
  constructor(pos, idx) {
    const n = idx.length / 3;
    this.pos = pos;
    this.stack = new Int32Array(256);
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
      const b = node * 6;
      box[b] = x0; box[b + 1] = y0; box[b + 2] = z0;
      box[b + 3] = x1; box[b + 4] = y1; box[b + 5] = z1;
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
    // Room was made for the most nodes a tree can have, about four times what it uses: keep only
    // those used. Across all the brain, dura and vessels that is some 75 MB less, which a phone needs.
    if (nodes < cap) {
      this.box = box.slice(0, nodes * 6);
      this.first = first.slice(0, nodes);
      this.count = count.slice(0, nodes);
    }
  }

  /**
   * True if the ray from (ox, oy, oz) along the unit direction (dx, dy, dz) meets the mesh at a
   * distance t with 0 < t < tMax and accept(t, triIndex) true (accept is optional).
   */
  anyHit(ox, oy, oz, dx, dy, dz, tMax, accept) {
    const { pos, idx, tri, box, first, count } = this;
    const ix = 1 / dx, iy = 1 / dy, iz = 1 / dz;
    const stack = this.stack;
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
        if (t > 1e-6 && t < tMax && (!accept || accept(t, tri[i]))) return true;
      }
    }
    return false;
  }

  /** Calls back with the number of every triangle in a leaf that meets the box [x0, y0, z0, x1, y1, z1]. */
  inBox(q, each) {
    const { tri, box, first, count } = this, stack = [0];
    while (stack.length) {
      const node = stack.pop(), b = node * 6;
      if (box[b] > q[3] || box[b + 1] > q[4] || box[b + 2] > q[5] || box[b + 3] < q[0] || box[b + 4] < q[1] || box[b + 5] < q[2]) continue;
      if (!count[node]) { stack.push(first[node], first[node] + 1); continue; }
      for (let i = first[node], e = i + count[node]; i < e; i++) each(tri[i]);
    }
  }

  /**
   * Every crossing of the ray with the mesh, as sorted distances. Used to tell which stretches
   * of a line lie inside a closed mesh (between an odd crossing and the next).
   */
  crossings(ox, oy, oz, dx, dy, dz, tMax = Infinity) {
    const out = [];
    this.anyHit(ox, oy, oz, dx, dy, dz, tMax, (t) => { out.push(t); return false; });
    return out.sort((a, b) => a - b);
  }

  /**
   * Distance from a point to the nearest part of the mesh, or Infinity if that is `r` or more.
   * With `accept(x, y, z)`, the nearest part it is true of, to within half a triangle's side.
   * The point found is left in `this.at`, and its triangle in `this.hit`.
   */
  nearest(cx, cy, cz, r, accept) {
    const { pos, idx, tri, box, first, count } = this;
    let best = r * r;
    const stack = this.stack; // its own, because accept may ask other meshes things
    let top = 0;
    stack[top++] = 0;
    while (top) {
      const node = stack[--top], b = node * 6;
      const qx = cx < box[b] ? box[b] - cx : cx > box[b + 3] ? cx - box[b + 3] : 0;
      const qy = cy < box[b + 1] ? box[b + 1] - cy : cy > box[b + 4] ? cy - box[b + 4] : 0;
      const qz = cz < box[b + 2] ? box[b + 2] - cz : cz > box[b + 5] ? cz - box[b + 5] : 0;
      if (!(qx * qx + qy * qy + qz * qz < best)) continue;
      const c = count[node];
      if (c === 0) { stack[top++] = first[node]; stack[top++] = first[node] + 1; continue; }
      for (let i = first[node], e = i + c; i < e; i++) {
        const t3 = tri[i] * 3;
        const i0 = idx[t3] * 3, i1 = idx[t3 + 1] * 3, i2 = idx[t3 + 2] * 3;
        const d2 = triDist2(cx, cy, cz, pos, i0, i1, i2);
        if (!(d2 < best)) continue;
        const x = cx - FOOT[0], y = cy - FOOT[1], z = cz - FOOT[2];
        if (!accept || accept(x, y, z)) { best = d2; this.hit = tri[i]; this.at = [x, y, z]; continue; }
        // The nearest point will not do, but another part of the triangle may: try its corners and sides.
        for (const [a, b] of [[i0, i0], [i1, i1], [i2, i2], [i0, i1], [i1, i2], [i2, i0]]) {
          const px = (pos[a] + pos[b]) / 2, py = (pos[a + 1] + pos[b + 1]) / 2, pz = (pos[a + 2] + pos[b + 2]) / 2;
          const e2 = (px - cx) ** 2 + (py - cy) ** 2 + (pz - cz) ** 2;
          if (e2 < best && accept(px, py, pz)) { best = e2; this.hit = tri[i]; this.at = [px, py, pz]; }
        }
      }
    }
    return best < r * r ? Math.sqrt(best) : Infinity;
  }
}

const FOOT = [0, 0, 0];
const far2 = (x, y, z) => { FOOT[0] = x; FOOT[1] = y; FOOT[2] = z; return x * x + y * y + z * z; };
/**
 * Squared distance from a point to triangle abc (offsets into pos), by the region of the triangle
 * nearest to it. The way from that nearest place to the point is left in FOOT.
 */
function triDist2(px, py, pz, pos, a, b, c) {
  const ax = pos[a], ay = pos[a + 1], az = pos[a + 2];
  const abx = pos[b] - ax, aby = pos[b + 1] - ay, abz = pos[b + 2] - az;
  const acx = pos[c] - ax, acy = pos[c + 1] - ay, acz = pos[c + 2] - az;
  const apx = px - ax, apy = py - ay, apz = pz - az;
  const d1 = abx * apx + aby * apy + abz * apz, d2 = acx * apx + acy * apy + acz * apz;
  if (d1 <= 0 && d2 <= 0) return far2(apx, apy, apz);            // corner a
  const bpx = apx - abx, bpy = apy - aby, bpz = apz - abz;
  const d3 = abx * bpx + aby * bpy + abz * bpz, d4 = acx * bpx + acy * bpy + acz * bpz;
  if (d3 >= 0 && d4 <= d3) return far2(bpx, bpy, bpz);            // corner b
  let v, w;
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) { v = d1 / (d1 - d3); w = 0; }             // edge ab
  else {
    const cpx = apx - acx, cpy = apy - acy, cpz = apz - acz;
    const d5 = abx * cpx + aby * cpy + abz * cpz, d6 = acx * cpx + acy * cpy + acz * cpz;
    if (d6 >= 0 && d5 <= d6) return far2(cpx, cpy, cpz);          // corner c
    const vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) { v = 0; w = d2 / (d2 - d6); }           // edge ac
    else {
      const va = d3 * d6 - d5 * d4;
      if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {                            // edge bc
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6)); v = 1 - w;
      } else {                                                                 // the face
        const k = 1 / (va + vb + vc);
        v = vb * k; w = vc * k;
      }
    }
  }
  const rx = apx - v * abx - w * acx, ry = apy - v * aby - w * acy, rz = apz - v * abz - w * acz;
  return far2(rx, ry, rz);
}
