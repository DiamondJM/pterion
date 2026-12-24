// Profiles (#compete/u/<username>, and #compete/me for the signed-in account): runs one operation
// at a time, human or agent: figures, score over time with best so far, top runs and recent runs.
// Runs scored under earlier rules are listed among recent runs but left out of the figures, chart
// and top runs, as they are left off the leaderboards.

import * as account from './account.js';
import { OPERATIONS, listed } from './score.js';
import * as owner from './owner.js';

const $ = (s) => document.querySelector(s);
const SVG = 'http://www.w3.org/2000/svg';
let ctx = null;              // what compete.js lends: titles, askName, board, fate, agentName
let op = OPERATIONS[0], whose = 'human';
let runs = null, asked = 0;
let viewing = null, own = true, profileUser = null;

function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.filter((k) => k !== null && k !== undefined && k !== false));
  return e;
}
function svg(tag, attrs = {}, ...kids) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...kids);
  return e;
}
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const day = (iso) => {
  const d = new Date(iso), thisYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', ...(thisYear ? {} : { year: 'numeric' }) });
};
const watch = (r, text = 'Watch →') => Object.assign(el('a', 'me-watch', text), { href: `#compete/watch/${r.id}` });
const current = listed; // scored under rules its board still lists

export function install(lent) {
  ctx = lent;
  for (const id of OPERATIONS) {
    const b = el('button', '', ctx.titles[id], el('small', '', 'Right side'));
    b.type = 'button';
    b.dataset.id = id;
    b.setAttribute('role', 'tab');
    b.onclick = () => { op = id; draw(); };
    $('#me-ops').append(b);
  }
  $('#me-who').addEventListener('click', (e) => { if (e.target.dataset.v) { whose = e.target.dataset.v; draw(); } });
  $('#me-rename').onclick = () => ctx.askName({ change: true });
  $('#me-manage').onclick = () => account.manage();
  $('#me-avatar').onclick = () => { if (own) account.manage(); };
  $('#me-copy-link').onclick = async (e) => {
    const u = activeUsername();
    if (!u) return;
    const b = e.currentTarget;
    try { await navigator.clipboard.writeText(account.profileUrl(u)); b.textContent = 'Copied ✓'; } catch { b.textContent = 'Copy failed'; }
    clearTimeout(b._t);
    b._t = setTimeout(() => { b.textContent = 'Copy profile link'; }, 1800);
  };
  $('#me-signout').onclick = async () => { await account.signOut(); location.hash = '#compete'; };
  $('#me-forget').onclick = forget;
  $('#me-site').onclick = () => $('#site').scrollIntoView({ block: 'start', behavior: 'smooth' });
  $('#me-key-new').onclick = newKey;
  $('#me-key-copy').onclick = async (e) => {
    const b = e.currentTarget;
    try { await navigator.clipboard.writeText($('#me-key').dataset.key || ''); b.textContent = 'Copied'; } catch { b.textContent = 'Select and copy it'; }
    setTimeout(() => { b.textContent = 'Copy'; }, 1600);
  };
  account.onChange((m) => {
    if ($('#me-page').hidden || !m.ready) return;
    if (own && m.signedIn) {
      if (m.username && viewing !== m.username) {
        viewing = m.username;
        canonicalHash(m.username);
      }
      head();
    }
  });
}

const activeUsername = () => (own ? account.me.username : profileUser?.username) || null;
function canonicalHash(username) {
  if (!username) return;
  const target = account.profileHash(username);
  if (location.hash !== target) history.replaceState(null, '', location.search + target);
}
function setMode(isOwn) {
  own = isOwn;
  $('#me-page').classList.toggle('public-view', !isOwn);
  $('#site').hidden = $('#me-site').hidden = !isOwn || !account.me.owner;
  $('#me-eyebrow').textContent = isOwn ? 'MY ACCOUNT' : 'SURGEON PROFILE';
  const av = $('#me-avatar');
  av.disabled = !isOwn;
  av.title = isOwn ? 'Change profile picture' : '';
  const whoBtns = $('#me-who').children;
  if (whoBtns[0]) whoBtns[0].textContent = isOwn ? 'You' : 'Human';
  if (whoBtns[1]) whoBtns[1].textContent = isOwn ? 'Your agents' : 'Agents';
}

