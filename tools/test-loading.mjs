// Run with Node 24+: node tools/test-loading.mjs
// No packages or server: the same vendored Three.js module used by the browser.
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { readFile } from 'node:fs/promises';
registerHooks({
  resolve(specifier, context, next) {
    if (specifier === 'three') return { url: new URL('../vendor/three.module.min.js', import.meta.url).href, shortCircuit: true };
    return next(specifier, context);
  },
});
const THREE = await import('three');
const { Coagulation } = await import('../src/bipolar.js');
const { loadOperation, OPERATIONS } = await import('../src/compete/score.js');

const fetchOriginal = globalThis.fetch;
async function decoded(meta, runs) {
  globalThis.fetch = async (url) => ({ ok: true,
    json: async () => structuredClone(meta), arrayBuffer: async () => Uint32Array.from(runs).buffer });
  try { return await loadOperation('test'); } finally { globalThis.fetch = fetchOriginal; }
}
const meta = { grid: { size: [4, 3, 2] }, zones: [
  { label: 2, cells: 5, view: [1, 0, 0] }, { label: 3, cells: 3 }, { label: 2, cells: 5 },
] };
const runs = [5 << 8, (3 << 8) | 2, (4 << 8) | 99, (2 << 8) | 2, (3 << 8) | 3, 7 << 8];
const op = await decoded(meta, runs);
assert.deepEqual([...op.label], [0, 0, 0, 0, 0, 2, 2, 2, 99, 99, 99, 99, 2, 2, 3, 3, 3, 0, 0, 0, 0, 0, 0, 0]);
assert.deepEqual([...op.zones[0].at], [5, 6, 7, 12, 13]);
assert.deepEqual([...op.zones[1].at], [14, 15, 16]);
assert.deepEqual(op.zones[0].at, op.zones[2].at);
assert.deepEqual([...op.zones[0].line], [0, 0, 0, 1, 1]);
assert.equal(op.zones[0].line.count, 2);
for (const bad of [runs.slice(1), [...runs, 1 << 8], [0, ...runs]]) await assert.rejects(decoded(meta, bad), /grid/);
await assert.rejects(decoded({ ...meta, zones: [{ label: 2, cells: 4 }] }, runs), /zones/);
await assert.rejects(decoded({ ...meta, zones: [{ label: 2, cells: 6 }] }, runs), /zones/);

// On a full checkout, compare all real operation indices with independent dense scans.
let checked = 0;
for (const id of OPERATIONS) {
  let data;
  try { data = await readFile(new URL(`../data/compete/${id}.bin`, import.meta.url)); }
  catch (error) { if (error.code === 'ENOENT') continue; throw error; }
  const info = JSON.parse(await readFile(new URL(`../data/compete/${id}.json`, import.meta.url), 'utf8'));
  const actual = await decoded(info, new Uint32Array(data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength)));
  for (const z of actual.zones) {
    const expected = [];
    actual.label.forEach((value, i) => { if (value === z.label) expected.push(i); });
    assert.deepEqual([...z.at], expected, `${id}: label ${z.label}`);
  }
  checked++;
}

function parts() {
  return [-15, 15].map((x, i) => {
    const geometry = new THREE.CylinderGeometry(1.5, 1.5, 80, 8, 80, true);
    geometry.translate(x, 0, 0);
    return { id: `artery-${i}`, name: `${i ? 'left' : 'right'} common carotid artery`,
      kind: 'artery', group: 'Internal carotid', large: true, mesh: new THREE.Mesh(geometry) };
  });
}
const reference = new Coagulation(parts()), batched = new Coagulation(parts());
const marks = [['artery-0', 16, 'fold'], ['artery-0', 210, 'cut'], ['artery-1', 360],
  ['artery-0', 410, 'fold'], ['artery-0', 210, 'cut'], ['missing', 0], ['artery-1', -1], ['artery-0', 999999]];
