// The detailed scoring of a finished run: what each part of the operation earned, and what every loss of safety was for.
// It is drawn from the result kept with the run (evaluate in score.js), as it was when the run was handed in, so it needs
// no replay and stays what it was when the rules change. The verdict shows it, and so does a dialog, opened from a
// leaderboard, a profile or a replay.
//
// A result comes from whoever handed the run in: numbers are made numbers, and text only ever goes in as text.

import { HEALTH, PROGRESS, RULES, drain, fullAt } from './score.js';
import { load } from './store.js';

const $ = (s) => document.querySelector(s);
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
const words = (v) => String(v ?? '').slice(0, 200);
const pct = (v) => `${Math.round(100 * v)}%`;

function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.filter((k) => k !== null && k !== undefined && k !== ''));
  return e;
}

const HEADINGS = {
  vessels: 'Vessels and nerves', brain: 'Brain', orbit: 'Orbit', dura: 'Dura', stray: 'Bone outside the field',
  'stray-brain': 'Brain outside the field', 'stray-frontal': 'Brain outside the field', 'stray-insula': 'Brain outside the field',
};
const FURTHER = 'Taken too far'; // the guards of an operation (tools/build_compete.py)

/** The result in a shape that can be relied on, or null if there is none to show. */
function tidy(v) {
  if (!v || !Array.isArray(v.zones) || !Array.isArray(v.harm)) return null;
  const c = v.critical;
  return {
    over: v.outcome !== 'completed', score: num(v.score), health: num(v.health), progress: num(v.progress), seconds: num(v.seconds), time: num(v.time_lost),
    zones: v.zones.slice(0, 40).filter(Boolean).map((z) => ({ id: words(z.id), title: words(z.title), about: words(z.about), points: num(z.points), opened: num(z.opened), earned: num(z.earned) })),
    flap: { cm3: num(v.flap?.cm3), earned: num(v.flap?.earned), points: num(v.flap?.points) },
    harm: v.harm.slice(0, 200).filter(Boolean).map((h) => ({ heading: words(h.heading), name: words(h.name), depth: num(h.depth), points: num(h.points) })),
    critical: c && typeof c === 'object' ? { name: words(c.name), how: words(c.how), depth: num(c.depth) } : null,
  };
}

/** Why a run ended with zero, or '' for one that was handed in. */
export function ending(result) {
  const v = tidy(result);
  if (!v || !v.over) return '';
  const why = v.critical ? `${v.critical.name} was ${v.critical.how}${v.critical.depth ? `, ${v.critical.depth.toFixed(1)} mm deep` : ''}.` : 'Safety reached 0.';
  return `${why} That ends a run with a score of zero. Below is what it had earned and lost by then.`;
}

/** The score and what it is the sum of. */
export function headline(result) {
  const v = tidy(result);
  return [el('b', '', v.score.toFixed(1)),
    ...(v.over ? [] : [el('span', '', `Safety ${v.health.toFixed(1)}`), el('span', '', `+ Progress ${v.progress.toFixed(1)}`)]),
    el('span', '', clock(v.seconds))];
}

const row = (title, sub, value, share = null) => {
  const r = el('li', '', el('div', 'sc-line', el('span', '', title), el('span', 'sc-n', value)), sub ? el('small', '', sub) : null);
  if (share !== null) {
    const bar = el('i', 'sc-bar', el('i', ''));
    bar.setAttribute('aria-hidden', 'true');
    bar.firstElementChild.style.width = pct(Math.max(0, Math.min(1, share)));
    r.append(bar);
  }
  return r;
};
const total = (title, value) => el('p', 'sc-total', el('span', '', title), el('span', 'sc-n', value));

/** How far a zone was taken, and how far it takes for all its points, if that is still known. */
function reach(z, op, rules) {
  const now = op.zones.find((o) => o.id === z.id);
  const said = (share, text) => (Math.abs(z.points * Math.min(1, share) - z.earned) <= 0.11 ? text : ''); // not if it was scored otherwise then
  if (z.id === 'dura' && op.dura) return said(z.opened, `${(z.opened * op.dura.full_cm2).toFixed(1)} cm² opened, all points at ${op.dura.full_cm2} cm²`);
  if (z.id === 'piece' && op.piece) return said(z.opened, `${(z.opened * op.piece.full_cm3).toFixed(1)} cm³ in one piece, all points at ${op.piece.full_cm3} cm³`);
  if (z.id === 'whole' && op.whole) {
    const of = op.zones.filter((o) => o.lift).length;
    return `the largest share in one piece was ${Math.round(z.opened * of)} of the ${of} parts, all points for all of them`;
  }
  if (!now) return '';
  const full = fullAt(op, now, rules);
  const short = now.lift && z.earned < z.points - 0.05 ? '. Drilled bone counts only up to the amount lifted in a piece' : '';
  return said(z.opened / full, `${pct(z.opened)} ${now.of === 'brain' ? 'taken' : 'removed'}, all points at ${pct(full)}${short}`);
}

/** Lines that do not add up to what was scored get one more, so that the list does. */
const rest = (left, sign, many = false) => (Math.abs(left) < 0.05 ? null
  : row(Math.abs(left) <= 0.5 ? 'Rounding' : many ? 'Smaller injuries' : 'Not listed with this run', '', `${left > 0 ? sign : sign === '−' ? '+' : '−'}${Math.abs(left).toFixed(1)}`));

