// Playing a finished run back on the head at the speed it was made: the camera goes where the
// surgeon's did, the bone goes as the tool passes over it, and the clock and the two bars run as
// they did. Whoever is watching can play it faster, pass over the pauses, go to any moment, turn the head themselves,
// and stop it to cut the head in cross-section as it is at that moment.

import * as THREE from 'three';
import { HEALTH, damage, strayBone, unharmed, healthAt, progressOf, evaluate, disaster, RULES } from './score.js';
import { apply, read } from './film.js';
import { Wear } from './wear.js';

const $ = (s) => document.querySelector(s);
const atlas = window.atlas;
const ELSEWHERE = 0.6; // points by which a recording may differ from the score that was handed in
const IDLE = 2500;     // ms without anything moving that counts as a pause
const LEAD = 400;      // ms of a pause still shown at either end of it
const PASS = 700;      // ms it takes to pass over the rest
const REJOIN = 400;    // ms for the camera to go back to the surgeon's view

let w = null; // what is being watched
let speed = 1, skipping = true;
export const watching = () => !!w;
const clock = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`;

/** `show` and `scoring` are compete.js's: one draws the clock and the two bars, the other opens the detailed scoring. */
export function open({ run, evidence, op, show, layers, scoring }) {
  const film = read(evidence, atlas.carve);
  if (!film.cam.length) throw new Error('its movements were not recorded');
  const { steps } = film;
  // `k` strokes are done, `wear` is the one under way, `t` is the moment shown and `at` the one to show.
  w = {
    run, op, show, scoring, resume: false, told: false, names: layers, ...film, bars: film.health, k: 0, wear: null, t: -1, at: 0, end: Math.max(run.seconds * 1000, steps[steps.length - 1].to),
    follow: true, rejoin: null, playing: false, then: 0, left: HEALTH, progress: 0, verdict: '', shown: '', set: null, frame: 0,
  };
  w.pauses = pauses();
  if (atlas.flying) atlas.land();
  atlas.state.locked = true;
  atlas.carve.clear(atlas.renderer);
  atlas.torn.clear(atlas.renderer);
  atlas.resect.clear(atlas.renderer);
  atlas.pial.clear(atlas.renderer);
  atlas.coag.clear();
  atlas.refreshVisibility();
  atlas.syncCarve();
  const bar = $('#player-at');
  bar.max = w.end;
  bar.value = 0;
  $('#player-scrubber').style.setProperty('--pct', '0%');
  follow(true);
  w.rejoin = null;
  play(true);
  w.then = performance.now() + 600; // a moment to see the head whole
  w.frame = requestAnimationFrame(frame);
  // On a cross-section the moment stands still and the camera is the viewer's.
  atlas.hooks.section = (on) => {
    if (!w || !on) return;
    w.resume ||= w.follow;
    play(false);
    if (w.follow) follow(false);
  };
}

export function close() {
  if (!w) return;
  cancelAnimationFrame(w.frame);
  w = null;
  atlas.hooks.section = null;
  atlas.ring(null);
}

/** The stretches in which nothing moved: [{ from, to }]. */
function pauses() {
  const busy = [
    ...w.steps.map((s) => [s.from, s.to]), ...w.cam.map((c) => [c.t - c.glide, c.t]), ...w.layers.map(([t]) => [t, t]), [w.end, w.end],
  ].sort((a, b) => a[0] - b[0]);
  const out = [];
  let end = 0;
  for (const [from, to] of busy) {
    if (from - end > IDLE) out.push({ from: end + LEAD, to: from - LEAD });
    end = Math.max(end, to);
  }
  return out;
}

function play(on) {
  if (on) {
    // The cross-section was for the moment it was stopped at: go on with the whole head, from the surgeon's view if it was that.
    if (atlas.state.section.on) atlas.setSection(false);
    if (w.resume && !w.follow) follow(true);
    w.resume = false;
  }
  if (on && w.at >= w.end) w.at = 0;
  w.playing = on;
  w.then = performance.now();
  const btn = $('#player-play'), label = on ? 'Pause' : 'Play';
  btn.dataset.playing = String(on);
  btn.setAttribute('aria-label', label);
  btn.title = label;
}

function follow(on) {
  w.follow = on;
  w.set = null; // put the surgeon's layers back too
  const btn = $('#player-follow');
  btn.classList.toggle('on', on);
  btn.setAttribute('aria-pressed', String(on));
  w.rejoin = on ? { since: performance.now(), from: here() } : null;
}

function frame(now) {
  if (!w) return;
  w.frame = requestAnimationFrame(frame);
  if (w.playing) {
    // A page that was out of sight goes on from where it was.
    let left = Math.min(250, Math.max(0, now - w.then)) * speed;
    w.then = Math.max(now, w.then);
    while (left > 0 && w.at < w.end) {
      const gap = skipping && w.pauses.find((p) => w.at < p.to);
      if (gap && w.at >= gap.from) {
        const rate = Math.max(1, (gap.to - gap.from) / (PASS * speed)), go = Math.min(left * rate, gap.to - w.at);
        w.at += go; left -= go / rate;
        if (gap.to - w.at < 0.5) w.at = gap.to;
      } else {
        const go = Math.min(left, (gap ? gap.from : w.end) - w.at);
        w.at += go; left -= go;
      }
    }
  }
  try { draw(now); } catch (err) {
    console.error(err);
    w.show({ seconds: w.at / 1000, health: healthAt(w.left, w.at / 1000, w.op, w.run.rules), progress: w.progress, said: `This run cannot be played further: ${err.message}.` });
    cancelAnimationFrame(w.frame);
    return;
  }
  if (w.playing && w.at >= w.end) {
    play(false);
    if (!w.told) { w.told = true; w.scoring(); } // played to the end, not dragged there; once is enough
  }
}

// ---------------------------------------------------------------- the moment shown

/** Show the head as it was at `w.at`. */
function draw(now) {
  if (w.t !== w.at) {
    const { carve } = atlas, size = carve.bounds.clone();
    const cut = bone(w.at);
    if (cut) w.progress = progressOf(w.op, carve, done(), atlas.resect, w.run.rules).progress;
    // The walls of the cut are drawn inside a box round all that is gone: it has to grow along.
    if (cut && (cut === 'stroke' || !size.equals(carve.bounds))) atlas.syncCarve(); else if (cut) atlas.redraw();
    w.t = w.at;
  }
  if (w.follow && atlas.flying) follow(false); // one of the view buttons was used
  if (w.follow) { stand(now); layers(); }
  const tool = w.wear && w.wear.at;
  atlas.ring(tool ? new THREE.Vector3(...tool.a) : null, tool ? w.steps[w.k].r : 0);
  tell();
}

/** Bring bone and dura to time t. Says whether a stroke was begun or ended, or only went on. */
function bone(t) {
  const { carve, torn, resect, pial, renderer } = atlas, { steps } = w;
  let k = 0;
  while (k < steps.length && steps[k].to <= t) k++;
  let changed = '', vessels = false;
  if (k !== w.k || (w.wear && t < steps[k].from)) {
    if (k < w.k) {
      carve.clear(renderer); torn.clear(renderer); resect.clear(renderer); pial.clear(renderer); atlas.coag.clear();
      vessels = true;
      w.k = 0;
    } else if (w.wear && k === w.k) {
      w.wear.to(-1, renderer); // back to before the stroke
    }
    w.wear = null;
    const now = steps.slice(w.k, k);
    apply(carve, renderer, now.map((s) => s.cut));
    apply(torn, renderer, now.map((s) => s.dura));
    apply(resect, renderer, now.map((s) => s.brain)); // brain the burr took: whole at the stroke's end, not as it went
    apply(pial, renderer, now.map((s) => s.pia));
    for (const s of now) if (s.closed.length) { atlas.coag.apply(s.closed); vessels = true; }
    if (now.some((s) => s.dura)) atlas.duraTakes(); // what ran on the dura went with it
    if (vessels) atlas.refreshVisibility();
    w.k = k;
    weigh();
    changed = 'stroke';
  }
  const s = steps[k];
  if (s && s.how && t >= s.from) {
    if (!w.wear) w.wear = new Wear(s, atlas);
    if (w.wear.to(t, renderer)) changed = changed || 'on';
  }
  return changed;
}

/** The strokes that are done, as the tool log has them. */
const done = () => w.strokes.slice(0, w.k ? w.steps[w.k - 1].n : 0);

/** The harm of the strokes that are done, worked out again, and at the end the score. */
function weigh() {
  const { op, run, steps, k } = w;
  const harm = damage(op, done(), run.rules);
  w.left = unharmed(harm, strayBone(op, atlas.carve, atlas.grid, atlas, run.rules));
  w.verdict = '';
  if (k < steps.length) return;
  const r = evaluate(op, { carve: atlas.carve, grid: atlas.grid, resect: atlas.resect, brainGrid: atlas.brainGrid, strokes: w.strokes, seconds: run.seconds, outcome: run.outcome });
  w.verdict = run.outcome === 'critical' ? (harm.critical ? disaster(harm.critical) : 'Safety ran out: score 0')
    : run.rules !== RULES[run.surgery] ? `Score ${run.score.toFixed(1)}, under earlier rules`
    : Math.abs(r.score - run.score) > ELSEWHERE ? `This recording works out to ${r.score.toFixed(1)}, not the ${run.score.toFixed(1)} handed in.`
      : `Score ${run.score.toFixed(1)}`;
}

/** The last of `rows` whose time (by `when`) has come, as an index; -1 if none. */
function upTo(rows, t, when) {
  let lo = 0, hi = rows.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (when(rows[mid]) <= t) lo = mid + 1; else hi = mid; }
  return lo - 1;
}

function tell() {
  const t = w.at, s = w.wear && w.steps[w.k];
  let { left, progress } = w, said = '';
  if (s) {
    // During a stroke the harm is what was noted then; at the end of it stands what was worked out here.
    const h = upTo(w.bars, t, (r) => r[0]);
    if (h >= 0 && w.bars[h][0] >= s.from) left = Math.min(left, w.bars[h][1]);
    said = s.tool === 'burr' ? `Burr, ${Math.round(s.r * 2)} mm` : { bipolar: 'Bipolar', knife: 'Dural knife', aspirator: `Aspirator, ${Math.round(s.r * 2)} mm` }[s.tool] || 'Craniotome';
  } else if (t >= w.end) {
    said = w.verdict;
  } else if (w.playing && skipping) {
    const gap = w.pauses.find((p) => t >= p.from && t < p.to);
    if (gap) {
      const s = Math.round((gap.to - gap.from) / 1000);
      said = `Passing over a ${s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s} s`} pause`;
    }
  }
  let health = healthAt(left, t / 1000, w.op, w.run.rules);
  if (t >= w.end && w.run.outcome === 'critical') health = progress = 0;
  const key = `${Math.floor(t / 1000)}|${health.toFixed(1)}|${progress.toFixed(1)}|${said}|${w.set}`;
  if (key !== w.shown) {
    w.shown = key;
    w.show({ seconds: t / 1000, health, progress, said });
    $('#player-n').textContent = `${clock(t)} / ${clock(w.end)}`;
    $('#player-at').setAttribute('aria-valuetext', `${clock(t)} of ${clock(w.end)}`);
  }
  $('#player-at').value = t;
  $('#player-scrubber').style.setProperty('--pct', `${w.end ? (100 * t / w.end).toFixed(3) : 0}%`);
}

