/* The leaderboards' database (SQLite; Cloudflare D1). Run once when the service is set up. */

CREATE TABLE IF NOT EXISTS runs (
  id        TEXT PRIMARY KEY,
  at        TEXT NOT NULL,            /* when it was handed in, ISO 8601, UTC */
  rules     INTEGER NOT NULL,         /* RULES in src/compete/score.js when it was scored */
  surgery   TEXT NOT NULL,            /* pterional, orbitozygomatic, far-lateral */
  player    TEXT NOT NULL,            /* human or agent */
  username  TEXT NOT NULL,            /* free text, not an account; for an agent, the person who ran it */
  model     TEXT,                     /* the agent's model and effort level, as in 'Claude Opus 5.5 · high effort'; null for a human */
  outcome   TEXT NOT NULL,            /* completed, or critical (a great artery was opened) */
  score     REAL NOT NULL,
  health    REAL NOT NULL,
  seconds   INTEGER NOT NULL,
  hidden    INTEGER NOT NULL DEFAULT 0 /* 1 takes a run off the boards without deleting it */
);
CREATE INDEX IF NOT EXISTS runs_board ON runs (surgery, rules, hidden, score DESC, seconds);

/* What each score was worked out from: the tool log and the bone removed, gzipped JSON in base64. */
CREATE TABLE IF NOT EXISTS evidence (
  run       TEXT PRIMARY KEY REFERENCES runs (id),
  data      TEXT NOT NULL
);

/* Who has handed in lately, to slow down floods. `who` is a hash; rows go after an hour. */
CREATE TABLE IF NOT EXISTS recent (
  who       TEXT NOT NULL,
  at        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS recent_who ON recent (who, at);