const folded = [];
let oldDraws = 0, batchDraws = 0;
reference.changed = () => oldDraws++;
batched.changed = () => batchDraws++;
for (const m of marks) {
  const part = reference.parts.find((p) => p.id === m[0]);
  if (!part) continue;
  if (m[2] === 'fold') reference.fold(part, m, folded);
  else reference.close(part, m[1], m);
}
if (folded.length) reference.trim(folded);
batched.apply(marks);
assert.deepEqual(batched.marks, reference.marks);
assert.deepEqual(batched.tree.gone, reference.tree.gone);
for (let i = 0; i < reference.parts.length; i++) {
  const a = reference.parts[i], b = batched.parts[i];
  assert.equal(b.gone, a.gone);
  assert.deepEqual(b.mesh.geometry.index.array, a.mesh.geometry.index.array);
  for (const key of ['position', 'normal']) assert.deepEqual(b.mesh.geometry.attributes[key].array, a.mesh.geometry.attributes[key].array);
}
assert.equal(batchDraws, 1);
assert.ok(oldDraws > batchDraws);
reference.clear(); batched.clear();
assert.deepEqual(batched.tree.gone, reference.tree.gone);
assert.deepEqual(batched.marks, []);

// Immutable preview recordings may reuse whole-tree results. Partial live state must never
// populate or consume that cache, and ordinary recordings can still be edited between uses.
const ordinary = new Coagulation(parts()), remembered = new Coagulation(parts());
ordinary.ready(); remembered.ready();
let walks = 0;
const coagulate = remembered.tree.coagulate;
remembered.tree.coagulate = function(...args) { walks++; return coagulate.apply(this, args); };
function sameReplay() {
  assert.deepEqual(remembered.marks, ordinary.marks);
  assert.deepEqual(remembered.tree.gone, ordinary.tree.gone);
  ordinary.parts.forEach((p, k) => {
    const q = remembered.parts[k];
    assert.equal(q.gone, p.gone);
    assert.deepEqual(q.mesh.geometry.index.array, p.mesh.geometry.index.array);
    for (const key of ['position', 'normal']) assert.deepEqual(q.mesh.geometry.attributes[key].array, p.mesh.geometry.attributes[key].array);
  });
}
const replay = (marks, remember = true) => {
  walks = 0;
  ordinary.apply(marks); remembered.apply(marks, { remember }); sameReplay();
  return walks;
};
const clear = () => { ordinary.clear(); remembered.clear(); sameReplay(); };
const immutable = (marks) => Object.freeze(marks.map(Object.freeze));
const fixed = immutable([['artery-0', 16, 'fold'], ['artery-0', 210, 'cut'], ['artery-1', 360]]);
const other = immutable([['artery-1', 16, 'fold']]), residual = immutable([['artery-0', 300]]);
assert.ok(replay(fixed) > 0); clear();
assert.equal(replay(fixed), 0, 'a repeated preview reuses its closure result'); clear();
replay(other);
assert.ok(replay(fixed) > 0, 'existing cuts prevent reuse of a whole-tree result'); clear();
assert.equal(replay(fixed), 0, 'partial-state replay did not replace the cached whole result'); clear();
replay(other);
assert.ok(replay(residual) > 0); clear();
assert.ok(replay(residual) > 0, 'a first replay over existing cuts was not cached'); clear();
assert.equal(replay(residual), 0); clear();
const undo = [ordinary, remembered].map((c) => c.close(c.parts[0], 160));
assert.ok(undo.every(Boolean)); sameReplay();
[ordinary, remembered].forEach((c, i) => c.reopen([undo[i].mark], undo[i].ids));
sameReplay();
assert.equal(replay(fixed), 0, 'live close and undo preserve immutable preview results'); clear();
const mutable = [['artery-0', 120]];
assert.ok(replay(mutable, false) > 0); clear();
mutable[0][1] = 500;
assert.ok(replay(mutable, false) > 0, 'ordinary replay observes changed mark contents'); clear();
const empty = new Coagulation(parts()), invalid = [null, ['missing', 0], ['artery-0', 1.5]];
empty.changed = () => assert.fail('invalid marks must not notify');
for (let i = 0; i < 2; i++) {
  empty.apply(invalid, { remember: true }); empty.apply([], { remember: true });
  assert.equal(empty.tree, null, 'an empty cached result does not force tree construction');
  assert.deepEqual(empty.marks, []);
}
console.log(`Loading checks passed; ${checked}/4 real operation files checked; vessel batch notifications ${oldDraws - 1} → ${batchDraws - 1}; immutable preview replay, live cuts, undo and mutable recordings.`);