/** Open a profile: `username` for #compete/u/<username>, or null for #compete/me. */
export async function show(username = null, initialOp = null) {
  const mineNow = ++asked;
  if (initialOp && OPERATIONS.includes(initialOp)) op = initialOp;
  viewing = username || null;
  runs = null;
  profileUser = null;
  const named = !!viewing;
  setMode(!named);
  status(named ? 'Loading profile.' : 'Loading your account.');
  $('#me-name').textContent = viewing || 'My account';
  $('#me-about').textContent = '';
  $('#me-avatar').hidden = true;
  $('#me-copy-link').hidden = true;
  $('#me-page').classList.toggle('signed-out', !named);
  await account.ready;
  if (mineNow !== asked) return;

  const isOwn = !named || (account.me.signedIn && !!account.me.username && account.sameHandle(viewing, account.me.username));
  setMode(isOwn);

  if (!isOwn) {
    $('#me-page').classList.remove('signed-out');
    let fetched;
    try { fetched = await account.profile(viewing); } catch (err) {
      if (mineNow !== asked) return;
      const msg = err.status === 404 ? `No surgeon profile found for "${viewing}".` : `This profile could not be loaded (${err.message}).`;
      status(msg, ['Back to leaderboard', () => { location.hash = '#compete'; }]);
      return;
    }
    if (mineNow !== asked) return;
    profileUser = fetched.user;
    viewing = profileUser.username;
    runs = fetched.runs;
    canonicalHash(profileUser.username);
    pickActiveTab();
    head();
    status('');
    $('#me-page').classList.remove('empty');
    draw();
    return;
  }

  $('#me-page').classList.toggle('signed-out', !account.me.signedIn);
  if (!account.accounts) return status('Accounts are not open on this copy of the site.');
  if (!account.me.signedIn) return status('Sign in to see your runs.', ['Sign in or create an account', () => account.signIn()]);
  if (account.me.error) return status(account.me.error);
  if (account.me.username) {
    viewing = account.me.username;
    canonicalHash(account.me.username);
  }
  head();
  keysShown();
  if (!account.me.username) return status('Choose a username first: your runs are kept under it.', ['Choose a username', () => ctx.askName()]);
  try { runs = await account.myRuns(); } catch (err) {
    if (mineNow === asked) status(`Your runs could not be fetched (${err.message}).`);
    return;
  }
  if (mineNow !== asked) return;
  pickActiveTab();
  status('');
  $('#me-page').classList.remove('empty');
  draw();
  if (account.me.owner) owner.show();
}
function pickActiveTab() {
  if (!runs || !runs.length || runs.some((r) => r.surgery === op && r.player === whose)) return;
  const sameOp = runs.find((r) => r.surgery === op);
  const first = sameOp || runs[0];
  if (first) { op = first.surgery; whose = first.player; }
}
// Sign in, out, or claim username while viewing your own profile (or someone you just signed in as): reload.
account.onChange((m) => {
  if ($('#me-page').hidden || !m.ready) return;
  if (own && (!!runs) !== (m.signedIn && !!m.username)) show(viewing);
  else if (!own && m.signedIn && m.username && viewing && account.sameHandle(viewing, m.username)) show(m.username);
});

function status(text, action) {
  const s = $('#me-status');
  s.hidden = !text;
  const kids = [text];
  if (action) {
    const b = el('button', 'linkish', action[0]);
    b.type = 'button';
    b.onclick = action[1];
    kids.push(' ', b);
  }
  s.replaceChildren(...kids);
  if (text) $('#me-page').classList.add('empty');
}

function head() {
  const av = $('#me-avatar'), copy = $('#me-copy-link');
  if (!own) {
    const u = profileUser;
    if (!u) return;
    av.hidden = false;
    av.replaceChildren(account.avatarEl(u.username, u.avatar, 128, 'account-face me-avatar-face'));
    copy.hidden = false;
    $('#me-name').textContent = u.username;
    $('#me-about').textContent = u.since ? `on the leaderboards since ${day(u.since)}` : '';
    return;
  }
  const m = account.me;
  av.hidden = !m.signedIn;
  if (m.signedIn) av.replaceChildren(account.avatarEl(m.username || m.email, m.image, 128, 'account-face me-avatar-face'));
  copy.hidden = !m.username;
  $('#me-name').textContent = m.username || 'No username yet';
  $('#me-about').textContent = [m.email, m.since && `on the leaderboards since ${day(m.since)}`].filter(Boolean).join(' · ');
  $('#me-rename').textContent = m.username ? 'Change username' : 'Choose a username';
}

// ---------------------------------------------------------------- one operation

function draw() {
  if (!runs) return;
  for (const b of $('#me-ops').children) b.setAttribute('aria-selected', b.dataset.id === op);
  for (const b of $('#me-who').children) b.classList.toggle('on', b.dataset.v === whose);
  const all = runs.filter((r) => r.surgery === op && r.player === whose);           // newest first
  const scored = all.filter(current).sort((a, b) => a.at.localeCompare(b.at));         // oldest first
  tiles(all, scored);
  chart(scored);
  const best = scored.filter((r) => r.outcome === 'completed').sort((a, b) => b.score - a.score || a.seconds - b.seconds).slice(0, 5);
  table($('#me-top'), best, true);
  table($('#me-recent'), all.slice(0, 10), false);
}

