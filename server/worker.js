// The score service: a Cloudflare Worker with a D1 database (schema.sql), bound as DB.
//
//   GET    /runs?surgery=pterional&player=both&rules=2   { runs: [...] }, best first, at most 100
//   GET    /runs/<id>                                    { run, evidence }: one run with its recording
//   GET    /users?username=…                             { user: { username, avatar, since }, runs }: public profile
//   POST   /runs                                         one run, as src/compete/store.js sends it (requires auth)
//
// Accounts. Signing in is Clerk's (src/compete/account.js); the browser sends Clerk's session
// token as "Authorization: Bearer …" and it is checked here against Clerk's public keys. The
// username belongs to this database, not to Clerk.
//
//   GET    /me                                           { username, avatar, keys, since }; username is null until chosen
//   PUT    /me          { username?, avatar? }           choose/change username and/or sync Clerk profile photo
//   DELETE /me                                           delete the account, its agent keys, and all of its runs and replays
//   GET    /me/runs                                      { runs }: every run of the account and its agents
//   GET    /me/keys                                      { keys: [{ id, label, at, used }] }: the account's agent keys
//   POST   /me/keys     { label }                        { key, id }: a new agent key, for one browser
//   DELETE /me/keys?id=…                                 that key stops working
//   GET    /key         (Authorization: Agent …)         { username }: whose agent key it is
//
// Views and feedback, sent by the pages of pterion.online without an account (src/views.js,
// src/feedback.js) and read only by the owner, signed in (src/compete/owner.js).
//
//   POST   /views                                        one more for today; nothing about the visitor is kept
//   POST   /feedback    { message, contact?, page, browser? }   one message
//   GET    /site                                         { views: [{ day, n }], total, feedback: [...], messages }: owner only
//   DELETE /site/feedback?id=…                           delete a message: owner only
//
// Every submitted run must be authenticated: either by a signed-in person (Bearer) or by an agent
// with its person's key (Agent). An account has a key for each browser it sends agents from, so
// that making one in a second browser does not stop the first one's. An agent may give a nickname,
// shown on the boards before its model.
//
// The browser works out the score, so a run is only as honest as whoever sent it. The service
// refuses what cannot be a run, limits how many one address can send, and keeps the evidence
// with each, so that a doubtful score can be checked and hidden.
//
// Settings (Variables and secrets): SALT, any long random text; CLERK_ISSUER, the address of
// the Clerk instance's Frontend API, such as https://clerk.pterion.online (several may be given,
// separated by commas, to let a development instance in too); OWNER, the Clerk user id of whoever
// may read the views and the feedback (several may be given; without it, nobody can).

const SURGERIES = ['pterional', 'orbitozygomatic', 'far-lateral', 'temporal-lobectomy'];
const PLAYERS = ['human', 'agent'];
const OUTCOMES = ['completed', 'critical'];
const ORIGINS = ['https://pterion.online', 'https://www.pterion.online'];
const LOCAL = /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/;
const PER_HOUR = 30;              // runs from one address
const MAX_BODY = 1_900_000;       // bytes; D1 takes at most 2 MB in a row
const MAX_KEYS = 20;              // agent keys an account may hold at once
const PAGES = ['entry', 'train', 'compete'];  // where feedback is sent from
const MAX_MESSAGE = 4000;         // characters of feedback
const MAX_FEEDBACK_BODY = 30_000; // characters of the request that brings it
const FEEDBACK_PER_HOUR = 5;      // messages from one address
const FEEDBACK_PER_DAY = 200;     // messages from everyone, so that a flood cannot fill the database
const VIEWS_PER_HOUR = 60;        // views counted from one address (a hospital may share one)
const VIEWS_PER_DAY = 50_000;     // where the count stops: the free plan writes 100,000 rows a day, and runs need some

// A run as the boards show it: always joined to its active account's current username and avatar.
const COLUMNS = `r.id, r.at, r.rules, r.surgery, r.player, u.username, u.avatar,
  r.model, r.nickname, r.outcome, r.score, r.health, r.seconds`;
