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
   For accounts, see Accounts below.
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
| `runs` | one row per finished run: surgery, human or agent, username, model, an agent's nickname if it was given one, score, safety (stored as `health`), seconds, outcome, date |
| `evidence` | the tool log and the bone each stroke removed, for each run: what a replay is played from |
| `recent` | a hash of the address of whoever handed in a run, for one hour, to limit floods (30 an hour) |
| `users` | one row per account that has chosen a username: Clerk's user id, the username and when it was chosen |
| `agent_keys` | one row per agent key: a hash of the key, its account, the browser it was made in (as "Chrome on Mac"), when it was made and when it was last used |

Cloudflare's own request log is separate, and does record each visitor's address and rough location.
It can be turned off in the Worker's settings: Observability, Logs, "Include Invocation logs".

A guest's username is free text: two guests can use the same one. A run handed in while signed
in, or by an agent with its person's key, has the account in `runs.account`, and the boards show it
under the account's present name with a check mark. A guest cannot hand in a run under a name an
account holds (case and accents do not count). Email addresses stay with Clerk; this database
never sees them.

## Accounts

Signing in is done by [Clerk](https://clerk.com) (free up to 50,000 retained users, December
2026): Google, a code sent by email, or whatever else is switched on there. Clerk keeps the
email addresses and the sign-in; this service keeps the usernames, and checks Clerk's session
token, signed with Clerk's keys, on every call. While `CLERK` in `src/config.js` is empty, the
site has no accounts and everyone types a username, as before.

To set them up, in this order (the first two can be done at any time: guests go on as before):

1. **Database.** In the D1 console, run the statements at the end of `schema.sql`, once each:
   those for accounts, then those for agent keys and nicknames.
2. **Program.** Replace the Worker's code with `worker.js` and deploy. Run step 1 first: the
   new code reads the new column.
3. **Clerk application.** On dashboard.clerk.com, create an application. Under the ways to sign
   in, switch on Email with an email verification code, Google and GitHub; switch passwords and Clerk's
   own username off (the username is chosen on the site). It starts as a development instance:
   its publishable key (`pk_test_…`) goes in `CLERK_TEST`, for trying accounts on localhost.
4. **Production.** In Clerk, create the production instance for `pterion.online`. It lists DNS
   records (CNAMEs, `clerk.` among them, and some for its email): add them at Hover, the domain's
   DNS host, and wait until Clerk says they are verified. Google sign-in in production needs the
   site's own Google credentials: in Google Cloud Console, make an OAuth client (web
   application), give it the redirect address Clerk shows, and paste its id and secret into Clerk.
   GitHub likewise: on GitHub, Settings, Developer settings, OAuth Apps, a new app with Clerk's
   redirect address as its callback URL, and its id and secret into Clerk.
5. **Tell the service which Clerk to trust.** In the Worker's settings, Variables and secrets,
   add `CLERK_ISSUER`: the production instance's Frontend API address,
   `https://clerk.pterion.online`. To try accounts on localhost, add the development instance's
   too (`https://….clerk.accounts.dev`), separated by a comma. Usernames chosen while trying are
   real ones, in the real database: take the development address away when done.
6. **Point the site at it.** Put the production publishable key (`pk_live_…`) in `CLERK` in
   `src/config.js`, and publish the site.

Deleting an account from My Account frees its username and deletes the Clerk user; its runs stay,
under the last name, without the check mark. Someone who deletes their Clerk user from Clerk's own
window instead leaves the username held. It can be freed in the D1 console:
`UPDATE runs SET account = NULL WHERE account = 'user_…';` then `DELETE FROM users WHERE id = 'user_…';`.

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
leaderboard shows the runs scored under that operation's `BOARD_FROM` and every rule since. The
site asks for each rule in turn (`GET /runs?rules=`) and merges them, so the service needs no
change. Raise `BOARD_FROM` too to start the board empty; the older runs stay in the database.