// ---------------------------------------------------------------- the surgeon's view

const m4 = new THREE.Matrix4();
/** A camera pose as what can be blended: which way it looks, at what, from how far. */
function posed({ pos, up, target }) {
  const p = new THREE.Vector3(...pos), to = new THREE.Vector3(...target);
  return { q: new THREE.Quaternion().setFromRotationMatrix(m4.lookAt(p, to, new THREE.Vector3(...up))), target: to, dist: p.distanceTo(to) };
}
const here = () => ({ q: atlas.camera.quaternion.clone(), target: atlas.controls.target.clone(), dist: atlas.camera.position.distanceTo(atlas.controls.target) });
const between = (a, b, f) => ({ q: a.q.clone().slerp(b.q, f), target: a.target.clone().lerp(b.target, f), dist: a.dist + (b.dist - a.dist) * f });

/** Look from where the surgeon did at this moment. */
function stand(now) {
  const i = Math.max(0, upTo(w.cam, w.at, (c) => c.t)), next = w.cam[i + 1];
  const of = (c) => c.posed || (c.posed = posed(c));
  let view = of(w.cam[i]);
  if (next && w.at > next.t - next.glide) view = between(view, of(next), 1 - (next.t - w.at) / next.glide);
  if (w.rejoin) {
    const f = Math.min(1, (now - w.rejoin.since) / REJOIN);
    view = between(w.rejoin.from, view, f * f * (3 - 2 * f));
    if (f >= 1) w.rejoin = null;
  }
  const { camera, controls } = atlas;
  if (view.q.angleTo(camera.quaternion) < 1e-5 && view.target.distanceTo(controls.target) < 1e-3
    && Math.abs(view.dist - camera.position.distanceTo(controls.target)) < 1e-3) return;
  controls.target.copy(view.target);
  camera.position.set(0, 0, 1).applyQuaternion(view.q).multiplyScalar(view.dist).add(view.target);
  camera.up.set(0, 1, 0).applyQuaternion(view.q);
  camera.lookAt(view.target);
  camera.updateMatrixWorld();
  atlas.redraw(false);
}