const JOINED = 'runs r JOIN users u ON u.id = r.account';

const reply = (value, status, headers) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json', ...headers } });
class Refusal extends Error {
  constructor(message, status = 400) { super(message); this.status = status; }
}
const known = (origin) => ORIGINS.includes(origin) || LOCAL.test(origin);

/** One line of ordinary text: no control or direction-changing characters. */
function line(v, what, max) {
  const s = typeof v === 'string' ? v.normalize('NFC').replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, '').replace(/\s+/g, ' ').trim() : '';
  if (!s || s.length > max) throw new Refusal(`${what} is needed, at most ${max} characters`);
  return s;
}
/** Text that may run over several lines. It is only ever shown as text. */
function prose(v, what, max) {
  const s = typeof v === 'string' ? v.replace(/\r\n?/g, '\n').replace(/[^\P{Cc}\n\t]|[\u202A-\u202E\u2066-\u2069]/gu, '').trim() : '';
  if (!s || s.length > max) throw new Refusal(`${what} is needed, at most ${max} characters`);
  return s;
}
function number(v, what, min, max) {
  if (typeof v !== 'number' || !(v >= min && v <= max)) throw new Refusal(`${what} is out of range`);
  return v;
}
function one(v, what, of) {
  if (!of.includes(v)) throw new Refusal(`${what} has to be one of ${of.join(', ')}`);
  return v;
}
/** What makes two usernames the same: case, width and accents of the same letter do not count. */
const handle = (name) => name.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ');
const AVATAR_HOSTS = new Set(['img.clerk.com', 'images.clerk.dev']);
/** A Clerk-hosted profile image URL (without query params), or null to clear. */
function avatarUrl(v) {
  if (v === null || v === '') return null;
  if (typeof v !== 'string' || v.length > 512) throw new Refusal('avatar must be a Clerk image URL');
  let u;
  try { u = new URL(v); } catch { throw new Refusal('avatar must be a valid URL'); }
  if (u.protocol !== 'https:' || !AVATAR_HOSTS.has(u.hostname)) throw new Refusal('avatar must be hosted by Clerk');
  return `${u.origin}${u.pathname}`;
}

async function json(request, most = MAX_BODY) {
  if (Number(request.headers.get('Content-Length')) > 4 * most) throw new Refusal('the request is too large', 413);
  const body = await request.text();
  if (body.length > most) throw new Refusal('the request is too large', 413);
  try {
    const b = JSON.parse(body);
    if (b && typeof b === 'object') return b;
  } catch { /* below */ }
  throw new Refusal('not JSON');
}

// ---------------------------------------------------------------- who is asking

const bytes = (s) => new TextEncoder().encode(s);
const unbase64url = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
const hex = (buf) => [...new Uint8Array(buf)].map((v) => v.toString(16).padStart(2, '0')).join('');
const sha256 = async (s) => hex(await crypto.subtle.digest('SHA-256', bytes(s)));

