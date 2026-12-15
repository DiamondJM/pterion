# Pterion arena

An experiment built on top of the atlas: an AI model is given the bone tools a person has,
asked to perform a craniotomy in advanced craniotome mode, recorded, and scored by a separate
evaluator. The atlas itself (`src/`) is not changed by any of this.

    python3 arena/server.py              serve the arena at http://127.0.0.1:8138
    http://127.0.0.1:8138/?attempt=3     start attempt 3 (a clean head, recording on)
    python3 arena/evaluate.py arena/runs/03
    python3 arena/evaluate.py --selftest
    python3 arena/summarise.py           re-score every run and write results.json
    http://127.0.0.1:8138/arena/report.html

## The pieces

| File | What it is |
| --- | --- |
| `server.py` | Serves the atlas with the harness added, pinned to the build that was on disk when it started, and saves what an attempt hands in. Loopback only. |
| `harness.js` | `window.arena`: the action interface (pointer strokes with holds, zoom, tool and layer buttons, undo), the video recorder, and `finish()`, which saves the product. It only sends the page the events a hand would. |
| `AGENTS.md` | Where an agent starts: the premise, how to make an attempt, how to run a series, how to change the arena. |
| `PROTOCOL.md` | The brief an attempt is made from: the operation, the rules, the scoring table, the interface. |
| `notebook.md` | The only thing that passes from one attempt to the next: a playbook, and an entry per attempt. Not in the repository; a series starts from `notebook.template.md`. |
| `anatomy.py` | The evaluator's own model of the head, built from `data/atlas.*`: which grid cells are which bone, the pterion, the carotid bifurcation, the orbit, the brain surface under the skull, the sphenoid ridge. |
| `evaluate.py` | The score. Reads a run's `product.json` and `carve.bin`, writes `score.json` and `feedback.md`. |
| `summarise.py`, `report.html` | Collect the runs and show them: scores by attempt, every measure, the videos and closing pictures. |
| `runs/NN/` | One attempt: `video.webm`, `product.json` (tool log, every action, build of the app), `carve.bin` (the removed bone), six closing pictures, `score.json`, `feedback.md`, and `notebook-before.md` (what that attempt was given). | Not in the repository.

The repository holds the machinery. The record of a series (`runs/`, `notebook.md`,
`results.json`, `findings.md`) is ignored by git and stays on the machine it was run on; the
report page says so when it finds no results.

## How an attempt is scored

See the top of `evaluate.py` for the table. In short, 60 points for the bony work (a flap cut
free, frontal and temporal exposure around the pterion, flush with the anterior fossa floor,
the three extents of the textbook outline seen from the side (forward to the keyhole, down to
the middle fossa floor, forward over the temporal pole), the sphenoid ridge, a bone-free
corridor to the carotid bifurcation) and 40 for safety
(dura, brain, intracranial vessels and nerves, the orbit, stray bone), with safety counted only
in proportion to the work done.

Vessels and nerves are graded by which one was reached (major: the carotid, arterial trunks,
sinuses, deep veins, Labbé, Trolard, cranial nerves; minor: cortical branches and veins) and by
how the tool was handled (a burr within a millimetre of the inner table brushes the cortical
vessels for nothing; plunging past that costs by the millimetre and by the stroke). The
craniotome's footplate is outside the dura, so vessels under the dura that it passes over are
not charged. The flap item counts the largest single piece. Time is scored: from page load to
hand-in the first 15 minutes are free and each minute after costs 0.4 of a point, up to 10. The
number of actions is recorded, not scored.

Two sources feed it, and they are checked against each other:

- **The bone volume** (`carve.bin`). Exposure is measured by walking outward from each patch of
  brain surface: it is uncovered if the bone that was over it is gone and none is left. The
  orbit is everything visible from the back of the eyeball before a wall; a breach is a wall
  cell that is gone. The evaluator works out bone ownership itself, and the volume it finds
  removed has to agree with what the tool log says was removed.
- **The viewer's tool log**. Contact with dura, brain, vessels and nerves comes from here, as
  the viewer recorded it stroke by stroke.

## Things to know

- The evaluator scores a *right* pterional craniotomy only. Other approaches need their own
  target zones in `evaluate.py` (`zones`) and their own landmarks in `anatomy.py`.
- The atlas has no periorbita, no scalp or temporalis, no frontal sinus mucosa and no skull-base
  dura, so opening the frontal sinus, for one, costs nothing here.
- In the atlas the dura overlaps the inner table over much of the vault, so a burr meets "dura"
  slightly before it is through the bone. Every attempt works under the same condition.
- Strokes are open-loop: the agent plans a stroke on a screenshot, the harness plays it, and the
  agent sees the result afterwards. A person steers while cutting.
- The video shows only the time in which something was happening; the pauses in which the agent
  was thinking are left out.
