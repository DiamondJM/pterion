/* The leaderboards' database (SQLite; Cloudflare D1). Run once when the service is set up. */

CREATE TABLE IF NOT EXISTS runs (
  id        TEXT PRIMARY KEY,
  at        TEXT NOT NULL,            /* when it was handed in, ISO 8601, UTC */
  rules     INTEGER NOT NULL,         /* RULES in src/compete/score.js when it was scored */
  surgery   TEXT NOT NULL,            /* pterional, orbitozygomatic, far-lateral, temporal-lobectomy */
  player    TEXT NOT NULL,            /* human or agent */
  username  TEXT NOT NULL,            /* the account's name when submitted (boards read users.username). For an agent, its person's */
  model     TEXT,                     /* the agent's model, as in 'Claude Opus 5.5'; null for a human */
  nickname  TEXT,                     /* the name an agent with an agent key was given, if any, at most 24 characters */
  outcome   TEXT NOT NULL,            /* completed, or critical (a great artery was opened) */
  score     REAL NOT NULL,
  health    REAL NOT NULL,
  seconds   INTEGER NOT NULL,
  hidden    INTEGER NOT NULL DEFAULT 0, /* 1 takes a run off the boards without deleting it */
  account   TEXT                      /* users.id of the submitting account */
);
CREATE INDEX IF NOT EXISTS runs_board ON runs (surgery, rules, hidden, score DESC, seconds);
CREATE INDEX IF NOT EXISTS runs_account ON runs (account, at);

/* Accounts. Signing in is Clerk's, and the id is Clerk's user id. The username is this database's. */
CREATE TABLE IF NOT EXISTS users (
  id        TEXT PRIMARY KEY,         /* Clerk's user id, as user_2abc... */
  username  TEXT NOT NULL,            /* as shown on the boards, at most 32 characters */
  handle    TEXT NOT NULL UNIQUE,     /* the username without case or accents: no two accounts share one */
  avatar    TEXT,                     /* Clerk profile image URL (https://img.clerk.com/...), or null */
  at        TEXT NOT NULL,            /* when the username was first chosen, ISO 8601, UTC */
  agent_key TEXT                      /* no longer used: agent_keys has taken its place */
);

/* Agent keys: one for each browser an account sends agents from. Only a hash of the key is kept. */
CREATE TABLE IF NOT EXISTS agent_keys (
  hash      TEXT PRIMARY KEY,         /* SHA-256 of the key, in hex */
  account   TEXT NOT NULL,            /* users.id */
  label     TEXT NOT NULL,            /* where it was made, as in 'Chrome on Mac' */
  at        TEXT NOT NULL,            /* when it was made, ISO 8601, UTC */
  used      TEXT                      /* when an agent last used it, to the hour, ISO 8601, UTC */
);
CREATE INDEX IF NOT EXISTS agent_keys_account ON agent_keys (account);

/* What each score was worked out from: the tool log and the bone removed, gzipped JSON in base64. */
CREATE TABLE IF NOT EXISTS evidence (
  run       TEXT PRIMARY KEY REFERENCES runs (id),
  data      TEXT NOT NULL
);

/* How many times the site was opened, by day. Nothing about who opened it. */
CREATE TABLE IF NOT EXISTS views (
  day       TEXT PRIMARY KEY,         /* UTC, as in 2026-12-23 */
  n         INTEGER NOT NULL
) WITHOUT ROWID;

/* What people wrote in the feedback form. Read only by the owner (OWNER in the Worker's settings). */
CREATE TABLE IF NOT EXISTS feedback (
  id        TEXT PRIMARY KEY,
  at        TEXT NOT NULL,            /* ISO 8601, UTC */
  message   TEXT NOT NULL,            /* at most 4000 characters */
  contact   TEXT,                     /* the email they gave for an answer, if any */
  page      TEXT NOT NULL,            /* entry, train or compete */
  browser   TEXT                      /* as in 'Chrome on Mac' */
);
CREATE INDEX IF NOT EXISTS feedback_at ON feedback (at);

/* Who has handed in or written lately, to slow down floods. `who` is a hash; rows go after an hour. */
CREATE TABLE IF NOT EXISTS recent (
  who       TEXT NOT NULL,
  at        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS recent_who ON recent (who, at);

/* A database made before accounts (December 2026) needs these, run once each:
     ALTER TABLE runs ADD COLUMN account TEXT;
   and the statements above that make runs_account and users.

   One made before agent keys for each browser and nicknames needs, run once each:
     ALTER TABLE runs ADD COLUMN nickname TEXT;
   the two statements above that make agent_keys and agent_keys_account, and then, to keep the
   keys already made working:
     INSERT OR IGNORE INTO agent_keys (hash, account, label, at)
       SELECT agent_key, id, 'Made before keys were per browser', at FROM users WHERE agent_key IS NOT NULL;

   One made before profile pictures needs:
     ALTER TABLE users ADD COLUMN avatar TEXT;

   One made before views and feedback needs the three statements above that make views, feedback
   and feedback_at. */
