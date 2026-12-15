// The arena harness: what an agent uses to operate the atlas, and what records the attempt.
//
// arena/server.py adds this script to the page; nothing in src/ knows about it. It is idle
// unless the address carries ?attempt=N. Then, once the atlas has loaded, it puts all bone and
// structures back, switches the craniotome to advanced mode, and exposes `window.arena`.
//
// Everything an agent does goes through the same door a person's hand does: pointer, wheel and
// key events on the page, and clicks on its buttons. The harness never calls the bone tools
// itself. What it adds is timing (a press can be held, a drag can curve), a video of the
// attempt, and at the end a "product" for the evaluator: the tool log, the volume of removed
// bone, and pictures from fixed viewpoints.
//
// Coordinates are in screenshot pixels: the picture the agent sees is SHOT_WIDTH pixels wide
// whatever the real size of the page, and the harness converts.

const params = new URLSearchParams(location.search);
const ATTEMPT = params.get('attempt');
const SHOT_WIDTH = Number(params.get('shot')) || 800;
const MAX_ACTIONS = 600;      // pointer actions in one attempt
const MAX_STROKE_MS = 20000;  // one press-drag-release
const FPS = 20;
const VIDEO_WIDTH = 960;

const $ = (s) => document.querySelector(s);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const canvas = $('#view');
const stage = $('#stage');

const run = {
  attempt: ATTEMPT, started: null, t0: 0, actions: [], finished: false, caption: '', step: 0,
  cursor: null, reloads: 0, recorder: null, chunks: [], recording: false, lastFrame: 0,
};

// ---------------------------------------------------------------- coordinates

const scale = () => window.innerWidth / SHOT_WIDTH;
const toClient = (x, y) => [x * scale(), y * scale()];
const viewport = () => ({ shot: [SHOT_WIDTH, Math.round(window.innerHeight / scale())], page: [window.innerWidth, window.innerHeight] });
function stageBox() {
  const r = stage.getBoundingClientRect(), s = scale();
  return [Math.round(r.left / s), Math.round(r.top / s), Math.round(r.right / s), Math.round(r.bottom / s)];
}

// ---------------------------------------------------------------- video
//
// The 3D canvas is copied to a second canvas with the cursor, the tool and a caption drawn on
// top, and that one is recorded. It records only while something is happening, so the video is
// the attempt without the pauses in which the agent is thinking.

const film = document.createElement('canvas');
const fctx = film.getContext('2d');

function sizeFilm() {
  const w = VIDEO_WIDTH, h = 2 * Math.round(w * canvas.clientHeight / Math.max(1, canvas.clientWidth) / 2);
  if (film.width !== w || film.height !== h) { film.width = w; film.height = h; }
}