/** Clerk's public keys, by instance, fetched again at most once a minute when a new one turns up. */
const keyrings = new Map();
async function publicKey(issuer, kid) {
  let ring = keyrings.get(issuer);
  if (!ring || (!ring.keys.has(kid) && Date.now() - ring.at > 60_000) || Date.now() - ring.at > 86_400_000) {
    const res = await fetch(`${issuer}/.well-known/jwks.json`);
    if (!res.ok) throw new Error(`Clerk's keys could not be fetched (${res.status})`);
    const keys = new Map();
    for (const k of (await res.json()).keys || []) {
      if (k.kty !== 'RSA' || !k.kid) continue;
      keys.set(k.kid, await crypto.subtle.importKey('jwk', { kty: k.kty, n: k.n, e: k.e }, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']));
    }
    keyrings.set(issuer, ring = { keys, at: Date.now() });
  }
  return ring.keys.get(kid);
}

/** The Clerk user id a session token stands for, or a refusal. */
async function signedIn(token, env) {
  const parts = token.split('.');
  const refuse = () => new Refusal('the sign-in has expired: sign in again', 401);
  if (parts.length !== 3) throw refuse();
  let head, claims;
  try {
    head = JSON.parse(new TextDecoder().decode(unbase64url(parts[0])));
    claims = JSON.parse(new TextDecoder().decode(unbase64url(parts[1])));
  } catch { throw refuse(); }
  const issuers = String(env.CLERK_ISSUER || '').split(/[\s,]+/).filter(Boolean).map((s) => s.replace(/\/$/, ''));
  if (!issuers.length) throw new Refusal('accounts are not set up on this service', 501);
  const now = Date.now() / 1000;
  if (head.alg !== 'RS256' || !issuers.includes(claims.iss) || typeof claims.sub !== 'string' || !claims.sub
    || !(claims.exp > now - 10) || (claims.nbf && claims.nbf > now + 10) || (claims.azp && !known(claims.azp))) throw refuse();
  const key = await publicKey(claims.iss, head.kid);
  if (!key || !await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, unbase64url(parts[2]), bytes(`${parts[0]}.${parts[1]}`))) throw refuse();
  return claims.sub;
}

/**
 * Who sent the request: { id } for a signed-in person, { id, agent: true } for an agent with its
 * person's key, or null. The row in users comes with it when there is one.
 */
async function caller(request, env) {
  const [kind, value] = (request.headers.get('Authorization') || '').split(/\s+/);
  if (!value) return null;
  if (kind === 'Bearer') {
    const id = await signedIn(value, env);
    const { results } = await env.DB.prepare('SELECT id, username, avatar, at FROM users WHERE id = ?1').bind(id).all();
    return { id, user: results[0] || null };
  }
  if (kind === 'Agent') {
    const hash = await sha256(value);
    const { results } = await env.DB.prepare('SELECT u.id, u.username FROM agent_keys k JOIN users u ON u.id = k.account WHERE k.hash = ?1').bind(hash).all();
    if (!results.length) throw new Refusal('that agent key is not, or is no longer, any account\'s: ask your person for theirs', 401);
    // When it was last used, to the hour, so that its person can tell the keys apart.
    const now = new Date();
    await env.DB.prepare('UPDATE agent_keys SET used = ?2 WHERE hash = ?1 AND (used IS NULL OR used < ?3)')
      .bind(hash, now.toISOString(), new Date(now - 3_600_000).toISOString()).run();
    return { id: results[0].id, user: results[0], agent: true };
  }
  throw new Refusal('unknown authorization', 401);
}

async function holder(name, env) {
  const { results } = await env.DB.prepare('SELECT id FROM users WHERE handle = ?1').bind(handle(name)).all();
  return results[0] ? results[0].id : null;
}

// ---------------------------------------------------------------- runs

async function list(url, env) {
  const q = url.searchParams;
  const surgery = one(q.get('surgery'), 'surgery', SURGERIES);
  const player = one(q.get('player') || 'both', 'player', ['both', ...PLAYERS]);
  const rules = number(Number(q.get('rules')), 'rules', 1, 1000);
  const { results } = await env.DB.prepare(
    `SELECT ${COLUMNS} FROM ${JOINED}
     WHERE r.surgery = ?1 AND r.rules = ?2 AND r.hidden = 0 AND (?3 = 'both' OR r.player = ?3)
     ORDER BY r.score DESC, r.outcome <> 'completed', r.seconds LIMIT 100`,
  ).bind(surgery, rules, player).all();
  return { runs: results };
}

async function single(id, env) {
  const { results } = await env.DB.prepare(
    `SELECT ${COLUMNS}, e.data FROM ${JOINED} JOIN evidence e ON e.run = r.id WHERE r.id = ?1 AND r.hidden = 0`,
  ).bind(id).all();
  if (!results.length) return null;
  const { data, ...run } = results[0];
  return { run, evidence: data };
}

async function add(request, env) {
  const who = await caller(request, env);
  if (!who) throw new Refusal('sign in (or pass an agent key) to submit a run', 401);
  if (!who.user) throw new Refusal('choose a username for your account first', 409);
  const b = await json(request);
  const player = one(b.player, 'player', PLAYERS), outcome = one(b.outcome, 'outcome', OUTCOMES);
  if (who.agent && player !== 'agent') throw new Refusal('an agent key hands in agent runs only', 403);
  if (!who.agent && player === 'agent') throw new Refusal('agent runs must be handed in with an agent key', 403);
  const given = typeof b.nickname === 'string' && b.nickname.trim() !== '';
  if (given && !who.agent) throw new Refusal('a nickname goes with an agent key only', 400);
  const run = {
    id: crypto.randomUUID(), at: new Date().toISOString(), rules: number(b.rules, 'rules', 1, 1000),
    surgery: one(b.surgery, 'surgery', SURGERIES), player,
    username: who.user.username, model: player === 'agent' ? line(b.model, 'model', 60) : null,
    nickname: given ? line(b.nickname, 'nickname', 24) : null, outcome,
    score: outcome === 'completed' ? number(b.score, 'score', 0, 100) : 0,
    health: number(b.health, 'health', 0, 100), seconds: Math.round(number(b.seconds, 'seconds', 1, 3700)),
  };
  if (typeof b.evidence !== 'string' || !/^[A-Za-z0-9+/]+=*$/.test(b.evidence)) throw new Refusal('the evidence is missing');

  // Slow down floods without keeping addresses: only a hash, and only for an hour.
  const now = Date.now();
  const from = (await sha256(`${env.SALT || 'pterion'} ${request.headers.get('CF-Connecting-IP') || ''}`)).slice(0, 24);
  await env.DB.prepare('DELETE FROM recent WHERE at < ?1').bind(now - 3_600_000).run();
  const { results } = await env.DB.prepare('SELECT COUNT(*) AS n FROM recent WHERE who = ?1').bind(from).all();
  if (results[0].n >= PER_HOUR) return { status: 429, value: { error: 'too many runs from here in the last hour' } };

  await env.DB.batch([
    env.DB.prepare('INSERT INTO recent (who, at) VALUES (?1, ?2)').bind(from, now),
    env.DB.prepare(
      `INSERT INTO runs (id, at, rules, surgery, player, username, model, nickname, outcome, score, health, seconds, account)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13)`,
    ).bind(run.id, run.at, run.rules, run.surgery, run.player, run.username, run.model, run.nickname, run.outcome, run.score, run.health, run.seconds, who.id),
    env.DB.prepare('INSERT INTO evidence (run, data) VALUES (?1, ?2)').bind(run.id, b.evidence),
  ]);
  return { status: 201, value: run };
}

// ---------------------------------------------------------------- accounts

async function me(request, env) {
  const who = await caller(request, env);
  if (!who || who.agent) throw new Refusal('sign in first', 401);
  const id = who.id, user = who.user;
  const count = async () => (await env.DB.prepare('SELECT COUNT(*) AS n FROM agent_keys WHERE account = ?1').bind(id).all()).results[0].n;
  if (request.method === 'GET') {
    return {
      status: 200,
      value: user
        ? { username: user.username, avatar: user.avatar || null, keys: await count(), since: user.at, ...(owns(id, env) ? { owner: true } : {}) }
        : { username: null, avatar: null, keys: 0, since: null },
    };
  }
  if (request.method === 'PUT') {
    const b = await json(request);
    const hasName = 'username' in b && b.username !== undefined;
    const hasAvatar = 'avatar' in b;
    if (!hasName && !hasAvatar) throw new Refusal('username or avatar is needed');
    const avatar = hasAvatar ? avatarUrl(b.avatar) : (user ? user.avatar || null : null);
    if (!hasName) {
      if (!user) throw new Refusal('choose a username for your account first', 409);
      await env.DB.prepare('UPDATE users SET avatar = ?2 WHERE id = ?1').bind(id, avatar).run();
      return { status: 200, value: { username: user.username, avatar, keys: await count(), since: user.at } };
    }
    const name = line(b.username, 'username', 32);
    if (name.length < 2) throw new Refusal('a username needs at least 2 characters');
    const other = await holder(name, env);
    if (other && other !== id) throw new Refusal(`${name} is taken by another account`, 409);
    const since = user ? user.at : new Date().toISOString();
    if (user) {
      await env.DB.prepare('UPDATE users SET username = ?2, handle = ?3, avatar = ?4 WHERE id = ?1')
        .bind(id, name, handle(name), avatar).run();
    } else {
      await env.DB.prepare('INSERT INTO users (id, username, handle, avatar, at) VALUES (?1, ?2, ?3, ?4, ?5)')
        .bind(id, name, handle(name), avatar, since).run();
    }
    return { status: 200, value: { username: name, avatar, keys: user ? await count() : 0, since } };
  }
  if (request.method === 'DELETE') {
    await env.DB.batch([
      env.DB.prepare('DELETE FROM evidence WHERE run IN (SELECT id FROM runs WHERE account = ?1)').bind(id),
      env.DB.prepare('DELETE FROM runs WHERE account = ?1').bind(id),
      env.DB.prepare('DELETE FROM agent_keys WHERE account = ?1').bind(id),
      env.DB.prepare('DELETE FROM users WHERE id = ?1').bind(id),
    ]);
    return { status: 200, value: { deleted: true } };
  }
  throw new Refusal('GET, PUT or DELETE', 405);
}

async function mine(request, env) {
  const who = await caller(request, env);
  if (!who || who.agent) throw new Refusal('sign in first', 401);
  const { results } = await env.DB.prepare(
    `SELECT ${COLUMNS} FROM ${JOINED} WHERE r.account = ?1 AND r.hidden = 0 ORDER BY r.at DESC LIMIT 2000`,
  ).bind(who.id).all();
  return { runs: results };
}

// A key is shown once, when it is made: only its SHA-256 is kept. Its id is the start of that.
const keyId = (hash) => hash.slice(0, 16);

async function keys(request, env, url) {
  const who = await caller(request, env);
  if (!who || who.agent) throw new Refusal('sign in first', 401);
  if (request.method === 'GET') {
    const { results } = await env.DB.prepare('SELECT hash, label, at, used FROM agent_keys WHERE account = ?1 ORDER BY at').bind(who.id).all();
    return { keys: results.map(({ hash, ...k }) => ({ id: keyId(hash), ...k })) };
  }
  if (request.method === 'POST') {
    if (!who.user) throw new Refusal('choose a username for your account first', 409);
    const label = line((await json(request)).label, 'label', 40);
    const { results } = await env.DB.prepare('SELECT COUNT(*) AS n FROM agent_keys WHERE account = ?1').bind(who.id).all();
    if (results[0].n >= MAX_KEYS) throw new Refusal(`an account holds at most ${MAX_KEYS} agent keys: revoke one on My Account first`, 409);
    const key = `pterion_${hex(crypto.getRandomValues(new Uint8Array(20)))}`, hash = await sha256(key);
    await env.DB.prepare('INSERT INTO agent_keys (hash, account, label, at) VALUES (?1, ?2, ?3, ?4)').bind(hash, who.id, label, new Date().toISOString()).run();
    return { status: 201, value: { key, id: keyId(hash) } };
  }
  const id = url.searchParams.get('id') || '';
  if (!/^[0-9a-f]{16}$/.test(id)) throw new Refusal('which key? give its id');
  await env.DB.prepare('DELETE FROM agent_keys WHERE account = ?1 AND substr(hash, 1, 16) = ?2').bind(who.id, id).run();
  return { deleted: true };
}

async function userProfile(url, env) {
  const name = line(url.searchParams.get('username') || '', 'username', 32);
  const { results: found } = await env.DB.prepare(
    'SELECT id, username, avatar, at FROM users WHERE handle = ?1',
  ).bind(handle(name)).all();
  if (!found.length) throw new Refusal('no such account', 404);
  const u = found[0];
  const { results: runs } = await env.DB.prepare(
    `SELECT ${COLUMNS} FROM ${JOINED} WHERE r.account = ?1 AND r.hidden = 0 ORDER BY r.at DESC LIMIT 2000`,
  ).bind(u.id).all();
  return { user: { username: u.username, avatar: u.avatar || null, since: u.at }, runs };
}

// ---------------------------------------------------------------- views and feedback

/** Views and feedback come from the site's own pages; from a copy on localhost only if the service runs there too. */
function fromSite(request, url) {
  const origin = request.headers.get('Origin') || '';
  if (!ORIGINS.includes(origin) && !(LOCAL.test(origin) && LOCAL.test(url.origin))) throw new Refusal('only from pterion.online', 403);
}
/** The address a request came from. One line has a whole /64 of IPv6 addresses, so those count as one. */
function address(request) {
  const ip = request.headers.get('CF-Connecting-IP') || '';
  if (!ip.includes(':')) return ip;
  const [head, tail] = ip.split('::').map((s) => s.split(':').filter(Boolean));
  const all = tail ? [...head, ...Array(Math.max(0, 8 - head.length - tail.length)).fill('0'), ...tail] : head;
  return all.slice(0, 4).join(':');
}

// How often each address was counted this hour: in memory only, never stored, and gone with the hour.
const counted = new Map();
let countedHour = 0;

async function view(request, env, url) {
  fromSite(request, url);
  const now = Date.now(), hour = Math.floor(now / 3_600_000), from = address(request);
  if (hour !== countedHour) { counted.clear(); countedHour = hour; }
  const times = (counted.get(from) || 0) + 1;
  counted.set(from, times);
  if (times > VIEWS_PER_HOUR) return { counted: false };
  await env.DB.batch([
    env.DB.prepare('INSERT INTO views (day, n) VALUES (?1, 1) ON CONFLICT (day) DO UPDATE SET n = n + 1 WHERE n < ?2')
      .bind(new Date(now).toISOString().slice(0, 10), VIEWS_PER_DAY),
    // Visits are what keeps the hashed addresses in `recent` from outstaying their hour.
    env.DB.prepare('DELETE FROM recent WHERE at < ?1').bind(now - 3_600_000),
  ]);
  return { counted: true };
}

async function feedback(request, env, url) {
  fromSite(request, url);
  const b = await json(request, MAX_FEEDBACK_BODY);
  // A field people cannot see. Refused aloud, so that nobody is told a lost message was sent.
  if (b.website) throw new Refusal('the hidden field was filled in, as programs do');
  const message = prose(b.message, 'a message', MAX_MESSAGE), page = one(b.page, 'page', PAGES);
  const contact = b.contact ? line(b.contact, 'the email', 120) : null;
  const browser = b.browser ? line(b.browser, 'the browser', 40) : null;

  // The same limit as for runs, by a hash kept for an hour, and one for everybody. Each is a
  // single statement, so that a burst of requests cannot slip past the count.
  const now = Date.now();
  const from = (await sha256(`${env.SALT || 'pterion'} feedback ${address(request)}`)).slice(0, 24);
  await env.DB.prepare('DELETE FROM recent WHERE at < ?1').bind(now - 3_600_000).run();
  const mine = await env.DB.prepare('INSERT INTO recent (who, at) SELECT ?1, ?2 WHERE (SELECT COUNT(*) FROM recent WHERE who = ?1) < ?3')
    .bind(from, now, FEEDBACK_PER_HOUR).run();
  if (!mine.meta.changes) throw new Refusal('too many messages from here in the last hour. Try again later', 429);
  const kept = await env.DB.prepare(
    `INSERT INTO feedback (id, at, message, contact, page, browser) SELECT ?1, ?2, ?3, ?4, ?5, ?6
     WHERE (SELECT COUNT(*) FROM feedback WHERE at > ?7) < ?8`,
  ).bind(crypto.randomUUID(), new Date(now).toISOString(), message, contact, page, browser, new Date(now - 86_400_000).toISOString(), FEEDBACK_PER_DAY).run();
  if (!kept.meta.changes) throw new Refusal('too many messages have come in today. Try again tomorrow', 429);
  return { status: 201, value: { sent: true } };
}

const owns = (id, env) => String(env.OWNER || '').split(/[\s,]+/).filter(Boolean).includes(id);
async function owner(request, env) {
  const who = await caller(request, env);
  if (!who || who.agent) throw new Refusal('sign in first', 401);
  if (!owns(who.id, env)) throw new Refusal('for the owner of the site only', 403);
}

async function site(request, env) {
  await owner(request, env);
  const [views, total, messages, count] = (await env.DB.batch([
    env.DB.prepare('SELECT day, n FROM views ORDER BY day DESC LIMIT 366'),
    env.DB.prepare('SELECT COALESCE(SUM(n), 0) AS n FROM views'),
    env.DB.prepare('SELECT id, at, message, contact, page, browser FROM feedback ORDER BY at DESC LIMIT 200'),
    env.DB.prepare('SELECT COUNT(*) AS n FROM feedback'),
  ])).map((r) => r.results);
  return { views, total: total[0].n, feedback: messages, messages: count[0].n };
}

async function dropFeedback(request, env, url) {
  await owner(request, env);
  await env.DB.prepare('DELETE FROM feedback WHERE id = ?1').bind(url.searchParams.get('id') || '').run();
  return { deleted: true };
}

// ---------------------------------------------------------------- the door

const ROUTES = {
  '/runs': { GET: (rq, env, url) => list(url, env), POST: (rq, env) => add(rq, env) },
  '/users': { GET: (rq, env, url) => userProfile(url, env) },
  '/me': { GET: me, PUT: me, DELETE: me },
  '/me/runs': { GET: mine },
  '/views': { POST: view },
  '/feedback': { POST: feedback },
  '/site': { GET: site },
  '/site/feedback': { DELETE: dropFeedback },
  '/me/keys': { GET: keys, POST: keys, DELETE: keys },
  '/key': {
    GET: async (rq, env) => {
      const who = await caller(rq, env);
      if (!who || !who.agent) throw new Refusal('send the agent key as "Authorization: Agent <key>"', 401);
      return { username: who.user.username };
    },
  },
};

export default {
  async fetch(request, env) {
    const url = new URL(request.url), origin = request.headers.get('Origin') || '';
    const cors = {
      'Access-Control-Allow-Origin': known(origin) ? origin : ORIGINS[0], 'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE',
      'Access-Control-Allow-Headers': 'Content-Type, Authorization', 'Access-Control-Max-Age': '86400', Vary: 'Origin',
    };
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    const id = (/^\/runs\/([0-9a-f-]{36})$/.exec(url.pathname) || [])[1];
    try {
      if (id) {
        if (request.method !== 'GET') return reply({ error: 'GET' }, 405, cors);
        const found = await single(id, env);
        return found ? reply(found, 200, { ...cors, 'Cache-Control': 'public, max-age=3600' }) : reply({ error: 'not found' }, 404, cors);
      }
      const route = ROUTES[url.pathname];
      if (!route) return reply({ error: 'not found' }, 404, cors);
      const handler = route[request.method];
      if (!handler) return reply({ error: Object.keys(route).join(' or ') }, 405, cors);
      const out = await handler(request, env, url);
      const { status, value } = out && 'status' in out && 'value' in out ? out : { status: 200, value: out };
      return reply(value, status, { ...cors, 'Cache-Control': 'no-store' });
    } catch (err) {
      if (err instanceof Refusal) return reply({ error: err.message }, err.status, { ...cors, 'Cache-Control': 'no-store' });
      console.error(err);
      return reply({ error: 'the score service failed' }, 500, cors);
    }
  },
};
