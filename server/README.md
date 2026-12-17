# The score service

Keeps the leaderboards of Compete: one small program (`worker.js`, a Cloudflare Worker) and one
SQLite database (`schema.sql`, Cloudflare D1). It runs at
`https://pterion-scores.pterion.workers.dev` since December 2026. While `SCORES` in
`src/config.js` is empty, as in a copy without a service, each browser keeps its own runs and the
leaderboards say so.

## Set it up, or set up another

Needs a Cloudflare account. The free plan is enough to begin with: 100,000 requests a day and a
500 MB database (December 2026). Nothing to install: it can
all be done on dash.cloudflare.com. The names of the menus may have moved since this was written.

1. **Database.** Storage & databases, D1, create a database called `pterion`. Open its console,
   and run the statements of `schema.sql`, one at a time: it takes a single line.
2. **Program.** Workers & Pages, create a Worker called `pterion-scores` from the "Hello World"
   starter. Edit its code, replace all of it with `worker.js`, and deploy. A change to `worker.js`
   goes live the same way; publishing the site does not touch it.
3. **Connect the two.** In the Worker's settings, under Bindings, add a D1 database: variable name
   `DB`, database `pterion`.
4. **Salt.** In the same settings, under Variables and secrets, add a secret called `SALT` with
   any long random text. It keeps the hashed addresses in `recent` from being worked back.
5. **Try it.** Open `https://pterion-scores.<account's subdomain>.workers.dev/runs?surgery=pterional&rules=3`.
   A new address takes a few minutes to answer. The subdomain is on the Workers & Pages page.
   It should say `{"runs":[]}`.
6. **Point the site at it.** Put that address, up to `.dev`, in `SCORES` in `src/config.js`, and
   publish the site.

The service answers pages on pterion.online and on localhost. Another address has to be added
to `ORIGINS` in `worker.js`.

A copy of the site on localhost does not use the service, even with `SCORES` set (`shared` in
`src/compete/store.js`): it shows and keeps only the runs made there, so trying things out leaves
the real leaderboard alone. A run meant for the leaderboard has to be made on pterion.online.

## What is kept

| Table | What |
| --- | --- |
| `runs` | one row per finished run: surgery, human or agent, username, model, score, safety (stored as `health`), seconds, outcome, date |
| `evidence` | the tool log and the bone each stroke removed, for each run: what a replay is played from |
| `recent` | a hash of the address of whoever handed in a run, for one hour, to limit floods (30 an hour) |

Cloudflare's own request log is separate, and does record each visitor's address and rough location.
It can be turned off in the Worker's settings: Observability, Logs, "Include Invocation logs".

A username is free text and belongs to nobody: two people can use the same one. When there are
accounts, add a `user` column to `runs` and fill it for runs handed in while signed in; the old
rows stay as they are.

## Scores are taken on trust

The browser works out the score and sends it. The service refuses impossible values, but
someone who knows how can send a made-up score. Anyone can watch a run, and the replay works the
score out again and says if it is not the one handed in. A doubtful one can be taken off the
board in the D1 console:

    UPDATE runs SET hidden = 1 WHERE id = '...';

To make it strict, the service would have to work the score out again from the evidence
(`evaluate` in `src/compete/score.js` does not need the page).

## When the scoring changes

Raise that operation's number in `RULES` in `src/compete/score.js` (each operation has its own). A
leaderboard only shows runs scored under the rules the site is using for that operation; the older
ones stay in the database.
