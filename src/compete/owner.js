// For the owner of the site only, on My Account: views by day, and the feedback people sent.
// The score service decides who the owner is (OWNER in its settings) and gives this to nobody
// else. Messages come from strangers: they only ever go in as text.

import * as account from './account.js';

const DAYS = 30;
const SVG = 'http://www.w3.org/2000/svg';
const $ = (s) => document.querySelector(s);
function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.filter((k) => k !== null && k !== undefined));
  return e;
}
function svg(tag, attrs, ...kids) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...kids);
  return e;
}
const many = (n, one) => `${n.toLocaleString()} ${one}${n === 1 ? '' : 's'}`;
const named = (day) => new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' });
const PAGE = { entry: 'the entry page', train: 'Train', compete: 'Compete' };

export async function show() {
  const views = $('#site-views'), box = $('#site-feedback');
  let site;
  try { site = await account.site(); } catch (err) {
    views.replaceChildren(el('p', 'me-none', `Views and feedback could not be fetched (${err.message}).`));
    box.replaceChildren();
    return;
  }
  // Every one of the last days, also those on which nobody came.
  const by = new Map(site.views.map((v) => [v.day, v.n])), now = Date.now();
  const days = Array.from({ length: DAYS }, (_, i) => {
    const day = new Date(now - (DAYS - 1 - i) * 86_400_000).toISOString().slice(0, 10);
    return { day, n: by.get(day) || 0 };
  });
  const sum = (list) => list.reduce((s, d) => s + d.n, 0);
  $('#site-sums').textContent = `${days[DAYS - 1].n.toLocaleString()} today · ${sum(days.slice(-7)).toLocaleString()} in 7 days · ${sum(days).toLocaleString()} in ${DAYS} days · ${site.total.toLocaleString()} in all`;
  views.replaceChildren(chart(days, views.clientWidth || 720), byMonth(site.views));
  feedback(box, site);
}

/** A bar for each day. */
function chart(days, width) {
  const W = Math.max(300, width), H = 170, L = 38, R = 4, T = 12, B = 24;
  const top = scale(Math.max(...days.map((d) => d.n)));
  const step = (W - L - R) / days.length, y = (n) => T + (1 - n / top) * (H - T - B);
  const plot = svg('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img', 'aria-label': `Views on each of the last ${days.length} days` });
  for (const n of [0, top / 2, top]) {
    plot.append(svg('line', { x1: L, x2: W - R, y1: y(n), y2: y(n), class: n ? 'grid' : 'base' }));
    plot.append(svg('text', { x: L - 8, y: y(n) + 3.5, class: 'axis', 'text-anchor': 'end' }, n.toLocaleString()));
  }
  plot.append(svg('text', { x: L, y: H - 6, class: 'axis' }, named(days[0].day)));
  plot.append(svg('text', { x: W - R, y: H - 6, class: 'axis', 'text-anchor': 'end' }, 'Today'));
  const tip = el('div', 'me-tip site-tip');
  tip.hidden = true;
  days.forEach((d, i) => {
    const x = L + i * step + 1, w = step - 2, r = Math.min(3, w / 2, y(0) - y(d.n));
    const g = svg('g', { class: 'day' });
    if (d.n) g.append(svg('path', { class: 'bar', d: `M${x},${y(0)}V${y(d.n) + r}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}V${y(0)}Z` }));
    g.append(svg('rect', { class: 'hit', x: L + i * step, y: T, width: step, height: H - T - B }));
    g.addEventListener('pointerenter', () => {
      tip.replaceChildren(el('b', '', many(d.n, 'view')), el('span', '', named(d.day)));
      tip.style.left = `${Math.min(Math.max(x + w / 2 - 60, 0), W - 120)}px`;
      tip.hidden = false;
    });
    g.addEventListener('pointerleave', () => { tip.hidden = true; });
    plot.append(g);
  });
  return el('div', 'me-plot site-plot', plot, tip);
}
/** A round number at or above n, with a whole half. */
function scale(n) {
  const unit = 10 ** Math.floor(Math.log10(Math.max(n, 10)));
  return [1, 2, 4, 6, 8, 10].map((k) => k * unit).find((v) => v >= n);
}

/** The same as a table, and further back: a line for each month, and one for each day within the last month or so. */
function byMonth(views) {
  const months = new Map();
  for (const v of views) months.set(v.day.slice(0, 7), (months.get(v.day.slice(0, 7)) || 0) + v.n);
  const row = (when, n) => el('tr', '', el('td', '', when), el('td', 'num', n.toLocaleString()));
  const table = (head, rows) => el('table', '', el('thead', '', el('tr', '', el('th', '', head), el('th', 'num', 'Views'))), el('tbody', '', ...rows));
  const month = (m) => new Date(`${m}-01T00:00:00Z`).toLocaleDateString(undefined, { timeZone: 'UTC', month: 'long', year: 'numeric' });
  return el('details', 'site-table', el('summary', '', 'As a table'), el('div', 'me-table',
    table('Month', [...months].map(([m, n]) => row(month(m), n))),
    table('Day', views.slice(0, DAYS).map((v) => row(named(v.day), v.n)))));
}

function feedback(box, site) {
  $('#site-messages').textContent = site.messages > site.feedback.length
    ? `${many(site.messages, 'message')}, the newest ${site.feedback.length} shown` : site.messages ? many(site.messages, 'message') : '';
  if (!site.feedback.length) return box.replaceChildren(el('p', 'me-none', 'No messages yet.'));
  box.replaceChildren(...site.feedback.map((f) => {
    const drop = el('button', 'btn sm', 'Delete');
    drop.type = 'button';
    drop.onclick = async () => {
      if (!confirm('Delete this message? This cannot be undone.')) return;
      drop.disabled = true;
      try { await account.dropFeedback(f.id); } catch (err) { drop.disabled = false; return alert(`The message could not be deleted: ${err.message}.`); }
      show();
    };
    const when = new Date(f.at).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
    return el('article', 'site-message',
      el('p', '', f.message),
      el('footer', '', el('small', '', [when, `from ${PAGE[f.page] || f.page}`, f.browser].filter(Boolean).join(' · '), f.contact ? el('span', '', `Answer to: ${f.contact}`) : null), drop));
  }));
}