function drawFrame(force = false) {
  const now = performance.now();
  if (!force && now - run.lastFrame < 1000 / FPS) return;
  run.lastFrame = now;
  const atlas = window.atlas;
  // The page moves the camera once per animation frame, and a page nobody is looking at gets
  // very few of those. Do the same step here, so a drag turns the head at the speed it was made.
  if (atlas.controls.enabled) atlas.controls.update();
  atlas.renderNow();
  const w = film.width, h = film.height, k = w / canvas.clientWidth;
  fctx.fillStyle = '#12161c';
  fctx.fillRect(0, 0, w, h);
  fctx.drawImage(canvas, 0, 0, w, h);
  const r = canvas.getBoundingClientRect();
  // The burr's ring, as the page shows it.
  const ring = $('#tool-overlay circle');
  if (ring && ring.getAttribute('visibility') !== 'hidden') {
    fctx.strokeStyle = 'rgba(255,255,255,0.9)';
    fctx.lineWidth = 1.5;
    fctx.beginPath();
    fctx.arc(Number(ring.getAttribute('cx')) * k, Number(ring.getAttribute('cy')) * k, Number(ring.getAttribute('r')) * k, 0, 2 * Math.PI);
    fctx.stroke();
  }
  if (run.cursor) {
    const x = (run.cursor.x - r.left) * k, y = (run.cursor.y - r.top) * k;
    fctx.strokeStyle = run.cursor.down ? '#ffd24a' : 'rgba(255,255,255,0.85)';
    fctx.lineWidth = 2;
    fctx.beginPath();
    fctx.moveTo(x - 9, y); fctx.lineTo(x - 3, y); fctx.moveTo(x + 3, y); fctx.lineTo(x + 9, y);
    fctx.moveTo(x, y - 9); fctx.lineTo(x, y - 3); fctx.moveTo(x, y + 3); fctx.lineTo(x, y + 9);
    fctx.stroke();
  }
  const tool = atlas.state.tool === 'burr' ? `burr ${atlas.state.burrRadius * 2} mm` : atlas.state.tool === 'craniotome' ? 'craniotome' : 'no tool';
  const secs = Math.round((performance.now() - run.t0) / 1000);
  const head = `Attempt ${run.attempt}   action ${run.step}   ${tool}   ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`;
  fctx.font = '600 15px system-ui, sans-serif';
  fctx.fillStyle = 'rgba(10,13,18,0.72)';
  fctx.fillRect(0, 0, fctx.measureText(head).width + 24, 28);
  fctx.fillStyle = '#e8edf3';
  fctx.fillText(head, 12, 19);
  const tip = $('#tooltip');
  const foot = [run.caption, tip && !tip.hidden ? tip.textContent : ''].filter(Boolean).join('   |   ');
  if (foot) {
    fctx.font = '14px system-ui, sans-serif';
    const text = foot.length > 130 ? `${foot.slice(0, 129)}…` : foot;
    fctx.fillStyle = 'rgba(10,13,18,0.72)';
    fctx.fillRect(0, h - 28, fctx.measureText(text).width + 24, 28);
    fctx.fillStyle = '#e8edf3';
    fctx.fillText(text, 12, h - 9);
  }
}

