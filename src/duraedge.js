import * as THREE from 'three';

// The cut edge of the dura.
//
// The dura in the atlas is a thin shell: an outer and an inner face about 2 mm apart, with nothing between them. Where it
// has been opened, both faces end, and one looked in between them as if there were two sheets. So the edge is filled in: along
// the line where a face is cut (where `torn` passes a half, which is where it stops being drawn) a strip goes from that face
// to the middle of the dura, and meets the one from the other face there. It is worked out here and drawn as plain
// triangles, not from the 3D texture. Only the triangles in the box that has changed are looked at again.

const FINE = 0.7;     // mm: triangles of the dura are divided to this before the line is followed through them
const LOOSE = 1.6;    // mm: one smaller than this, all uncut or all gone, has no line in it
const THICK = 2;      // mm: how thick the dura is taken to be where that cannot be measured
const MOST = 5;       // mm: nothing further off than this is its other face
const OVER = 0.55;    // of the thickness that a strip covers: a little past the middle
const EVERY = 120;    // ms: the least time between two goes while it is being cut

export class DuraEdge {
  /** @param torn the volume of opened dura; @param parts the parts that are dura; @param bvhOf gives a part's MeshBVH; @param later asks for another frame in so many ms */
  constructor(torn, parts, bvhOf, material, later) {
    this.torn = torn;
    this.bvhOf = bvhOf;
    this.later = later;
    this.box = null;      // of cells, changed since the last time
    this.all = false;     // it has been put back whole
    this.last = 0;
    this.sheets = parts.map((part) => {
      const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
      mesh.renderOrder = part.mesh.renderOrder;
      mesh.receiveShadow = true;
      mesh.frustumCulled = false;
      mesh.visible = false;
      mesh.raycast = () => {};
      part.mesh.add(mesh);
      return { part, mesh, strips: new Map() };
    });
    torn.onChange = (b) => {
      if (!b) { this.all = true; this.box = null; return; }
      const a = this.box;
      this.box = a ? { x0: Math.min(a.x0, b.x0), y0: Math.min(a.y0, b.y0), z0: Math.min(a.z0, b.z0), x1: Math.max(a.x1, b.x1), y1: Math.max(a.y1, b.y1), z1: Math.max(a.z1, b.z1) } : { ...b };
    };
  }

  /** Bring the strips up to date. Called before a frame is drawn. */
  sync(cell) {
    if (this.all) {
      this.all = false;
      for (const s of this.sheets) if (s.strips.size) { s.strips.clear(); this.show(s); }
    }
    if (!this.box) return;
    const now = performance.now();
    if (now - this.last < EVERY) { this.later(EVERY - (now - this.last) + 5); return; }
    const b = this.box, m = this.torn.min;
    this.box = null;
    const lo = [m.x + (b.x0 - 1) * cell, m.y + (b.y0 - 1) * cell, m.z + (b.z0 - 1) * cell];
    const hi = [m.x + (b.x1 + 2) * cell, m.y + (b.y1 + 2) * cell, m.z + (b.z1 + 2) * cell];
    for (const s of this.sheets) if (this.follow(s, lo, hi)) this.show(s);
    this.last = performance.now();
  }

  /** The strips of the triangles of a part that touch this box, anew. False if there is nothing to change. */
  follow(s, lo, hi) {
    const g = s.part.mesh.geometry, bb = g.boundingBox;
    if (bb.min.x > hi[0] || bb.min.y > hi[1] || bb.min.z > hi[2] || bb.max.x < lo[0] || bb.max.y < lo[1] || bb.max.z < lo[2]) return false;
    const P = g.attributes.position.array, N = g.attributes.normal, I = g.index.array;
    const bvh = this.bvhOf(s.part), point = (i) => {
      const x = P[3 * i], y = P[3 * i + 1], z = P[3 * i + 2];
      return [x, y, z, N.getX(i), N.getY(i), N.getZ(i), this.torn.sample(x, y, z)];
    };
    // The thickness rays already need this BVH. Reuse its spatial index instead of keeping
    // another six floats per triangle and scanning the entire sheet after every small cut.
    const triangles = [];
    bvh.inBox([...lo, ...hi], (t) => triangles.push(t));
    triangles.sort((a, b) => a - b); // keep the strips' original insertion and drawing order
    let changed = false;
    for (const t of triangles) {
      const a = 3 * I[3 * t], b = 3 * I[3 * t + 1], c = 3 * I[3 * t + 2];
      // A leaf may include neighbours of the query, so retain the exact triangle-box test.
      let outside = false;
      for (let k = 0; k < 3; k++) {
        if (Math.min(P[a + k], P[b + k], P[c + k]) > hi[k] || Math.max(P[a + k], P[b + k], P[c + k]) < lo[k]) { outside = true; break; }
      }
      if (outside) continue;
      const out = [];
      this.divide(point(I[3 * t]), point(I[3 * t + 1]), point(I[3 * t + 2]), out, bvh);
      if (out.length) { s.strips.set(t, out); changed = true; } else if (s.strips.delete(t)) changed = true;
    }
    return changed;
  }