/** Both halves of the score, line by line. `rules` are those the run was scored under. */
export function detail(result, op, rules) {
  const v = tidy(result);
  const progress = el('ul', '');
  let earned = 0;
  for (const z of v.zones) {
    earned += z.earned;
    progress.append(row(z.title, [z.about, reach(z, op, rules)].filter(Boolean).map((t) => t[0].toUpperCase() + t.slice(1)).join('. '), `${z.earned.toFixed(1)} of ${z.points}`, z.points ? z.earned / z.points : 0));
  }
  if (v.flap.points) {
    const f = v.flap, whole = f.points * Math.min(1, f.cm3 / op.flap.full_cm3);
    earned += f.earned;
    progress.append(row('Bone flap in one piece', `Largest ${f.cm3.toFixed(1)} cm³, all points at ${op.flap.full_cm3} cm³${f.earned < whole - 0.1 ? '. Counted in part, as less than half of the rest was done' : ''}`,
      `${f.earned.toFixed(1)} of ${f.points}`, f.earned / f.points));
  }
  if (!v.over) progress.append(...[rest(v.progress - earned, '')].filter(Boolean));

  const lost = v.time + v.harm.reduce((a, h) => a + h.points, 0), left = v.over ? Math.max(0, HEALTH - lost) : v.health;
  const safety = el('ul', ''), each = drain(op, rules);
  if (v.time) safety.append(row('Time', Math.abs(each * v.seconds / 60 - v.time) <= 0.2 ? `${clock(v.seconds)} at ${each} a minute` : clock(v.seconds), `−${v.time.toFixed(1)}`));
  const groups = new Map();
  for (const h of v.harm) {
    const name = HEADINGS[h.heading] || FURTHER;
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(h);
  }
  const sum = (list) => list.reduce((a, h) => a + h.points, 0);
  for (const [name, list] of [...groups].sort((a, b) => sum(b[1]) - sum(a[1]))) {
    safety.append(el('li', 'sc-group', el('div', 'sc-line', el('span', '', name), list.length > 1 ? el('span', 'sc-n', `−${sum(list).toFixed(1)}`) : null)));
    for (const h of list.sort((a, b) => b.points - a.points)) safety.append(row(h.name, h.depth ? `${h.depth.toFixed(1)} mm deep` : '', `−${h.points.toFixed(1)}`));
  }
  if (!v.harm.length) safety.append(row('No harm done', '', ''));
  if (!v.over && v.health > 0) safety.append(...[rest(HEALTH - lost - v.health, '−', v.harm.length >= 20)].filter(Boolean));

  return [
    el('section', '', el('h3', '', 'Progress'), progress, total(v.over ? 'Earned by then' : 'Progress', `${(v.over ? earned : v.progress).toFixed(1)} of ${PROGRESS}`)),
    el('section', '', el('h3', '', `Safety, from ${HEALTH}`), safety, total(v.over ? 'Left by then' : 'Safety left', `${left.toFixed(1)} of ${HEALTH}`)),
  ];
}

// ---------------------------------------------------------------- the dialog

let ctx = null;   // lent by compete.js: operation, called, whose
let asked = 0;
const box = $('#scoring-dialog');
const seen = new Map(); // run id -> { run, result }: a recording is large, its result is not

export function install(lent) { ctx = lent; }

/**
 * Show the scoring of a finished run. A replay has it at hand (`has`: { run, evidence }); from a list it is fetched, and then there
 * is a way on to the replay.
 */
export async function open(id, has = null) {
  const mine = ++asked;
  $('#scoring-watch').hidden = !!has;
  $('#scoring-watch').onclick = () => { box.close(); location.hash = `#compete/watch/${id}`; };
  $('#scoring-title').textContent = 'Scoring';
  $('#scoring-text').textContent = 'Loading the run.';
  $('#scoring-score').hidden = true;
  $('#scoring-score').replaceChildren();
  $('#scoring-detail').replaceChildren();
  $('#scoring-rules').textContent = '';
  box.classList.remove('over');
  if (!box.open) box.showModal();
  box.scrollTop = 0;
  try {
    let got = has ? { run: has.run, result: has.evidence.result } : seen.get(id);
    if (!got) {
      const { run, evidence } = await load(id);
      seen.set(id, got = { run, result: evidence.result });
    }
    const { run, result } = got, op = await ctx.operation(run.surgery);
    if (mine !== asked) return;
    $('#scoring-title').textContent = ctx.called(run.surgery);
    if (!tidy(result)) { $('#scoring-text').textContent = `${ctx.whose(run)}. No detailed scoring was kept with this run.`; return; }
    $('#scoring-text').textContent = [ctx.whose(run), ending(result)].filter(Boolean).join('. ');
    box.classList.toggle('over', run.outcome !== 'completed');
    $('#scoring-score').replaceChildren(...headline(result));
    $('#scoring-score').hidden = false;
    $('#scoring-detail').replaceChildren(...detail(result, op, run.rules));
    if (run.rules !== RULES[run.surgery]) $('#scoring-rules').textContent = 'Scored under the rules at the time, which have changed since.';
  } catch (err) {
    if (mine === asked) $('#scoring-text').textContent = `The scoring could not be loaded: ${err.message}.`;
  }
}
export function close() { asked++; if (box.open) box.close(); }

$('#scoring-close').addEventListener('click', close);
$('#scoring-done').addEventListener('click', close);
box.addEventListener('click', (e) => { if (e.target === box) close(); });
box.addEventListener('keydown', (e) => e.stopPropagation()); // or the head behind it takes the keys
