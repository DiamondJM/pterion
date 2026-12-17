// Where finished runs go and where the leaderboards come from.
//
// A run is { id, surgery, rules, player: 'human' | 'agent', github_id, github_login, github_name,
// avatar_url, model, score, health, seconds, outcome, at }. With an authenticated score service,
// identity is derived server-side from the GitHub session cookie or scoped agent token. Runs made
// on a local copy stay in this browser so trying things out never reaches the shared board.

import { SCORES } from '../config.js';
import { RULES } from './score.js';
import { still } from './film.js';

const KEY = 'pterion-runs';
const LOCAL = /^(|localhost|.+\.localhost|127(\.\d+){3}|0\.0\.0\.0|\[::1\])$/.test(location.hostname); // empty for a file
export const shared = !!SCORES && !LOCAL;
/** Why runs are kept here, when they are. */
export const unshared = SCORES ? 'This is a local copy, so its runs stay off the shared leaderboard.' : 'The shared leaderboard is not open yet.';

function kept() {
  try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
}
export async function keep(run, evidence) {
  const row = { id: crypto.randomUUID(), at: new Date().toISOString(), ...run };
  try { await shelf('readwrite', (s) => s.put(evidence, row.id)); row.film = true; } catch (err) { console.warn('The recording could not be kept', err); }
  try { localStorage.setItem(KEY, JSON.stringify([...kept(), row].slice(-500))); } catch (err) { console.warn('The run could not be kept', err); }
  return row;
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
    if (!evidence) throw new Error('it is not kept in this browser');
    return { run, evidence };
  }
  const res = await fetch(`${SCORES}/runs/${encodeURIComponent(id)}`);
  if (!res.ok) throw new Error(res.status === 404 ? 'there is no such run' : `the leaderboard answered ${res.status}`);
  const { run, evidence } = await res.json();
  return { run, evidence: await unpack(evidence) };
}

const order = (a, b) => b.score - a.score || (a.outcome !== 'completed') - (b.outcome !== 'completed') || a.seconds - b.seconds;

/** The runs of one operation, best first. `player` is 'human', 'agent' or 'both'. */
export async function leaderboard(surgery, player = 'both') {
  if (!shared) {
    return kept().filter((r) => r.surgery === surgery && r.rules === RULES && (player === 'both' || r.player === player)).sort(order).slice(0, 100);
  }
  const res = await fetch(`${SCORES}/runs?${new URLSearchParams({ surgery, player, rules: RULES })}`);
  if (!res.ok) throw new Error(`The leaderboard answered ${res.status}`);
  return (await res.json()).runs.map((r) => ({ ...r, film: true }));
}

/**
 * Put a run on the leaderboard. `evidence` (the tool log and the bone that was removed) goes with
 * it, so that a score can be checked or worked out again later. Returns the row as stored.
 *
 * Authentication:
 * - Real OAuth backend: sends same-origin HttpOnly session cookie + X-CSRF-Token (human / signed-in
 *   browser) or `Authorization: Bearer <agentToken>` (isolated agent browser), stripping client-side
 *   identity fields so the server stamps verified GitHub identity.
 * - Preview auth against the legacy Worker (before #4/#6 cutover): falls back to sending `username`
 *   so preview runs remain testable end-to-end until the OAuth backend is deployed.
 */
export async function submit(run, evidence, { csrf = '', agentToken = '', preview = false } = {}) {
  if (!shared) return keep(run, evidence);
  let packed = await pack(evidence);
  if (packed.length > ROOM) packed = await pack(still(evidence)); // better without its movement than not at all
  const { github_id, github_login, github_name, avatar_url, ...payload } = run;
  const headers = { 'Content-Type': 'application/json' };
  const body = preview
    // TODO(backend-cutover): remove preview legacy fallback once the GitHub OAuth backend (#4/#6) deploys.
    ? { ...payload, username: github_login || 'anonymous', evidence: packed }
    : { ...payload, evidence: packed };
  const opts = { method: 'POST', headers, body: JSON.stringify(body) };
  if (!preview) {
    if (agentToken) {
      headers.Authorization = `Bearer ${agentToken}`;
    } else {
      opts.credentials = 'same-origin';
      if (csrf) headers['X-CSRF-Token'] = csrf;
    }
  }
  const res = await fetch(`${SCORES}/runs`, opts);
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