  divide(a, b, c, out, bvh) {
    const ab = apart(a, b), bc = apart(b, c), ca = apart(c, a), long = Math.max(ab, bc, ca);
    const least = Math.min(a[6], b[6], c[6]), most = Math.max(a[6], b[6], c[6]);
    if (long < LOOSE && (most === 0 || least === 1)) return;
    if (long > FINE) {
      // across its longest side, so that it stays well shaped; the triangle on the other side of that divides it at the same point
      if (long === ab) { const m = this.middle(a, b); this.divide(a, m, c, out, bvh); this.divide(m, b, c, out, bvh); }
      else if (long === bc) { const m = this.middle(b, c); this.divide(a, b, m, out, bvh); this.divide(a, m, c, out, bvh); }
      else { const m = this.middle(c, a); this.divide(a, b, m, out, bvh); this.divide(m, b, c, out, bvh); }
      return;
    }
    if (least > 0.5 || most <= 0.5) return;
    const ends = [];
    for (const [p, q] of [[a, b], [b, c], [c, a]]) if ((p[6] > 0.5) !== (q[6] > 0.5)) ends.push(between(p, q, (0.5 - p[6]) / (q[6] - p[6])));
    if (ends.length === 2) this.strip(ends[0], ends[1], out, bvh);
  }

  middle(p, q) {
    const m = between(p, q, 0.5);
    m[6] = this.torn.sample(m[0], m[1], m[2]);
    return m;
  }

  /** A strip from p to q down to the middle of the dura: 6 corners, each a place and which way it faces. */
  strip(p, q, out, bvh) {
    const deep = [p, q].map((e) => {
      const l = Math.hypot(e[3], e[4], e[5]) || 1, x = -e[3] / l, y = -e[4] / l, z = -e[5] / l;
      let far = MOST;
      bvh.anyHit(e[0] + 0.05 * x, e[1] + 0.05 * y, e[2] + 0.05 * z, x, y, z, MOST, (t) => { if (t < far) far = t; return false; });
      const h = OVER * (far < MOST ? far + 0.05 : THICK);
      return [e[0] + h * x, e[1] + h * y, e[2] + h * z];
    });
    const open = [p, q].map((e) => this.toward(e)), ux = q[0] - p[0], uy = q[1] - p[1], uz = q[2] - p[2];
    const vx = deep[0][0] - p[0], vy = deep[0][1] - p[1], vz = deep[0][2] - p[2];
    const facing = (uy * vz - uz * vy) * open[0][0] + (uz * vx - ux * vz) * open[0][1] + (ux * vy - uy * vx) * open[0][2] > 0;
    // Lit as an edge that is rounded off: at the face it faces half the way that does.
    const round = [p, q].map((e, i) => { const l = Math.hypot(e[3], e[4], e[5]) || 1; return unit(open[i].map((v, k) => v + e[3 + k] / l)); });
    const c = [[p, round[0]], [q, round[1]], [deep[0], open[0]], [deep[1], open[1]]];
    for (const k of facing ? [0, 1, 2, 1, 3, 2] : [0, 2, 1, 1, 2, 3]) out.push(c[k][0][0], c[k][0][1], c[k][0][2], ...c[k][1]);
  }

  /** The way to where the dura has gone. */
  toward([x, y, z]) {
    const t = this.torn, d = 0.6, gx = t.sample(x + d, y, z) - t.sample(x - d, y, z), gy = t.sample(x, y + d, z) - t.sample(x, y - d, z), gz = t.sample(x, y, z + d) - t.sample(x, y, z - d);
    return unit([gx, gy, gz]);
  }

  show(s) {
    let n = 0;
    for (const o of s.strips.values()) n += o.length / 6;
    s.mesh.visible = n > 0;
    s.mesh.geometry.dispose();
    s.mesh.geometry = new THREE.BufferGeometry();
    if (!n) return;
    const pos = new Float32Array(3 * n), nor = new Float32Array(3 * n);
    let k = 0;
    for (const o of s.strips.values()) for (let i = 0; i < o.length; i += 6, k += 3) for (let c = 0; c < 3; c++) { pos[k + c] = o[i + c]; nor[k + c] = o[i + 3 + c]; }
    s.mesh.geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    s.mesh.geometry.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  }
}

const apart = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
const unit = (v) => { const l = Math.hypot(...v) || 1; return v.map((x) => x / l); };
const between = (p, q, k) => p.map((v, i) => v + (q[i] - v) * k);