function tiles(all, scored) {
  const done = scored.filter((r) => r.outcome === 'completed');
  const best = done.reduce((a, r) => (!a || r.score > a.score ? r : a), null);
  const mean = (rs) => rs.reduce((s, r) => s + r.score, 0) / rs.length;
  const last = scored.slice(-5), before = scored.slice(-10, -5);
  const tile = (label, value, sub) => el('div', 'me-tile', el('span', 'me-tile-label', label), el('b', '', value), el('span', 'me-tile-sub', sub || ''));
  const change = last.length && before.length ? mean(last) - mean(before) : null;
  $('#me-tiles').replaceChildren(
    tile('Runs', String(scored.length), all.length > scored.length ? `and ${all.length - scored.length} under earlier rules` : whose === 'agent' ? (own ? 'by your agents' : 'by their agents') : 'handed in'),
    tile('Best', best ? best.score.toFixed(1) : '–', best ? `${day(best.at)}, in ${clock(best.seconds)}` : 'no completed run yet'),
    tile(`Last ${last.length || 5}, on average`, last.length ? mean(last).toFixed(1) : '–',
      change === null ? (last.length ? 'too few runs to compare' : '') : `${change >= 0 ? '+' : '−'}${Math.abs(change).toFixed(1)} on the ${before.length} before`),
    tile('Ended early', String(scored.length - done.length), scored.length - done.length ? 'a critical event, or safety ran out' : 'none'),
  );
}

/** Each run a dot, in the order handed in; the line is the best score so far. */
function chart(scored) {
  const box = $('#me-chart'), note = $('#me-chart-note');
  note.textContent = scored.length ? `${scored.length} run${scored.length === 1 ? '' : 's'} under the present scoring` : '';
  if (!scored.length) { box.replaceChildren(el('p', 'me-none', `No ${whose === 'agent' ? 'agent ' : ''}runs of the ${ctx.titles[op].toLowerCase()} yet.`)); return; }
  const W = Math.max(320, box.clientWidth || 720), H = 240, L = 34, R = 92, T = 14, B = 30;
  const x = (i) => L + (scored.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (scored.length - 1));
  const y = (v) => T + (1 - v / 100) * (H - T - B);
  const plot = svg('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img', 'aria-label': `Score of each run, oldest first, with the best so far` });
  for (const v of [0, 25, 50, 75, 100]) {
    plot.append(svg('line', { x1: L, x2: W - R + 8, y1: y(v), y2: y(v), class: v ? 'grid' : 'base' }));
    plot.append(svg('text', { x: L - 8, y: y(v) + 3.5, class: 'axis', 'text-anchor': 'end' }, String(v)));
  }
  plot.append(svg('text', { x: L, y: H - 8, class: 'axis' }, 'First run'));
  if (scored.length > 1) plot.append(svg('text', { x: W - R, y: H - 8, class: 'axis', 'text-anchor': 'end' }, `Run ${scored.length}`));

  // The best so far, as steps that rise when a run beats it.
  let best = null, d = '';
  scored.forEach((r, i) => {
    const before = best;
    if (r.outcome === 'completed' && (best === null || r.score > best)) best = r.score;
    if (best === null) return;
    d += before === null ? `M${x(i)},${y(best)}` : `H${x(i)}V${y(best)}`;
  });
  if (d) {
    d += `H${W - R + 8}`;
    plot.append(svg('path', { d, class: 'best' }));
    plot.append(svg('text', { x: W - R + 12, y: y(best) + 4, class: 'best-label' }, `Best ${best.toFixed(1)}`));
  }

  const tip = el('div', 'me-tip');
  tip.hidden = true;
  scored.forEach((r, i) => {
    const over = r.outcome !== 'completed';
    const g = svg('g', { class: `dot${over ? ' over' : ''}`, tabindex: 0 });
    g.append(svg('circle', { cx: x(i), cy: y(r.score), r: 4.5, class: 'mark' }), svg('circle', { cx: x(i), cy: y(r.score), r: 11, class: 'hit' }));
    const say = () => {
      tip.replaceChildren(
        el('b', '', `Run ${i + 1} · ${day(r.at)}`),
        el('span', '', over ? `0 · ${ctx.fate(r)}` : `${r.score.toFixed(1)}: safety ${r.health.toFixed(1)} + progress ${(r.score - r.health).toFixed(1)}`),
        el('span', '', `Took ${clock(r.seconds)}${r.player === 'agent' ? ` · ${ctx.agentName(r)}` : ''}`),
        el('span', 'me-tip-go', 'Click to watch'),
      );
      tip.hidden = false;
      const left = Math.min(Math.max(x(i) - 90, 0), W - 190);
      tip.style.left = `${left}px`;
      tip.style.top = `${Math.max(y(r.score) - 92, 0)}px`;
    };
    g.addEventListener('pointerenter', say);
    g.addEventListener('focus', say);
    g.addEventListener('pointerleave', () => { tip.hidden = true; });
    g.addEventListener('blur', () => { tip.hidden = true; });
    g.addEventListener('click', () => { location.hash = `#compete/watch/${r.id}`; });
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter') location.hash = `#compete/watch/${r.id}`; });
    plot.append(g);
  });
  box.replaceChildren(el('div', 'me-plot', plot, tip));
}

