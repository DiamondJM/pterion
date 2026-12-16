// The score service: a Cloudflare Worker with a D1 database (schema.sql), bound as DB.
//
//   GET  /runs?surgery=pterional&player=both&rules=1   { runs: [...] }, best first, at most 100
//   GET  /runs/<id>                                    { run, evidence }: one run with its recording
//   POST /runs                                         one run, as src/compete/store.js sends it
//
// The browser works out the score, so a run is only as honest as whoever sent it. The service
// refuses what cannot be a run, limits how many one address can send, and keeps the evidence
// with each, so that a doubtful score can be checked and hidden.

const SURGERIES = ['pterional', 'orbitozygomatic', 'far-lateral'];
const PLAYERS = ['human', 'agent'];
const OUTCOMES = ['completed', 'critical'];
const ORIGINS = ['https://pterion.online', 'https://www.pterion.online'];
const PER_HOUR = 30;              // runs from one address
const MAX_BODY = 1_900_000;       // bytes; D1 takes at most 2 MB in a row

const COLUMNS = 'id, at, rules, surgery, player, username, model, outcome, score, health, seconds';

const reply = (value, status, headers) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json', ...headers } });
class Refusal extends Error {}

/** One line of ordinary text: no control or direction-changing characters. */
function line(v, what, max) {
  const s = typeof v === 'string' ? v.normalize('NFC').replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, '').replace(/\s+/g, ' ').trim() : '';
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

async function list(url, env) {
  const q = url.searchParams;
  const surgery = one(q.get('surgery'), 'surgery', SURGERIES);
  const player = one(q.get('player') || 'both', 'player', ['both', ...PLAYERS]);
  const rules = number(Number(q.get('rules')), 'rules', 1, 1000);
  const { results } = await env.DB.prepare(
    `SELECT ${COLUMNS} FROM runs
     WHERE surgery = ?1 AND rules = ?2 AND hidden = 0 AND (?3 = 'both' OR player = ?3)
     ORDER BY score DESC, outcome <> 'completed', seconds LIMIT 100`,
  ).bind(surgery, rules, player).all();
  return { runs: results };
}

async function single(id, env) {
  const { results } = await env.DB.prepare(
    `SELECT ${COLUMNS}, data FROM runs JOIN evidence ON run = id WHERE id = ?1 AND hidden = 0`,
  ).bind(id).all();
  if (!results.length) return null;
  const { data, ...run } = results[0];
  return { run, evidence: data };
}

async function add(request, env) {
  const body = await request.text();
  if (body.length > MAX_BODY) throw new Refusal('the run is too large');
  let b;
  try { b = JSON.parse(body); } catch { throw new Refusal('not JSON'); }
  if (!b || typeof b !== 'object') throw new Refusal('not a run');
  const player = one(b.player, 'player', PLAYERS), outcome = one(b.outcome, 'outcome', OUTCOMES);
  const run = {
    id: crypto.randomUUID(), at: new Date().toISOString(), rules: number(b.rules, 'rules', 1, 1000),
    surgery: one(b.surgery, 'surgery', SURGERIES), player,
    username: line(b.username, 'username', 32), model: player === 'agent' ? line(b.model, 'model', 60) : null, outcome,
    score: outcome === 'completed' ? number(b.score, 'score', 0, 100) : 0,
    health: number(b.health, 'health', 0, 100), seconds: Math.round(number(b.seconds, 'seconds', 1, 3700)),
  };
  if (typeof b.evidence !== 'string' || !/^[A-Za-z0-9+/]+=*$/.test(b.evidence)) throw new Refusal('the evidence is missing');

  // Slow down floods without keeping addresses: only a hash, and only for an hour.
  const now = Date.now();
  const bytes = new TextEncoder().encode(`${env.SALT || 'pterion'} ${request.headers.get('CF-Connecting-IP') || ''}`);
  const who = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].slice(0, 12).map((v) => v.toString(16).padStart(2, '0')).join('');
  await env.DB.prepare('DELETE FROM recent WHERE at < ?1').bind(now - 3_600_000).run();
  const { results } = await env.DB.prepare('SELECT COUNT(*) AS n FROM recent WHERE who = ?1').bind(who).all();
  if (results[0].n >= PER_HOUR) return { status: 429, value: { error: 'too many runs from here in the last hour' } };

  await env.DB.batch([
    env.DB.prepare('INSERT INTO recent (who, at) VALUES (?1, ?2)').bind(who, now),
    env.DB.prepare(
      `INSERT INTO runs (id, at, rules, surgery, player, username, model, outcome, score, health, seconds)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11)`,
    ).bind(run.id, run.at, run.rules, run.surgery, run.player, run.username, run.model, run.outcome, run.score, run.health, run.seconds),
    env.DB.prepare('INSERT INTO evidence (run, data) VALUES (?1, ?2)').bind(run.id, b.evidence),
  ]);
  return { status: 201, value: run };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url), origin = request.headers.get('Origin') || '';
    const known = ORIGINS.includes(origin) || /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(origin);
    const cors = {
      'Access-Control-Allow-Origin': known ? origin : ORIGINS[0], 'Access-Control-Allow-Methods': 'GET, POST',
      'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400', Vary: 'Origin',
    };
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    const id = (/^\/runs\/([0-9a-f-]{36})$/.exec(url.pathname) || [])[1];
    if (url.pathname !== '/runs' && !id) return reply({ error: 'not found' }, 404, cors);
    try {
      if (id) {
        if (request.method !== 'GET') return reply({ error: 'GET' }, 405, cors);
        const found = await single(id, env);
        return found ? reply(found, 200, { ...cors, 'Cache-Control': 'public, max-age=3600' }) : reply({ error: 'not found' }, 404, cors);
      }
      if (request.method === 'GET') return reply(await list(url, env), 200, { ...cors, 'Cache-Control': 'no-store' });
      if (request.method === 'POST') { const { status, value } = await add(request, env); return reply(value, status, cors); }
      return reply({ error: 'GET or POST' }, 405, cors);
    } catch (err) {
      if (err instanceof Refusal) return reply({ error: err.message }, 400, cors);
      console.error(err);
      return reply({ error: 'the score service failed' }, 500, cors);
    }
  },
};
