// Node 24+: node tools/check-preview.mjs. Exercise the production preview session and frame loop.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import * as THREE from '../vendor/three.module.min.js';

const source = await readFile(new URL('../src/main.js', import.meta.url), 'utf8');
function section(start, end) {
  const a = source.indexOf(start), b = source.indexOf(end, a);
  assert.ok(a >= 0 && b > a, `source section: ${start}`);
  return source.slice(a, b);
}
const part = (id) => ({ id, name: id, on: true, shown: true, gone: false, mesh: { visible: true } });
const parts = [part('training-vessel'), part('preview-vessel')];
const state = { layers: { vessels: true, dura: false }, section: { on: true }, selected: parts[0], compete: false, soft: true };
const volume = () => ({ data: null, snapshot() { return this.data; }, clear() { this.data = null; }, restore(_, data) { this.data = data; } });
const carve = volume(), torn = volume(), resect = volume(), pial = volume();
carve.data = { training: 'bone' }; torn.data = { training: 'dura' };
const savedCuts = [carve, torn, resect, pial].map(v => v.data);
const coag = {
  marks: [[parts[0].id]],
  clear() { this.marks = []; for (const p of parts) p.gone = false; },
  apply(marks) { this.marks = marks.slice(); for (const [id] of marks) parts.find(p => p.id === id).gone = true; },
};
coag.apply(coag.marks);
let renders = 0, copies = 0, scheduled = 0, sizeChanges = 0;
const camera = new THREE.PerspectiveCamera();
camera.position.set(10, 20, 300);
const target = new THREE.Vector3(1, 2, 3), panOffset = { x: 0.1, y: -0.2 };
const keptCamera = camera.position.clone(), keptTarget = target.clone();
const renderer = {
  ratio: 2, getPixelRatio() { return this.ratio; }, setPixelRatio(v) { this.ratio = v; },
  setSize() { sizeChanges++; }, render() { renders++; },
};
const input = { value: '0.45', dispatchEvent() {} };
const log = { events: [{ type: 'training' }], clear() { this.events.length = 0; } };
const layerOn = () => state.layers.vessels;
const refreshVisibility = () => { for (const p of parts) p.mesh.visible = p.shown = p.on && layerOn(p) && !p.gone; };
refreshVisibility();
const dependencies = {
  THREE, state, parts, carve, torn, resect, pial, coag, camera, renderer, panOffset, log, layerOn, refreshVisibility,
  $: () => input, Event, canvas: {}, scene: {}, grid: null,
  controls: { target, update() {} },
  startsOn: () => true, asked: () => false,
  syncCarve() {}, invalidateShadows() {}, setHovered() {}, fitView() {},
  setSelected(p) { state.selected = p; }, setSection(on) { state.section.on = on; },
  requestAnimationFrame() { scheduled++; }, pointer: { pending: false },
  syncBand() {}, updateHighlightCut() {}, renderHighlightMask() {}, updateOrient() {}, drawArrows() {},
  performance,
};
// As in check-shaders.mjs, execute real app functions with only their DOM/GPU boundaries stubbed.
const app = Function(...Object.keys(dependencies), `
  let previewing = false, dirty = true, anim = false, FULL_DPR = 1, slowGpu = false, interactDpr = false;
  let bandStale = false, hlDirty = false, framesDrawn = 0, drawnAt = 0;
  const window = { atlas: { renderNow() { renderer.render(scene, camera); } } };
  ${section('function openPreview(', 'function pushCarveUndo(')}
  ${section('function frame(now)', '\nsyncLayerUI();')}
  return { openPreview, frame, invalidate() { dirty = true; }, get dirty() { return dirty; }, get previewing() { return previewing; } };
`)(...Object.values(dependencies));
const ctx = { clearRect() {}, drawImage() { copies++; } };
const first = { soft: true, cut() { carve.data = { preview: 'bone' }; coag.apply([[parts[1].id]]); } };
const session = app.openPreview(first, 1200, 600);
assert.equal(app.previewing, true);
assert.equal(parts[0].shown, true, 'Train closures are absent from the preview');
assert.equal(parts[1].gone, true);
session.setScene({});
assert.equal(parts[1].gone, false);
assert.equal(parts[1].shown, true, 'a vessel restored from the previous preview is visible immediately');
assert.equal(parts[1].mesh.visible, true);
assert.equal(sizeChanges, 1, 'switching operations retains the preview canvas size');
for (let i = 0; i < 4; i++) {
  session.draw(() => app.invalidate(), ctx); // a camera change invalidates the normal frame loop
  app.frame(i * 16);
}
assert.equal(copies, 4);
assert.equal(renders, 4, 'each preview frame is drawn once');
assert.equal(scheduled, 4, 'the normal frame loop keeps scheduling');
assert.equal(app.dirty, true, 'preview drawing leaves Train invalidations pending');
session.close();
assert.equal(app.previewing, false);
assert.deepEqual([carve, torn, resect, pial].map(v => v.data), savedCuts);
assert.deepEqual(coag.marks, [[parts[0].id]]);
assert.equal(parts[0].shown, false);
assert.equal(parts[1].shown, true);
assert.deepEqual(state.layers, { vessels: true, dura: false });
assert.equal(state.section.on, true);
assert.equal(state.selected, parts[0]);
assert.equal(state.soft, true);
assert.equal(state.compete, false);
assert.equal(input.value, '0.45');
assert.equal(renderer.ratio, 2);
assert.ok(camera.position.equals(keptCamera));
assert.ok(target.equals(keptTarget));
assert.deepEqual(panOffset, { x: 0.1, y: -0.2 });
assert.deepEqual(log.events, [{ type: 'training' }]);
session.close(); session.setScene(first); session.draw(() => assert.fail('closed preview draws'), ctx);
assert.equal(renders, 4, 'closed sessions are inert');
app.frame(80);
assert.equal(renders, 5, 'Train draws pending changes when the preview closes');
assert.equal(app.dirty, false);
assert.throws(() => app.openPreview({ cut() { throw Error('failed scene'); } }, 1200, 600), /failed scene/);
assert.equal(app.previewing, false, 'failed preview creation restores Train');
assert.deepEqual(coag.marks, [[parts[0].id]]);
assert.deepEqual([carve, torn, resect, pial].map(v => v.data), savedCuts);
console.log('Preview checks passed: one render per frame, restored vessel visibility, Train state, closed sessions and failed creation.');