function table(box, rows, ranked) {
  if (!rows.length) { box.replaceChildren(el('p', 'me-none', ranked ? 'No completed run under the present scoring yet.' : 'None yet.')); return; }
  const agents = whose === 'agent';
  const head = el('tr', '', ...[ranked ? '' : 'Date', agents ? 'Agent' : null, 'Score', 'Safety', 'Time', ranked ? 'Date' : '', ''].filter((t) => t !== null)
    .map((t) => el('th', ['Score', 'Safety', 'Time'].includes(t) ? 'num' : '', t)));
  const body = rows.map((r, k) => {
    const over = r.outcome !== 'completed', old = !current(r);
    const tags = [over ? ctx.fate(r) : null, old ? 'earlier scoring' : null].filter(Boolean).join(' · ');
    const tr = el('tr', `${over ? 'over' : ''} ${old ? 'old' : ''}`.trim(),
      el('td', ranked ? 'num rank' : 'date', ranked ? String(k + 1) : day(r.at)),
      agents ? el('td', 'agent', ctx.agentName(r)) : null,
      el('td', 'num score', r.score.toFixed(1), tags ? el('small', 'fate', tags) : null),
      el('td', 'num', over ? '' : r.health.toFixed(1)),
      el('td', 'num', clock(r.seconds)),
      el('td', 'date', ranked ? day(r.at) : ''),
      el('td', 'num me-go', r.film === false ? null : ctx.scoringButton(r), r.film === false ? null : watch(r)));
    tr.addEventListener('click', (e) => { if (!e.target.closest('a, button')) location.hash = `#compete/watch/${r.id}`; });
    return tr;
  });
  box.replaceChildren(el('table', '', el('thead', '', head), el('tbody', '', ...body)));
}

// ---------------------------------------------------------------- agent keys

/** This browser's key, masked, and every key of the account with when it was last used. */
async function keysShown() {
  const kept = await account.keptKey(), code = $('#me-key');
  code.dataset.key = kept ? kept.key : '';
  code.textContent = kept ? `${kept.key.slice(0, 12)}${'•'.repeat(12)}${kept.key.slice(-4)}` : 'No key in this browser yet';
  $('#me-key-copy').hidden = !kept;
  $('#me-key-new').textContent = kept ? 'Replace' : 'Make a key';
  $('#me-key-new').disabled = !account.me.username;
  const list = $('#me-keys');
  if (!account.me.username) { list.replaceChildren(); return; }
  let keys;
  try { keys = await account.agentKeys(); } catch (err) {
    list.replaceChildren(el('li', 'me-none', `The keys could not be listed (${err.message}).`));
    return;
  }
  const here = await account.keptKey();
  list.replaceChildren(...keys.map((k) => {
    const revoke = el('button', 'btn sm', 'Revoke');
    revoke.type = 'button';
    revoke.onclick = () => revokeKey(k, here && here.id === k.id);
    return el('li', '',
      el('div', 'me-key-what', el('strong', '', k.label), here && here.id === k.id ? el('span', 'me-key-here', 'This browser') : null,
        el('small', '', `Made ${day(k.at)} · ${k.used ? `last used ${day(k.used)}` : 'not used yet'}`)),
      revoke);
  }));
}

async function newKey() {
  const replacing = !!(await account.keptKey());
  if (replacing && !confirm('Replacing this browser\'s key stops the old one working, also for an agent operating with it now. Replace it?')) return;
  try { await account.newKey(); } catch (err) { alert(`No key could be made: ${err.message}.`); }
  keysShown();
}

async function revokeKey(k, here) {
  if (!confirm(`Revoke the key made in ${k.label}? Agents given it can no longer hand in runs under your account${here ? ', and this browser makes a new one the next time you copy a prompt' : ''}.`)) return;
  try { await account.revokeKey(k.id); } catch (err) { alert(`The key could not be revoked: ${err.message}.`); }
  keysShown();
}

async function forget() {
  const name = account.me.username || 'your account';
  if (!confirm(`Delete ${name}? This cannot be undone. Your profile, agent keys, and all of your runs and replays will be permanently removed from the leaderboards.`)) return;
  try {
    await account.forget();
    location.hash = '#compete';
    ctx.board();
  } catch (err) { alert(`The account could not be deleted: ${err.message}.`); }
}
