// Where finished runs go and where the leaderboards come from.
//
// A run is { id, surgery, rules, player: 'human' | 'agent', username, model, score, health,
// seconds, outcome, at }. A run with outcome 'critical' scores 0; its health is what safety it had left when a great
// artery was opened, or 0 if the bar itself ran out. With a score service set in src/config.js they are shared by everyone;
// without one, or when it cannot be reached, they are kept in this browser. So are those made on
// a copy of the site on someone's own computer: trying things out should not reach the real board.

import { SCORES } from '../config.js';
import { RULES, BOARD_FROM, listed } from './score.js';
import { still } from './film.js';

const KEY = 'pterion-runs';
export const LOCAL = /^(|localhost|.+\.localhost|127(\.\d+){3}|0\.0\.0\.0|\[::1\])$/.test(location.hostname); // empty for a file
export const shared = !!SCORES && !LOCAL;
/**
 * Where views are counted and feedback goes (src/views.js, src/feedback.js), or '' for nowhere: a copy on someone's own
 * computer uses the service only if that runs there too.
 */
export const SERVICE = !LOCAL || /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(SCORES) ? SCORES : '';
/** Why runs are kept here, when they are. */
export const unshared = SCORES ? 'This is a local copy, so runs made here stay in this browser.' : 'The shared leaderboard is not open yet. These are the runs made in this browser.';

function kept() {
  try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
}
export async function keep(run, evidence, account = null) {
  const row = { id: crypto.randomUUID(), at: new Date().toISOString(), ...run, account };
  try { await shelf('readwrite', (s) => s.put(evidence, row.id)); row.film = true; } catch (err) { console.warn('The recording could not be kept', err); }
  try { localStorage.setItem(KEY, JSON.stringify([...kept(), row].slice(-500))); } catch (err) { console.warn('The run could not be kept', err); }
  return row;
}

/** The runs kept in this browser that were made under an account, newest first. */
export function keptBy(account) {
  return kept().filter((r) => account && r.account === account).reverse();
}

/** The recordings of runs kept in this browser, by run id. */
function shelf(mode, act) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open('pterion-compete', 1);
    open.onupgradeneeded = () => open.result.createObjectStore('evidence');
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const tx = open.result.transaction('evidence', mode), ask = act(tx.objectStore('evidence'));
      tx.oncomplete = () => { open.result.close(); resolve(ask.result); };
      tx.onerror = tx.onabort = () => { open.result.close(); reject(tx.error); };
    };
  });
}

/** One run with its evidence, which holds the recording (see film.js). */
export async function load(id) {
  if (!shared) {
    const run = kept().find((r) => r.id === id);
    const evidence = run && await shelf('readonly', (s) => s.get(id));
    if (evidence) return { run, evidence };
    if (!SCORES) throw new Error('it is not kept in this browser');
  }
  const res = await fetch(`${SCORES}/runs/${encodeURIComponent(id)}`);
  if (!res.ok) throw new Error(res.status === 404 ? 'there is no such run' : `the leaderboard answered ${res.status}`);
  const { run, evidence } = await res.json();
  return { run, evidence: await unpack(evidence) };
}

const order = (a, b) => b.score - a.score || (a.outcome !== 'completed') - (b.outcome !== 'completed') || a.seconds - b.seconds;

const BOARD = 10; // runs a leaderboard shows

/** The best runs of one operation, at most BOARD of them. `player` is 'human', 'agent' or 'both'. */
export async function leaderboard(surgery, player = 'both') {
  const local = () => kept().filter((r) => r.surgery === surgery && listed(r) && (player === 'both' || r.player === player));
  if (!SCORES) return local().sort(order).slice(0, BOARD);
  try {
    // The service lists one rules at a time, best first; the best of them all are among the best of each.
    const lists = await Promise.all(Array.from({ length: RULES[surgery] - BOARD_FROM[surgery] + 1 }, async (_, i) => {
      const res = await fetch(`${SCORES}/runs?${new URLSearchParams({ surgery, player, rules: BOARD_FROM[surgery] + i })}`);
      if (!res.ok) throw new Error(`The leaderboard answered ${res.status}`);
      return (await res.json()).runs;
    }));
    const remote = lists.flat().sort(order).slice(0, BOARD).map((r) => ({ ...r, film: true }));
    if (shared) return remote;
    const seen = new Set(remote.map((r) => r.id));
    return [...remote, ...local().filter((r) => !seen.has(r.id))].sort(order).slice(0, BOARD);
  } catch (err) {
    if (shared) throw err;
    return local().sort(order).slice(0, BOARD);
  }
}

/**
 * Put a run on the leaderboard. `evidence` (the tool log and the bone that was removed) goes with
 * it, so that a score can be checked or worked out again later. Returns the row as stored.
 * `as` puts it under an account: { token } for the signed-in person, { key } for an agent with
 * its person's key, and { id } for whose it is when it is kept here instead.
 */
export async function submit(run, evidence, as = {}) {
  if (!shared) return keep(run, evidence, as.id || null);
  let packed = await pack(evidence);
  if (packed.length > ROOM) packed = await pack(still(evidence)); // better without its movement than not at all
  const res = await fetch(`${SCORES}/runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(as.token ? { Authorization: `Bearer ${as.token}` } : as.key ? { Authorization: `Agent ${as.key}` } : {}) },
    body: JSON.stringify({ ...run, evidence: packed }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || `The leaderboard answered ${res.status}`);
  return res.json();
}

const ROOM = 1_890_000; // characters of recording the score service has room for (MAX_BODY in server/worker.js)
/** JSON, gzipped, as base64. */
async function pack(value) {
  const zipped = new Blob([JSON.stringify(value)]).stream().pipeThrough(new CompressionStream('gzip'));
  return base64(new Uint8Array(await new Response(zipped).arrayBuffer()));
}
const MOST = 64e6; // bytes a recording may unpack to: it comes from someone else
async function unpack(text) {
  const bytes = Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
  const reader = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > MOST) { reader.cancel(); throw new Error('the recording is too large'); }
    parts.push(value);
  }
  return JSON.parse(await new Blob(parts).text());
}
export function base64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(s);
}