function startRecorder() {
  sizeFilm();
  drawFrame(true);
  const type = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find((t) => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(film.captureStream(FPS), { mimeType: type, videoBitsPerSecond: 2_500_000 });
  rec.ondataavailable = (e) => { if (e.data.size) run.chunks.push(e.data); };
  rec.start(1000);
  rec.pause();
  run.recorder = rec;
}
function rolling(on) {
  const rec = run.recorder;
  if (!rec || rec.state === 'inactive') return;
  if (on && rec.state === 'paused') rec.resume();
  if (!on && rec.state === 'recording') rec.pause();
  run.recording = on;
}
/** Keep the picture on screen for a moment, so a result can be seen before the next action. */
async function linger(ms) {
  for (const end = performance.now() + ms; performance.now() < end;) { drawFrame(); await sleep(1000 / FPS); }
}

// ---------------------------------------------------------------- what the page says back

function toolName() { return window.atlas.state.tool === 'pointer' ? 'off' : window.atlas.state.tool; }

function compact(e) {
  const out = { type: e.type };
  if (e.type === 'stroke') {
    out.tool = e.tool;
    if (e.size) out.burr_mm = e.size;
    out.bone_mm3 = e.removed;
    if (e.freed) out.came_free_mm3 = e.freed;
    if (e.blocked) out.stopped_by_thick_bone = true;
    out.touched = e.contacts.map((c) => ({ name: c.name, kind: c.kind, depth_mm: c.depth, displayed: c.shown }));
  } else {
    for (const k of ['tool', 'reason', 'what', 'advanced', 'shown', 'hidden']) if (k in e) out[k] = e[k];
  }
  return out;
}

function report(extra = {}) {
  const a = window.atlas, tip = $('#tooltip');
  return {
    ...extra,
    tool: toolName(),
    ...(a.state.tool === 'burr' ? { burr_mm: a.state.burrRadius * 2 } : {}),
    message: tip && !tip.hidden ? tip.textContent : undefined,
    tool_log: $('#log-out').textContent,
    actions_used: run.actions.length,
    minutes_used: run.started ? Math.round((Date.now() - run.started) / 6000) / 10 : 0,
    screen: viewport(),
    ...(document.hidden ? { warning: 'The page is hidden: timing and video may be off. Show the Browser pane.' } : {}),
  };
}

function record(kind, detail, result) {
  run.actions.push({ i: run.actions.length + 1, t: Math.round((performance.now() - run.t0) / 100) / 10, kind, ...detail, result });
}

function guard() {
  if (!run.started) throw new Error('The arena is still loading. Try again in a second.');
  if (run.finished) throw new Error('This attempt has been handed in. Nothing more can be done in it.');
  if (run.actions.length >= MAX_ACTIONS) throw new Error(`The limit of ${MAX_ACTIONS} actions is used up. Call arena.finish().`);
}

// ---------------------------------------------------------------- pointer, wheel, keys

/**
 * The page can change size between a screenshot and the stroke planned on it (the person
 * watching drags a divider), and every coordinate read off the picture is then wrong. So a
 * stroke has to say what size of screenshot its points were read from, and is refused if the
 * page no longer matches.
 */
function sameScreen(shot) {
  const now = viewport().shot;
  if (!Array.isArray(shot) || shot.length !== 2) {
    throw new Error(`Say which screenshot the points were read from: {shot: [width, height]}. A screenshot taken now would be ${now[0]}x${now[1]}.`);
  }
  if (Math.abs(shot[0] - now[0]) > 1 || Math.abs(shot[1] - now[1]) > 2) {
    throw new Error(`The page has changed size since that screenshot (${shot[0]}x${shot[1]}): it is now ${now[0]}x${now[1]}. Take a new screenshot and read the points again.`);
  }
}

function fire(type, x, y, o = {}) {
  const init = {
    bubbles: true, cancelable: true, composed: true, view: window, clientX: x, clientY: y, screenX: x, screenY: y,
    pointerId: 1, pointerType: 'mouse', isPrimary: true,
    button: type === 'pointermove' ? -1 : (o.button || 0),
    buttons: o.down ? (o.button === 2 ? 2 : 1) : 0,
    shiftKey: !!o.shift, ctrlKey: !!o.ctrl, altKey: false,
  };
  // A real mouse is captured by the view from the press to the release, wherever it goes in
  // between. The release has to reach the view too: sent to a toolbar the pointer happens to be
  // over, the view never learns the button came up and turns the head with every move after.
  const under = document.elementFromPoint(x, y);
  const target = under === canvas || o.down || type === 'pointerup' ? canvas : (under || canvas);
  target.dispatchEvent(new PointerEvent(type, init));
  run.cursor = { x, y, down: !!o.down };
}

function cameraKey() {
  const c = window.atlas.camera;
  return [...c.position.toArray(), ...c.up.toArray(), ...window.atlas.controls.target.toArray()].map((v) => v.toFixed(2)).join();
}

/**
 * Press, drag and release. `points` is [[x, y], [x, y, holdMs], ...] in screenshot pixels: the
 * press is at the first, the release at the last, and a third number holds the pointer still
 * at that point for so many milliseconds before moving on.
 */
async function stroke(points, opts = {}) {
  guard();
  sameScreen(opts.shot);
  if (!Array.isArray(points) || !points.length || points.some((p) => !Array.isArray(p) || !Number.isFinite(p[0]) || !Number.isFinite(p[1]))) {
    throw new Error('stroke(points): points is a list of [x, y] or [x, y, holdMs] in screenshot pixels.');
  }
  const speed = Math.min(600, Math.max(20, opts.speed || 140)) * scale();           // client px per second
  const button = opts.button === 'right' ? 2 : 0;
  const o = { button, shift: !!opts.shift };
  const pts = points.map(([x, y, hold]) => [...toClient(x, y), Math.max(0, hold || 0)]);
  const under = document.elementFromPoint(pts[0][0], pts[0][1]);
  if (under !== canvas) {
    const what = under ? (under.closest('[id]') || under).id || under.tagName.toLowerCase() : 'nothing';
    throw new Error(`That stroke starts at (${points[0][0]}, ${points[0][1]}), over the page's own controls (${what}), not over the 3D view. Nothing was done and no action was used. Start strokes on the view.`);
  }
  const a = window.atlas, n0 = a.log.events.length, cam0 = cameraKey();
  const began = performance.now();
  run.step++;
  if (opts.note) run.caption = String(opts.note);
  rolling(true);
  const over = () => performance.now() - began > MAX_STROKE_MS;
  const hold = async (ms) => {
    for (const end = performance.now() + ms; performance.now() < end && !over();) { drawFrame(); await sleep(16); }
  };
  let [x, y] = pts[0];
  fire('pointermove', x, y);
  await sleep(40);
  fire('pointerdown', x, y, { ...o, down: true });
  drawFrame(true);
  await hold(pts[0][2]);
  for (let k = 1; k < pts.length && !over(); k++) {
    const [tx, ty, th] = pts[k];
    const dist = Math.hypot(tx - x, ty - y);
    const steps = Math.max(1, Math.ceil(dist / (speed * 0.016)));
    const sx = x, sy = y, t0 = performance.now(), dur = dist / speed * 1000;
    for (let s = 1; s <= steps; s++) {
      // Keep to the clock rather than to the step count, so a slow page does not stretch the stroke.
      const f = Math.min(1, Math.max(s / steps, dur ? (performance.now() - t0) / dur : 1));
      x = sx + (tx - sx) * f; y = sy + (ty - sy) * f;
      fire('pointermove', x, y, { ...o, down: true });
      drawFrame();
      if (f >= 1) break;
      await sleep(16);
    }
    await hold(th);
  }
  fire('pointerup', x, y, o);
  await sleep(60); // the page saves and tidies up after a stroke
  drawFrame(true);
  const events = a.log.events.slice(n0).map(compact);
  const did = events.some((e) => e.type === 'stroke' || e.type === 'refused') ? 'tool'
    : cameraKey() !== cam0 ? 'view moved' : 'nothing';
  const result = report({ did, events, cut_short: over() || undefined });
  record('stroke', { points, opts: { ...opts, note: undefined, shot: undefined }, ms: Math.round(performance.now() - began) }, { did, events });
  await linger(450);
  rolling(false);
  return result;
}

/** Move the pointer without pressing, and say what the page shows there. */
async function hover(x, y, shot) {
  guard();
  sameScreen(shot);
  const [cx, cy] = toClient(x, y);
  fire('pointermove', cx - 2, cy - 2);
  await sleep(30);
  fire('pointermove', cx, cy);
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  await sleep(60);
  const ring = $('#tool-overlay circle');
  const css = canvas.style.cursor;
  return report({
    cursor: css === 'crosshair' ? 'crosshair (the tool can work here)' : css === 'not-allowed' ? 'no-entry (the craniotome cannot start here)' : 'plain',
    burr_ring_radius_px: ring && ring.getAttribute('visibility') !== 'hidden' ? Math.round(Number(ring.getAttribute('r')) / scale() * 10) / 10 : undefined,
  });
}

/** Zoom about the centre of the view, about a tenth per step: steps > 0 zooms in. */
async function zoom(steps) {
  guard();
  const r = canvas.getBoundingClientRect();
  const n = Math.min(30, Math.abs(Math.round(steps)));
  run.step++;
  rolling(true);
  for (let k = 0; k < n; k++) {
    // A pinch on a trackpad arrives as a wheel event with Ctrl held.
    canvas.dispatchEvent(new WheelEvent('wheel', {
      bubbles: true, cancelable: true, view: window, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2,
      deltaY: steps > 0 ? -360 : 360, deltaMode: 0, ctrlKey: true,
    }));
    drawFrame(true);
    await sleep(50);
  }
  await linger(300);
  rolling(false);
  record('zoom', { steps }, {});
  return report({ did: 'zoom' });
}

const KEYS = { esc: 'Escape', escape: 'Escape', k: 'k', b: 'b', z: 'z', v: 'v', m: 'm' };
async function key(name) {
  guard();
  const k = KEYS[String(name).toLowerCase()];
  if (!k) throw new Error(`key(name): one of ${Object.keys(KEYS).join(', ')}.`);
  const n0 = window.atlas.log.events.length;
  document.body.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
  await after();
  const events = window.atlas.log.events.slice(n0).map(compact);
  record('key', { key: k }, { events });
  return report({ did: `key ${k}`, events });
}

/** Let the page redraw after a button press, and put a moment of it in the video. */
async function after() {
  run.step++;
  rolling(true);
  await sleep(80);
  // A view button flies the camera there over about half a second, a step per animation frame.
  // Wait until it has stopped, however slowly the frames come.
  await linger(500);
  const a = window.atlas;
  for (let same = 0, last = '', tries = 0; (same < 2 || a.flying) && tries < 12; tries++) {
    await Promise.race([new Promise((r) => requestAnimationFrame(r)), sleep(400)]);
    // If the frames are not coming (the page is in the background), the camera would sit still
    // and look settled with the move still ahead of it. Finish the move here instead.
    if (a.flying && tries >= 3) { a.land(); a.controls.update(); a.renderNow(); }
    const now = cameraKey();
    same = now === last ? same + 1 : 0;
    last = now;
    drawFrame(true);
  }
  await linger(200);
  rolling(false);
}

async function press(el, what) {
  guard();
  if (!el) throw new Error(`No such control: ${what}`);
  const n0 = window.atlas.log.events.length;
  el.click();
  await after();
  const events = window.atlas.log.events.slice(n0).map(compact);
  record('button', { what }, { events });
  return report({ did: what, events });
}

const TOOLS = { off: 'pointer', pointer: 'pointer', craniotome: 'craniotome', burr: 'burr' };
function tool(name) {
  const v = TOOLS[String(name).toLowerCase()];
  if (!v) throw new Error('tool(name): off, craniotome or burr.');
  return press($(`#tool button[data-v="${v}"]`), `tool ${name}`);
}
async function burrSize(mm) {
  guard();
  const el = $('#burr-size');
  const v = Math.round(Number(mm));
  if (!(v >= Number(el.min) && v <= Number(el.max))) throw new Error(`burrSize(mm): a whole number from ${el.min} to ${el.max}.`);
  el.value = String(v);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  record('burr size', { mm: v }, {});
  return report({ did: `burr size ${v} mm` });
}
const LAYERS = ['bone', 'dura', 'brain', 'ventricles', 'nerves', 'vessels'];
function layer(name, on) {
  if (!LAYERS.includes(name)) throw new Error(`layer(name, on): name is one of ${LAYERS.join(', ')}.`);
  const el = $(`#layer-${name}`);
  if (el.checked === !!on) return Promise.resolve(report({ did: `layer ${name} already ${on ? 'on' : 'off'}` }));
  return press(el, `layer ${name} ${on ? 'on' : 'off'}`);
}
const VIEW_NAMES = ['anterior', 'posterior', 'left', 'right', 'superior', 'inferior', 'home'];
function view(name) {
  if (!VIEW_NAMES.includes(name)) throw new Error(`view(name): one of ${VIEW_NAMES.join(', ')}.`);
  return press($(`#views button[data-view="${name}"]`), `view ${name}`);
}
function undo() {
  if ($('#btn-undo').disabled) return Promise.resolve(report({ did: 'nothing to undo' }));
  return press($('#btn-undo'), 'undo');
}
function note(text) { run.caption = String(text || '').slice(0, 200); return 'ok'; }

function state() {
  const a = window.atlas;
  return report({
    attempt: run.attempt,
    advanced_craniotome: a.state.advanced,
    layers: Object.fromEntries(LAYERS.map((n) => [n, $(`#layer-${n}`).checked])),
    stage_box: stageBox(),
    limits: { actions: MAX_ACTIONS, stroke_ms: MAX_STROKE_MS },
    finished: run.finished,
  });
}

// ---------------------------------------------------------------- handing the attempt in

async function save(name, body) {
  const res = await fetch(`/arena/save?attempt=${encodeURIComponent(run.attempt)}&name=${encodeURIComponent(name)}`, { method: 'POST', body });
  if (!res.ok) throw new Error(`Could not save ${name}: ${res.status}`);
}

/** Put the camera somewhere by bearing: az 90 is the patient's right side, 0 the front; el is up. */
function lookFrom(target, az, el, dist) {
  const a = window.atlas, d = Math.PI / 180;
  const dir = [-Math.sin(az * d) * Math.cos(el * d), Math.sin(el * d), Math.cos(az * d) * Math.cos(el * d)];
  a.controls.target.set(target[0], target[1], target[2]);
  a.camera.position.set(target[0] + dir[0] * dist, target[1] + dir[1] * dist, target[2] + dir[2] * dist);
  a.camera.up.set(0, 1, 0);
  a.camera.lookAt(a.controls.target);
  a.controls.update();
}

async function picture() {
  drawPlain();
  return new Promise((resolve) => plain.toBlob(resolve, 'image/png'));
}
const plain = document.createElement('canvas');
function drawPlain() {
  window.atlas.renderNow();
  plain.width = 1100;
  plain.height = Math.round(1100 * canvas.clientHeight / canvas.clientWidth);
  const c = plain.getContext('2d');
  c.fillStyle = '#12161c';
  c.fillRect(0, 0, plain.width, plain.height);
  c.drawImage(canvas, 0, 0, plain.width, plain.height);
}

function setLayers(want) {
  for (const n of LAYERS) { const el = $(`#layer-${n}`); if (el.checked !== want[n]) el.click(); }
}

async function finish(comment = '') {
  guard();
  run.finished = true;
  const a = window.atlas;
  document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  if (a.state.tool !== 'pointer') $('#tool button[data-v="pointer"]').click();
  await sleep(300); // the page saves cuts a moment after the last stroke
  const ended = new Date();
  const snap = a.carve.snapshot();
  const build = await (await fetch('/arena/build')).json().catch(() => null);
  const layersAtEnd = Object.fromEntries(LAYERS.map((n) => [n, $(`#layer-${n}`).checked]));
  const product = {
    arena: 1, task: 'pterional craniotomy', side: 'right', attempt: run.attempt, build,
    started: run.started.toISOString(), ended: ended.toISOString(), seconds: Math.round((ended - run.started) / 1000),
    comment: String(comment).slice(0, 4000), reloads: run.reloads, screen: viewport(),
    final: { layers: layersAtEnd, advanced: a.state.advanced },
    log: { summary: a.log.summary(), events: JSON.parse(JSON.stringify(a.log.events)) },
    actions: run.actions,
    carve: snap ? { voxel: snap.voxel, size: snap.size, min: snap.min, box: snap.box, file: 'carve.bin', bytes: snap.data.length } : null,
  };

  // The closing shots: every structure that is on by default, then the bone alone.
  const all = Object.fromEntries(LAYERS.map((n) => [n, true]));
  const boneOnly = { ...all, dura: false, brain: false, ventricles: false, nerves: false, vessels: false };
  const b = a.carve.bounds;
  const centre = snap ? [(b.min.x + b.max.x) / 2, (b.min.y + b.max.y) / 2, (b.min.z + b.max.z) / 2] : [-60, 10, 30];
  const pictures = {};
  run.cursor = null;
  run.step++;
  setLayers(all);
  rolling(true);
  run.caption = 'Finished: the result, all structures shown';
  for (let k = 0; k <= 70; k++) { lookFrom(centre, 140 - 110 * k / 70, 12, 330); drawFrame(true); await sleep(1000 / FPS); }
  run.caption = 'Finished: the result, bone only';
  setLayers(boneOnly);
  for (let k = 0; k <= 70; k++) { lookFrom(centre, 30 + 110 * k / 70, 12, 330); drawFrame(true); await sleep(1000 / FPS); }
  await linger(500);
  rolling(false);

  const shots = [
    ['lateral', all, [0, -8, 0], 90, 0, 600],
    ['surgical', all, centre, 62, 22, 250],
    ['surgical-bone', boneOnly, centre, 62, 22, 250],
    ['lateral-bone', boneOnly, centre, 90, 0, 250],
    ['along-ridge-bone', boneOnly, centre, 78, 2, 190],
    ['from-above-bone', boneOnly, centre, 80, 55, 250],
  ];
  for (const [name, layers, target, az, el, dist] of shots) {
    setLayers(layers);
    lookFrom(target, az, el, dist);
    await sleep(30);
    pictures[name] = await picture();
  }
  setLayers(layersAtEnd);
  lookFrom(centre, 62, 22, 250);
  a.renderNow();

  const video = await new Promise((resolve) => {
    const rec = run.recorder;
    rec.onstop = () => resolve(new Blob(run.chunks, { type: 'video/webm' }));
    if (rec.state === 'paused') rec.resume();
    rec.stop();
  });
  product.video = { file: 'video.webm', bytes: video.size };
  product.pictures = Object.keys(pictures).map((n) => `view-${n}.png`);
  if (snap) await save('carve.bin', snap.data);
  for (const [n, blob] of Object.entries(pictures)) await save(`view-${n}.png`, blob);
  await save('video.webm', video);
  await save('product.json', JSON.stringify(product));
  badge.textContent = `Arena  attempt ${run.attempt}  handed in`;
  badge.classList.add('done');
  return {
    handed_in: true, attempt: run.attempt, folder: `arena/runs/${/^\d+$/.test(run.attempt) ? run.attempt.padStart(2, '0') : run.attempt}`,
    video_mb: Math.round(video.size / 1e5) / 10, strokes: product.log.summary.strokes, actions: run.actions.length,
  };
}

// ---------------------------------------------------------------- start

const HELP = `arena: operate the atlas. Coordinates are pixels of the screenshot you are looking at.
  await arena.state()                      tool, layers, tool log, screen size
  await arena.view('right')                anterior posterior left right superior inferior home
  await arena.stroke([[x,y],[x,y,ms],...], {shot: [w,h]})
                                           press at the first point, drag through the rest, release; a third number holds still there (ms)
                                           shot (required): the size of the screenshot the points were read from
                                           more options: speed: px per second (140), button: 'right' (pan), shift: true (spin in plane), note: 'caption'
                                           with a tool on and the press on the head it uses the tool; otherwise it turns the head
  await arena.hover(x, y, [w,h])           cursor and burr ring at a point, without pressing
  await arena.zoom(steps)                  about a tenth per step toward the centre of the view; negative zooms out. Pan with a right-button stroke
  await arena.tool('burr')                 off, craniotome, burr
  await arena.burrSize(6)                  2 to 16 mm
  await arena.layer('dura', false)         bone dura brain ventricles nerves vessels
  await arena.undo()                       take back the last stroke
  await arena.key('m')                     show or hide the small arteries, veins and nerves (hidden at the start)
  arena.note('text')                       caption for the video
  await arena.finish('what I did')         hand the attempt in: stops the recording and saves everything`;

const badge = document.createElement('div');
badge.id = 'arena-badge';
const style = document.createElement('style');
style.textContent = `#arena-badge{position:fixed;left:50%;top:6px;transform:translateX(-50%);z-index:50;padding:3px 10px;border-radius:10px;
  font:600 11px system-ui,sans-serif;letter-spacing:.02em;color:#fff;background:#b3261e;opacity:.92;pointer-events:none}
  #arena-badge.done{background:#2e7d32}
  /* Keep the page's own cards out of the way of the head: nothing on them is needed that arena.state() does not return. */
  body.arena #section{display:none}
  body.arena #info{transform:scale(.6);transform-origin:top left;opacity:.92}`;

async function begin() {
  while (!(window.atlas && window.atlas.carve && !$('#loading'))) await sleep(100);
  const a = window.atlas;
  const loads = `arena-loads-${ATTEMPT}`;
  run.reloads = Number(sessionStorage.getItem(loads) || 0);
  sessionStorage.setItem(loads, String(run.reloads + 1));
  // A clean head: every structure and all bone back, nothing to undo, an empty log.
  $('#restore-all').click();
  if (a.state.tool !== 'pointer') $('#tool button[data-v="pointer"]').click();
  a.log.clear();
  if ($('#tool-advanced').checked) $('#tool-advanced').click();
  $('#tool-advanced').click(); // the log now opens with: mode, advanced true
  a.state.undo.length = 0;
  $('#btn-undo').disabled = true;
  $('#app').classList.add('no-sidebar'); // the head gets the whole width; layers are switched with arena.layer()
  window.dispatchEvent(new Event('resize'));
  document.head.appendChild(style);
  document.body.classList.add('arena');
  document.body.appendChild(badge);
  badge.textContent = `Arena  attempt ${ATTEMPT}  recording`;
  await sleep(200);
  run.started = new Date();
  run.t0 = performance.now();
  startRecorder();
  window.arena = { help: HELP, state, stroke, hover, zoom, key, tool, burrSize, layer, view, undo, note, finish };
}

if (ATTEMPT) begin();
else window.arena = { help: 'Open this page with ?attempt=N to start an attempt.' };