/** The layers the surgeon had showing. Those the viewer has switched stay until the surgeon's next change. */
function layers() {
  const i = upTo(w.layers, w.at, (r) => r[0]);
  if (i < 0 || i === w.set) return;
  w.set = i;
  for (const l of w.names) if (atlas.state.layers[l] !== w.layers[i][1].includes(l)) $(`#layer-${l}`).click();
}

// ---------------------------------------------------------------- the controls

$('#player-play').addEventListener('click', () => w && play(!w.playing));
const bar = $('#player-at');
bar.addEventListener('input', () => { if (w) { const t = Number(bar.value); play(false); w.at = t; } });
bar.addEventListener('keydown', (e) => {
  const by = { ArrowRight: 5000, ArrowUp: 5000, ArrowLeft: -5000, ArrowDown: -5000 }[e.key];
  if (!w || !by) return;
  e.preventDefault();
  e.stopPropagation();
  w.at = Math.max(0, Math.min(w.end, w.at + by));
});
$('#player-speed').addEventListener('click', (e) => {
  if (!e.target.dataset.v) return;
  speed = Number(e.target.dataset.v);
  for (const b of $('#player-speed').children) b.classList.toggle('on', b === e.target);
});
$('#player-skip').addEventListener('click', () => {
  skipping = !skipping;
  const btn = $('#player-skip');
  btn.classList.toggle('on', skipping);
  btn.setAttribute('aria-pressed', String(skipping));
});
$('#player-follow').addEventListener('click', () => { if (w) { w.resume = false; follow(!w.follow); } });
$('#player-scoring').addEventListener('click', () => { if (w) { play(false); w.scoring(); } });
// Turning or zooming the head is the viewer's: stop leading the camera.
for (const type of ['pointerdown', 'wheel']) {
  $('#view').parentElement.addEventListener(type, (e) => {
    if (w && w.follow && e.target === $('#view')) follow(false);
  }, { capture: true, passive: true });
}
