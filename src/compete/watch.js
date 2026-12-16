// Playing a finished run back on the head, stroke by stroke, with the clock and the health bar as
// they stood. The camera goes where the surgeon's was until whoever is watching turns the head.

import { damage, strayBone, healthOf, evaluate, RULES } from './score.js';
import { apply, read } from './film.js';

const $ = (s) => document.querySelector(s);
const atlas = window.atlas;
const WHOLE = 40000, SLOWEST = 900, QUICKEST = 160; // ms for a whole run, and for one stroke
const ELSEWHERE = 0.6; // points by which a recording may differ from the score that was handed in

let w = null; // what is being watched
export const watching = () => !!w;

/** `show` is compete.js's: it draws the clock and the health bar. */
export function open({ run, evidence, op, show, layers }) {
  const { steps, strokes } = read(evidence, atlas.carve);
  w = { run, op, steps, strokes, show, layers, k: 0, follow: true, playing: false, timer: 0 };
  const bar = $('#player-at');
  bar.max = steps.length;
  atlas.state.locked = true;
  go(0);
  play(true);
}

export function close() {
  if (!w) return;
  clearTimeout(w.timer);
  w = null;
}

function play(on) {
  clearTimeout(w.timer);
  if (on && w.k >= w.steps.length) go(0);
  w.playing = on;
  $('#player-play').textContent = on ? 'Pause' : 'Play';
  if (on) w.timer = setTimeout(next, 600);
}
function next() {
  if (!w || !w.playing) return;
  go(w.k + 1);
  if (w.k >= w.steps.length) return play(false);
  w.timer = setTimeout(next, pace());
}
const pace = () => Math.max(QUICKEST, Math.min(SLOWEST, WHOLE / w.steps.length));

function follow(on) {
  w.follow = on;
  $('#player-follow').classList.toggle('on', on);
  if (on) stand();
}

/** Look from where the surgeon did at this stroke, with the same layers showing. */
function stand() {
  const s = w.steps[Math.max(0, w.k - 1)];
  if (s.layers) for (const l of w.layers) if (atlas.state.layers[l] !== s.layers.includes(l)) $(`#layer-${l}`).click();
  if (!s.view) return;
  const v = (i) => atlas.camera.position.clone().set(s.view[i], s.view[i + 1], s.view[i + 2]);
  if (atlas.flying) atlas.land();
  atlas.flyTo(v(0), v(6), v(3), Math.min(420, pace() * 0.8));
}

/** Show the head after the first `k` strokes. */
function go(k) {
  k = Math.max(0, Math.min(w.steps.length, k));
  const { carve, torn, renderer } = atlas;
  if (k < w.k || k === 0) { carve.clear(renderer); torn.clear(renderer); w.k = 0; }
  const now = w.steps.slice(w.k, k);
  apply(carve, renderer, now.map((s) => s.cut));
  apply(torn, renderer, now.map((s) => s.dura));
  w.k = k;
  atlas.syncCarve();
  if (w.follow) stand();
  const last = k === w.steps.length, n = k ? w.steps[k - 1].n : 0;
  const harm = damage(w.op, w.strokes.slice(0, n), w.run.rules), stray = strayBone(w.op, carve, atlas.grid);
  const at = last ? w.run.seconds : k ? w.steps[k - 1].t : 0;
  let said = '';
  if (last) {
    const r = evaluate(w.op, { carve, grid: atlas.grid, strokes: w.strokes, seconds: w.run.seconds, outcome: w.run.outcome });
    said = w.run.outcome === 'critical' ? (harm.critical ? `Critical bleeding: ${harm.critical.name}` : '')
      : w.run.rules !== RULES ? `Score ${w.run.score.toFixed(1)}, under earlier rules`
      : Math.abs(r.score - w.run.score) > ELSEWHERE ? `This recording works out to ${r.score.toFixed(1)}, not the ${w.run.score.toFixed(1)} handed in.`
        : `Score ${w.run.score.toFixed(1)}`;
  }
  w.show({ seconds: at, health: healthOf(harm, stray), said });
  $('#player-at').value = k;
  $('#player-n').textContent = `Stroke ${k} of ${w.steps.length}`;
}

$('#player-play').addEventListener('click', () => w && play(!w.playing));
$('#player-at').addEventListener('input', (e) => { if (w) { play(false); go(Number(e.target.value)); } });
$('#player-follow').addEventListener('click', () => w && follow(!w.follow));
// Turning or zooming the head is the viewer's: stop leading the camera.
for (const type of ['pointerdown', 'wheel']) {
  $('#view').parentElement.addEventListener(type, (e) => {
    if (!w || e.target !== $('#view')) return;
    if (atlas.flying) atlas.land();
    if (w.follow) follow(false);
  }, { capture: true, passive: true });
}
