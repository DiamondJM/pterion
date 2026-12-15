# Pterion arena: instructions for agents

## The premise

Pterion is a 3D skull atlas that runs in the browser (the repository above this folder). It has
bone tools a person works with the mouse: a burr and a craniotome. The arena asks whether an AI
model can operate with them. A model is given only what a person at the screen has (the
picture, the pointer, a few keys) and performs a **right pterional craniotomy in the atlas's
advanced craniotome mode**. Each attempt is recorded on video and scored out of 100 by a
separate evaluator that the operator never sees inside: 60 points for the bony work, 40 for
safety, and up to 10 taken off for time.

The experiment is about improvement. Every attempt is made by a fresh instance with no memory
of the others. The only thing that passes from one attempt to the next is `notebook.md`, which
each operator reads first and rewrites last.

The repository holds the machinery only: the server and harness, the evaluator, the protocol,
a blank notebook to start from, the report page. The record of a series (the attempts with
their videos, the notebook its operators wrote, the standings) stays on the machine it was run
on and is ignored by git. A folder with a `notebook.md` and a `runs/` in it has a series under
way; one without has none yet.

## Which role you are in

- **Operator**: you were asked to make an attempt ("try the arena", "do attempt 6"). Follow
  "Making an attempt" below.
- **Organiser**: you were asked to run several attempts, or to change the arena. Follow
  "Running a series" or "Changing the arena".

If you are an operator, stop reading this file after "Making an attempt". The later sections
describe things the protocol forbids an operator to look into.

## Making an attempt

What you need: the built-in Browser pane of the Claude desktop app (tools named
`mcp__Claude_Browser__*`: `navigate`, `javascript_tool`, `computer` for screenshots and zoom,
`browser_batch`), and a shell. If the Browser tools are missing, stop and say so; the arena
cannot be driven from a terminal alone.

Do these in order. Paths are relative to the repository root.

1. **Check the server.** `curl -s http://127.0.0.1:8138/arena/build` should print a line of
   JSON. If it does not, start the server in the background from the repository root and
   leave it running: `python3 arena/server.py 8138`. Use the address `127.0.0.1:8138` exactly.
   Never open `localhost:8137`: that is the owner's own copy of the atlas, with their saved work.
2. **Take your attempt number.** Use the number you were given. If you were given none, use
   the next unused two-digit folder in `arena/runs/` (after `05` comes `06`; with no `runs/`
   folder, you are attempt `01`).
3. **Find the notebook and keep a copy of it as you found it.** If there is no
   `arena/notebook.md`, this is the first attempt of a series: start one with
   `cp arena/notebook.template.md arena/notebook.md`. Then:
   `mkdir -p arena/runs/NN && cp arena/notebook.md arena/runs/NN/notebook-before.md`
4. **Read `arena/PROTOCOL.md` in full, then `arena/notebook.md`.** The protocol is the brief:
   the operation, the rules, the scoring table and the interface. In the notebook read "From
   the organiser" first; it corrects some of what the later sections say. The clock starts
   when the page loads, so do all your reading before step 5.
5. **Carry out the protocol exactly.** Open `http://127.0.0.1:8138/?attempt=N`, operate
   through `window.arena` and screenshots only, hand in with `arena.finish(...)`, run the
   evaluator on your run, update the notebook, and report as the protocol's last step says.

Points the protocol does not make:

- Say which model you are: begin the `arena.finish()` paragraph with it, and head your
  notebook entry `### Attempt N (model name)`. Attempts by different models share one series.
- The notebook was written by other instances, on other screen sizes. Treat coordinates in it
  as a guide and check them against your own screenshots.
- Leave the notebook's "From the organiser" section as it is.
- Keep the Browser pane on screen while you work. A hidden page slows its timers, which
  spoils stroke timing and the video.
- Create no files other than the notebook copy in step 3 and your edits to
  `arena/notebook.md`. No commits, no pushes, no other agents or sessions.
- One attempt, then stop and report. Do not start another unless asked.

## Running a series

- One attempt at a time. They share one browser page and one notebook.
- Give each attempt to a **fresh agent** that knows nothing of the others; that is the premise.
  Before starting it, make the notebook copy (step 3 above). A prompt that has worked:

  > You are taking part in a surgical-simulation experiment. Your attempt number is **N**.
  > Read `arena/PROTOCOL.md` in full, then `arena/notebook.md`, and then carry out the protocol
  > exactly: perform one right pterional craniotomy in the browser arena at
  > `http://127.0.0.1:8138/?attempt=N`, hand it in with `arena.finish(...)`, run the evaluator
  > on `arena/runs/NN`, update the notebook (Playbook and an "Attempt N" entry), and reply as
  > the protocol's last step says. The browser is the built-in Browser pane
  > (`mcp__Claude_Browser__*`); if those tools are missing, stop and say so. Do not read the
  > app source, the harness, the evaluator, other runs' folders or any memory directory. Leave
  > the notebook's "From the organiser" section as it is. Create no other files; no commits,
  > no pushes, no other agents.

- After each attempt, check it yourself rather than take the agent's word:
  `python3 arena/summarise.py` re-scores every run; the run folder should hold `video.webm`,
  `product.json`, `carve.bin`, six pictures, `score.json` and `feedback.md`; and
  `diff arena/runs/NN/notebook-before.md arena/notebook.md` should show the organiser's section
  untouched.
- Anything the operators need to be told goes in the notebook's "From the organiser" section,
  dated by attempt ("Before attempt 6: ..."), never by quietly editing their Playbook.
- An attempt costs roughly 200,000 to 280,000 tokens. Run the number the owner names, then
  stop and report. The results page is `http://127.0.0.1:8138/arena/report.html`.

### Starting a new series

A series is one notebook and the runs made from it. A new model that reads an existing
notebook starts from what the earlier attempts learned: that compares models at the same state
of knowledge, and it is what happens if you simply carry on with the next attempt number
(label the model, as above).

To compare how models *learn*, or to run a fresh competition, start from the blank notebook.
Do that only when the owner asks for it, and never delete a series to make room: move
`notebook.md`, `runs/`, `results.json` and `findings.md` into `arena/archive/<name>/` (also
ignored by git), then `cp arena/notebook.template.md arena/notebook.md` and number the new
attempts from 01. To look at an archived series again, move it back.

## Changing the arena

- `README.md` in this folder describes the files. The scoring table is at the top of
  `evaluate.py` and, for operators, in `PROTOCOL.md`: change both together, and put a note in
  the notebook's "From the organiser" section.
- After any change to `evaluate.py`, run `python3 arena/evaluate.py --selftest` (a textbook
  opening must score 100, an untouched skull 0) and then `python3 arena/summarise.py`, which
  re-scores every run so that all attempts are compared under one evaluator.
- The server pins the app's files (`src/`, `index.html`, `data/`) when it starts, so an
  attempt is not disturbed by edits made meanwhile. Restart it to pick up a change to the app;
  files under `arena/` are served as they are on disk.
- Test harness or app changes in a pilot attempt (`?attempt=pilot1` to `pilot9`), and delete
  its folder afterwards. Never test in a numbered attempt.
- When the scoring changes during a series, say so in `findings.md` (local to the series,
  shown at the top of the report), so that anyone reading the standings knows the attempts
  were made under different rules.
- Pushing `main` publishes the atlas, and this folder's machinery with it, to the public
  site. Do not commit or push without asking the owner, and never add a series' record
  (`runs/`, `notebook.md`, `results.json`, `findings.md`) to git: videos run to tens of
  megabytes each.
