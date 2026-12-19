// Accounts. Signing in (Google, an emailed code, whatever else is switched on) is Clerk's, loaded
// from Clerk's own address when the page starts; the username and the runs are the score
// service's (server/worker.js), which checks Clerk's session token on every call.
//
// Without a Clerk key for this address (src/config.js) there are no accounts: `accounts` is
// false and everyone types a username, as before.

import { SCORES, CLERK, CLERK_TEST } from '../config.js';
import { LOCAL, keptBy } from './store.js';

const KEY = (LOCAL ? CLERK_TEST : CLERK) || '';
export const accounts = !!KEY && !!SCORES;

/**
 * What is known of whoever is here. `username` is null until one is chosen; `ready` is false
 * until Clerk has loaded and the service has answered.
 */
export const me = { ready: !accounts, signedIn: false, id: null, username: null, email: '', image: '', keys: 0, since: null, error: '' };
const listeners = new Set();
export function onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }
function set(changes) {
  Object.assign(me, changes);
  for (const fn of listeners) { try { fn(me); } catch (err) { console.error(err); } }
}

/** The page's Clerk, loaded once. */
let clerk = null;
const loaded = accounts ? load().catch((err) => { console.warn('Accounts could not be loaded', err); set({ ready: true, error: 'Signing in is not available just now.' }); }) : Promise.resolve();
export const ready = loaded.then(() => me);

function script(src, data = {}) {
  return new Promise((resolve, reject) => {
    const s = Object.assign(document.createElement('script'), { src, async: true, crossOrigin: 'anonymous' });
    Object.assign(s.dataset, data);
    s.onload = resolve;
    s.onerror = () => reject(new Error(`${src} did not load`));
    document.head.append(s);
  });
}

async function load() {
  if (!window.Clerk) {
    // The key holds the address of the instance's Frontend API, base64, with a $ at the end.
    const api = atob(KEY.split('_')[2] || '').replace(/\$$/, '');
    if (!/^[a-z0-9.-]+$/i.test(api)) throw new Error('the Clerk key in src/config.js is not a publishable key');
    await script(`https://${api}/npm/@clerk/ui@1/dist/ui.browser.js`);
    await script(`https://${api}/npm/@clerk/clerk-js@6/dist/clerk.browser.js`, { clerkPublishableKey: KEY });
  }
  clerk = window.Clerk;
  const css = getComputedStyle(document.documentElement);
  await clerk.load({
    ui: { ClerkUI: window.__internal_ClerkUICtor },
    // The site's pages differ only after the #. Left to itself Clerk sets the page's address and
    // waits for a page load that never comes, so it never marks the new session current.
    routerPush: go, routerReplace: go,
    appearance: { variables: { colorPrimary: css.getPropertyValue('--accent').trim() || '#B8420E', fontFamily: getComputedStyle(document.body).fontFamily, borderRadius: '4px' } },
  });
  await refresh();
  clerk.addListener(() => { if ((clerk.user && clerk.user.id) !== me.id) refresh(); else details(); });
}

function go(to) {
  const url = new URL(to, location.href);
  if (url.origin !== location.origin || url.pathname !== location.pathname) location.assign(url.href);
  else if (url.hash !== location.hash) location.hash = url.hash;
}

function details() {
  const u = clerk.user;
  if (u) set({ email: (u.primaryEmailAddress && u.primaryEmailAddress.emailAddress) || '', image: u.hasImage ? u.imageUrl : '' });
}

async function refresh() {
  const u = clerk.user;
  if (!u) return set({ ready: true, signedIn: false, id: null, username: null, email: '', image: '', keys: 0, since: null, error: '' });
  set({ ready: false, signedIn: true, id: u.id, username: null, error: '' }); // not ready until the service says who this is
  details();
  try {
    const { username, keys, since } = await call('/me');
    if (clerk.user && clerk.user.id === u.id) set({ ready: true, username, keys: keys || 0, since });
  } catch (err) {
    set({ ready: true, error: `Your account could not be reached (${err.message}).` });
  }
}

/** The signed-in person's session token, fresh, for the score service; null when signed out. */
export async function token() {
  await loaded;
  return tokenNow();
}
// Within this file, where Clerk may still be loading (refresh is part of loading it).
const tokenNow = async () => (clerk && clerk.session ? clerk.session.getToken() : null);

