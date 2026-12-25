// Run with `node tools/check-grid.mjs`. No packages or browser required.
import assert from 'node:assert/strict';
import { MeshBVH } from '../src/bvh.js';
import { columnIndex, interiorCrossings } from '../src/grid-columns.js';

const volume = { nx: 43, ny: 67, nz: 51, min: { x: -12.3, y: -15.7, z: -18.9 } }, voxel = 0.8;
let seed = 31;
const random = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 2 ** 32);
const parts = Array.from({ length: 250 }, (_, i) => {
  const y = -25 + 70 * random(), z = -25 + 65 * random();
  return { mesh: { geometry: { boundingBox: {
    min: { y, z }, max: { y: y + (i % 7 ? 12 * random() : 0), z: z + (i % 9 ? 12 * random() : 0) },
  } } } };
});
// Include exact cell-centre and tolerance boundaries, outside parts, and full-volume parts.
for (const offset of [-0.1, 0, 0.1]) for (const y of [0, 7, 8, 15, 16, 65, 66]) {
  const cy = volume.min.y + (y + 0.5) * voxel + offset;
  parts.push({ mesh: { geometry: { boundingBox: { min: { y: cy, z: -100 }, max: { y: cy, z: 100 } } } } });
}
const at = columnIndex(parts, volume, voxel);
let visited = 0;
for (let z = 0; z < volume.nz; z++) for (let y = 0; y < volume.ny; y++) {
  const cy = volume.min.y + (y + 0.5) * voxel, cz = volume.min.z + (z + 0.5) * voxel;
  const touches = (i) => {
    const b = parts[i].mesh.geometry.boundingBox;
    return !(cy < b.min.y - 0.1 || cy > b.max.y + 0.1 || cz < b.min.z - 0.1 || cz > b.max.z + 0.1);
  };
  const exhaustive = parts.map((_, i) => i).filter(touches), indexed = at(y, z).filter(touches);
  assert.deepEqual(indexed, exhaustive, `column ${y}, ${z}: candidates and ownership order`);
  visited += at(y, z).length;
}

const pos = new Float32Array([-1,-1,-1, 1,-1,-1, 1,1,-1, -1,1,-1, -1,-1,1, 1,-1,1, 1,1,1, -1,1,1]);
const idx = new Uint16Array([0,2,1,0,3,2, 4,5,6,4,6,7, 0,1,5,0,5,4, 3,7,6,3,6,2, 0,4,7,0,7,3, 1,2,6,1,6,5]);
const bvh = new MeshBVH(pos, idx), scratch = [];
for (let i = 0; i < 1000; i++) {
  const y = 4 * random() - 2, z = 4 * random() - 2;
  const expected = [];
  bvh.anyHit(-3, y, z, 1, 0, 0, Infinity, (t) => { expected.push(t); return false; });
  expected.sort((a, b) => a - b);
  assert.strictEqual(bvh.crossings(-3, y, z, 1, 0, 0, Infinity, scratch), scratch);
  assert.deepEqual(scratch, expected);
  if (Math.abs(y) < 1 && Math.abs(z) < 1) assert.deepEqual(scratch, [2, 4]);
  else assert.deepEqual(scratch, []);
}

// Adjacent close crossings must compare to the preceding original crossing, not the last kept
// crossing. That distinction matters when several triangles meet one ray at nearly one place.
const sequences = [[2, 2.00005, 2.00012, 4], [1, 1.00001, 3], [1], [2], [3]];
for (let start = 0; start < sequences.length; start++) {
  let n = start;
  const fake = { crossings(...args) {
    const out = args[7]; out.length = 0; out.push(...(sequences[n++] || [1])); return out;
  } };
  let expected = [];
  for (let retry = 0; retry < 3; retry++) {
    const raw = sequences[start + retry] || [1];
    const distinct = raw.filter((t, i) => i === 0 || t - raw[i - 1] > 1e-4);
    if (distinct.length % 2 === 0) { expected = distinct; break; }
  }
  assert.strictEqual(interiorCrossings(fake, 0, 0, 0, scratch), scratch);
  assert.deepEqual(scratch, expected);
}
console.log(`Grid checks passed: ${volume.ny * volume.nz} columns, 1000 mesh rays; candidates ${(100 * visited / (volume.ny * volume.nz * parts.length)).toFixed(1)}% of exhaustive visits.`);
