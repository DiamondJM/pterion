// Run with Node 24+: node tools/check-dura.mjs
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
registerHooks({ resolve(specifier, context, next) {
  if (specifier === 'three') return { url: new URL('../vendor/three.module.min.js', import.meta.url).href, shortCircuit: true };
  return next(specifier, context);
} });
const THREE = await import('three');
const { DuraEdge } = await import('../src/duraedge.js');
const { MeshBVH } = await import('../src/bvh.js');
const { BoneGrid } = await import('../src/bonegrid.js');

// Independent exhaustive reference: visit triangles in source order and retain the old
// exact triangle-box rejection, then use the unchanged edge construction on those triangles.
class ExhaustiveEdge extends DuraEdge {
  follow(s, lo, hi) {
    const g = s.part.mesh.geometry, bb = g.boundingBox;
    if (bb.min.x > hi[0] || bb.min.y > hi[1] || bb.min.z > hi[2] || bb.max.x < lo[0] || bb.max.y < lo[1] || bb.max.z < lo[2]) return false;
    const P = g.attributes.position.array, N = g.attributes.normal, I = g.index.array, bvh = this.bvhOf(s.part);
    const point = (i) => [P[3 * i], P[3 * i + 1], P[3 * i + 2], N.getX(i), N.getY(i), N.getZ(i), this.torn.sample(P[3 * i], P[3 * i + 1], P[3 * i + 2])];
    let changed = false;
    for (let t = 0; t < I.length / 3; t++) {
      const bounds = new Float32Array(6);
      for (let k = 0; k < 3; k++) {
        const a = P[3 * I[3 * t] + k], b = P[3 * I[3 * t + 1] + k], c = P[3 * I[3 * t + 2] + k];
        bounds[k] = Math.min(a, b, c); bounds[k + 3] = Math.max(a, b, c);
      }
      if (bounds[0] > hi[0] || bounds[1] > hi[1] || bounds[2] > hi[2] || bounds[3] < lo[0] || bounds[4] < lo[1] || bounds[5] < lo[2]) continue;
      const out = [];
      this.divide(point(I[3 * t]), point(I[3 * t + 1]), point(I[3 * t + 2]), out, bvh);
      if (out.length) { s.strips.set(t, out); changed = true; } else if (s.strips.delete(t)) changed = true;
    }
    return changed;
  }
}

let cuts = [];
function fixture(Type) {
  const parts = [0, 50].map((x) => {
    const geometry = new THREE.BoxGeometry(36, 2, 36, 36, 1, 36);
    geometry.translate(x, 0, 0);
    geometry.computeBoundingBox();
    return { mesh: new THREE.Mesh(geometry) };
  });
  const torn = { min: new THREE.Vector3(-30, -4, -30), sample(x, y, z) {
    return cuts.reduce((value, [cx, cz, r]) => Math.max(value, THREE.MathUtils.clamp(0.5 + (r - Math.hypot(x - cx, z - cz)) / 0.8, 0, 1)), 0);
  } };
  return new Type(torn, parts, (p) => p.bvh ||= new MeshBVH(p.mesh.geometry.attributes.position.array, p.mesh.geometry.index.array), new THREE.MeshStandardMaterial(), () => {});
}
const reference = fixture(ExhaustiveEdge), indexed = fixture(DuraEdge);
const cases = [
  { cuts: [[-8, -5, 4]], lo: [-14, -3, -11], hi: [-2, 3, 1] },
  { cuts: [[-8, -5, 4], [8, 9, 6]], lo: [0, -3, 1], hi: [16, 3, 17] },
  { cuts: [[-8, -5, 6], [8, 9, 6]], lo: [-16, -3, -13], hi: [0, 3, 3] },
  { cuts: [[8, 9, 6]], lo: [-16, -3, -13], hi: [0, 3, 3] },
  { cuts: [[8, 9, 6]], lo: [80, -3, -10], hi: [90, 3, 10] },
  { cuts: [], lo: [-30, -3, -30], hi: [75, 3, 30] },
];
for (const change of cases) {
  cuts = change.cuts;
  for (let i = 0; i < reference.sheets.length; i++) {
    const a = reference.sheets[i], b = indexed.sheets[i];
    const oldChanged = reference.follow(a, change.lo, change.hi);
    assert.equal(indexed.follow(b, change.lo, change.hi), oldChanged);
    assert.deepEqual([...b.strips], [...a.strips], 'triangle keys, insertion order, positions and normals');
    if (oldChanged) { reference.show(a); indexed.show(b); }
    assert.equal(b.mesh.visible, a.mesh.visible);
    for (const attr of ['position', 'normal']) assert.deepEqual(b.mesh.geometry.attributes[attr]?.array, a.mesh.geometry.attributes[attr]?.array);
  }
}
// Construction alone has always been a valid empty grid, before the first setBones call.
const volume = { nx: 5, ny: 5, nz: 5, min: new THREE.Vector3() };
const empty = new BoneGrid(volume);
empty.fill();
assert.ok(empty.owner.every((x) => x === 0));
empty.setBones([]); empty.fill();
assert.ok(empty.owner.every((x) => x === 0));
console.log('Dural edge checks passed: exact strips and geometry across six cuts/restores; empty bone grid preserved.');