/** A call to the score service as the signed-in person. */
async function call(path, { method = 'GET', body } = {}) {
  const t = await tokenNow();
  if (!t) throw new Error('not signed in');
  const res = await fetch(`${SCORES}${path}`, {
    method, headers: { Authorization: `Bearer ${t}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(out.error || `the score service answered ${res.status}`);
  return out;
}

// Clerk goes to / after signing in or out unless told otherwise: stay on the page instead.
const here = () => location.href;
export async function signIn() {
  await loaded;
  if (clerk) clerk.openSignIn({ forceRedirectUrl: here(), signUpForceRedirectUrl: here() });
}
export async function signOut() {
  await loaded;
  if (clerk) await clerk.signOut({ redirectUrl: here() });
}
/** Clerk's own page for the ways of signing in: email, Google and the rest. */
export async function manage() {
  await loaded;
  if (clerk) clerk.openUserProfile({});
}

/** Choose or change the username. Throws with the service's reason if it cannot be had. */
export async function claim(username) {
  const out = await call('/me', { method: 'PUT', body: { username } });
  set({ username: out.username, keys: out.keys || 0, since: out.since });
  return out.username;
}

/** Forget the account here and at Clerk. Its runs stay on the boards, without the check mark. */
export async function forget() {
  await call('/me', { method: 'DELETE' });
  try { localStorage.removeItem(AGENT_KEY); } catch { /* private window */ }
  if (clerk.user && clerk.user.deleteSelfEnabled !== false) await clerk.user.delete();
  await clerk.signOut({ redirectUrl: here() });
}

/**
 * Every run of the account and its agents, newest first. A copy of the site on localhost adds
 * the runs made under the account there, which never reach the service.
 */
export async function myRuns() {
  const remote = (await call('/me/runs')).runs.map((r) => ({ ...r, film: true }));
  if (!LOCAL) return remote;
  const seen = new Set(remote.map((r) => r.id));
  return [...remote, ...keptBy(me.id).filter((r) => !seen.has(r.id))].sort((a, b) => b.at.localeCompare(a.at));
}

// Agent keys. The account has one for each browser it sends agents from; this browser keeps its
// own, to put into prompts, since the service keeps only a hash of it.
const AGENT_KEY = 'pterion-agent-key';
/** This browser's key to the account, as { key, id }, or null. */
export async function keptKey() {
  let kept = null;
  try { kept = JSON.parse(localStorage.getItem(AGENT_KEY)); } catch { /* none kept */ }
  if (!kept || !kept.key) return null;
  if (kept.account === undefined && kept.id === me.id) {
    // Kept before keys were per browser, as { id: the account, key }. A key's id is the start of its hash.
    const hash = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(kept.key)))].map((v) => v.toString(16).padStart(2, '0')).join('');
    kept = { account: me.id, key: kept.key, id: hash.slice(0, 16) };
    try { localStorage.setItem(AGENT_KEY, JSON.stringify(kept)); } catch { /* private window */ }
  }
  return kept.account === me.id && kept.id ? kept : null;
}
/**
 * This browser's agent key, checked with the service first: made now if this browser has none,
 * or if the one it has was revoked.
 */
export async function agentKey() {
  const kept = await keptKey();
  if (kept) {
    const res = await fetch(`${SCORES}/key`, { headers: { Authorization: `Agent ${kept.key}` } }).catch(() => null);
    if (!res || res.ok || res.status !== 401) return kept.key; // working, or the service cannot say just now
  }
  return (await newKey()).key;
}
/** A new key for this browser, in place of the one it had, which is revoked. */
export async function newKey() {
  const old = await keptKey();
  const made = await call('/me/keys', { method: 'POST', body: { label: browserLabel() } });
  try { localStorage.setItem(AGENT_KEY, JSON.stringify({ account: me.id, key: made.key, id: made.id })); } catch { /* private window */ }
  if (old) await revokeKey(old.id).catch(() => {});
  else set({ keys: me.keys + 1 });
  return made;
}
/** The account's keys, oldest first: { id, label, at, used }. */
export async function agentKeys() {
  const { keys } = await call('/me/keys');
  set({ keys: keys.length });
  return keys;
}
/** That key stops working; this browser forgets it if it was its own. */
export async function revokeKey(id) {
  await call(`/me/keys?${new URLSearchParams({ id })}`, { method: 'DELETE' });
  const kept = await keptKey();
  if (kept && kept.id === id) { try { localStorage.removeItem(AGENT_KEY); } catch { /* private window */ } }
  set({ keys: Math.max(0, me.keys - 1) });
}
/** Where a key was made, as in 'Chrome on Mac', so that its person can tell their keys apart. */
function browserLabel() {
  const ua = navigator.userAgent;
  const browser = /Edg\//.test(ua) ? 'Edge' : /OPR\//.test(ua) ? 'Opera' : /Firefox|FxiOS/.test(ua) ? 'Firefox'
    : /Chrome|CriOS/.test(ua) ? 'Chrome' : /Safari/.test(ua) ? 'Safari' : 'A browser';
  const system = /iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) ? 'iPad' : /Android/.test(ua) ? 'Android'
    : /CrOS/.test(ua) ? 'ChromeOS' : /Mac OS X|Macintosh/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : '';
  return system ? `${browser} on ${system}` : browser;
}

/** Whether an account holds this username, so that nobody else may hand in runs under it. */
export async function taken(username) {
  if (!accounts || LOCAL) return false;
  const res = await fetch(`${SCORES}/name?${new URLSearchParams({ username })}`);
  if (!res.ok) return false; // the hand-in will say so if it matters
  return (await res.json()).account;
}

/** Whose an agent key is: their username. Throws if it is nobody's. */
export async function keyOwner(key) {
  const res = await fetch(`${SCORES}/key`, { headers: { Authorization: `Agent ${key}` } });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(out.error || `the score service answered ${res.status}`);
  return out.username;
}
