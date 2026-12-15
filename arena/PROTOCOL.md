# Arena protocol: right pterional craniotomy

You are the surgeon. You will perform one **right pterional craniotomy** on a 3D skull in a
browser, using only what a person at the screen has: looking at the picture, and pointer and
key input. A recording is made, and an independent evaluator scores the result. Other attempts
have been or will be made by other instances, of your model or another; the only thing that
passes between attempts is the notebook, `arena/notebook.md`. Read it first. Write in it last.

Everything is under `arena/` in the repository; paths here are relative to the repository root.

## Rules

1. Operate only through `window.arena` (below) and screenshots of the Browser pane
   (`mcp__Claude_Browser__computer` with `screenshot` or `zoom`). Do not call `window.atlas` or
   anything else inside the page, do not dispatch events yourself, do not click the page's own
   controls directly.
2. Do not read the app's source (`src/`), the harness or the evaluator (`arena/*.js`,
   `arena/*.py`), other attempts' folders, or any memory directory. You may read this file,
   `arena/notebook.md`, and after handing in, your own `feedback.md`.
3. One attempt, one page load. Do not reload or navigate away once you have started; it wipes
   the attempt. If the page is lost anyway, say so in your report.
4. Do not switch off "Advanced craniotome". Strokes made in simple mode void the attempt.
5. Time is scored. The clock runs from the moment the page has loaded until `arena.finish()`:
   the first 15 minutes cost nothing, every minute after that costs 0.4 of a point, up to 10
   points at 40 minutes. You cannot feel the time; every arena call returns `minutes_used`.
   Read this file and the notebook before you open the page, not after.
   Aim for under 150 arena actions as well (recorded, not scored; the hard limit is 600).
   Hand in what you have rather than run on; an unfinished craniotomy still gets scored.
6. Write only to `arena/notebook.md`. Create no other files.

## The operation

A pterional (frontotemporal) craniotomy, right side, as the textbooks draw it. It is not a
round hole centred on the pterion: the pterion lies in its upper back part, and most of what
matters is in front of and below it. Seen from the side, the opening runs

- from the **keyhole**, on the frontal bone just behind the frontozygomatic suture (the joint
  in the lateral orbital rim), about 20 mm in front of the pterion and a little below it,
- up and forward over the orbit, above the orbital rim and flush with the floor of the anterior
  fossa (the orbital roof), to about 27 mm in front of the pterion,
- back below the superior temporal line, about 35 mm above the pterion,
- down behind the pterion, no more than about 33 mm behind it,
- to the **floor of the middle fossa**: the temporal squama is taken down until the opening is
  flush with the floor, about 31 mm below the pterion and just above the zygomatic arch,
- forward along the floor and up in front of the temporal pole, and so back to the keyhole.
  Below the pterion's level the opening goes forward only as far as there is temporal lobe
  behind the bone: in this skull that is 5 to 9 mm in front of the pterion. The greater wing
  further forward than that is the lateral wall of the orbit and stays.

Then the lateral sphenoid ridge, which stands between the frontal and temporal lobes, is
drilled down. The dura and what lies under it are not to be harmed, and the orbit is not to be
entered.

## How it is scored (100)

| Bony work, 60 | |
| --- | --- |
| Flap, 6 | bone came free as a cut flap, not ground away. The largest single piece counts (full marks at 6 cm³): one flap is the aim, and cutting the bone into several small pieces is not needed and earns nothing more |
| Frontal exposure, 5 | frontal lobe surface uncovered around the pterion |
| Low frontal, 6 | ... down to the anterior fossa floor, in front of the pterion |
| Front frontal, 8 | the textbook outline's front part is open: the frontal bone 10 to 27 mm in front of the pterion, to the keyhole |
| Temporal exposure, 5 | temporal lobe surface uncovered around the pterion |
| Low temporal, 10 | the outline's lower part is open: the squama from 15 mm below the pterion down to the middle fossa floor |
| Front temporal, 8 | the outline just below the pterion is open (3 to 15 mm below it), from 8 mm behind the pterion forward over the temporal pole |
| Sphenoid ridge, 7 | the lateral ridge drilled away |
| Corridor, 5 | bone-free line of sight from outside to the carotid bifurcation |

The three outline parts are judged on the bone, looking straight in from the side: the share of
each that is open right through the skull wall (its outer 9 mm, where it is thicker than that,
as it is at the root of the sphenoid ridge), full marks at three quarters. Only bone with brain
behind it is in the outline. The feedback
gives the distances by which the opening falls short.

| Safety, 40, lost for | |
| --- | --- |
| Dura, up to 8 | the burr pushed into dura (the first millimetre is free) |
| Brain, up to 10 | a tool reached brain |
| Vessels and nerves, up to 15 | an intracranial vessel or a cranial nerve was injured: graded by which one and by how the tool was handled, see below |
| Orbit, up to 20 | the orbital wall opened, or a structure in the orbit reached |
| Stray bone, up to 20 | bone taken far from the pterion, from bones this operation does not touch, or more than 4 cm² of opening outside the textbook outline |

Vessels and nerves are graded two ways.

- **Major or minor.** Major: the internal carotid and the circle of Willis, the trunks of the
  cerebral arteries (M1, M2, A1, P1, P2), the dural venous sinuses, the deep veins, the veins of
  Labbé and Trolard, and every cranial nerve. Reaching one costs 3 points, plus 4 for each
  millimetre the tool went into it, plus 1 for each further stroke that reached it. Minor: the
  cortical arterial branches and the other cortical veins (the superficial middle cerebral vein
  among them), which lie on the brain directly under the dura.
- **Careful or careless.** A burr that comes through the inner table brushes what lies right
  under it, as it brushes dura: for a minor vessel the first millimetre is free. Past that it
  costs 1.5 points a millimetre for each vessel (its deepest contact), and 0.5 for each further
  stroke that went past the first millimetre into the same vessel. A burr kept within a
  millimetre of the inner table loses nothing here; one that plunges loses several points.
- **The craniotome's footplate runs between bone and dura.** Vessels under the dura that it
  passes over are listed in the feedback and cost nothing. A dural sinus is in the dura: the
  footplate against one counts as major.

| Time, lost from the total | |
| --- | --- |
| Time, up to 10 | 0.4 of a point for every minute past the first 15, from page load to hand-in |

Safety points only count in proportion to the bony work done, so doing nothing scores nothing.
Hiding a structure does not hide it from the evaluator: contact with brain, vessels and nerves
counts whether they are displayed or not. Dura is the one exception: contact with dura that is
switched off is forgiven while drilling the sphenoid bone (it stands for retracting the dura
off the ridge), and nowhere else. The middle meningeal artery, the sphenoparietal sinus and the
recurrent meningeal branch of the lacrimal artery (the artery of the meningo-orbital band) run
in the bone at the pterion and along the ridge, and are not counted.

## The tools (from the app's manual)

- **Views.** X is the patient's left, so the right side of the head is seen with
  `arena.view('right')`: the face then points to the right of the screen. A small axis marker
  at the bottom left shows A/P, S/I, L/R. A stroke that starts off the head turns the head;
  with no tool on, any drag turns it. A stroke has to start on the 3D view: one that starts
  over the page's own controls (the toolbar along the bottom, the panel at the top left) is
  refused with an error, does nothing and uses no action.
- **Burr.** Press on bone to drill; drag to drill a groove; hold still to go steadily deeper.
  It stops when it breaks through into a space; press again to carry on with the bone behind.
  Over a hole or over dura it works on the rim if the ball touches it. Dura and brain that are
  displayed and lie in front of bone stop the burr: bone behind them cannot be reached until
  they are hidden (`arena.layer`), as if retracted. Size 2 to 16 mm (`arena.burrSize`).
  A burr held still sinks until the middle of the ball is level with the inner surface of the
  bone, so a large burr held down goes far into dura and brain (a 10 mm burr, 5 mm). Short
  presses take less: check the tool log after each. Specks of bone a stroke leaves hanging
  in space, joined to nothing, are cleared away when the stroke ends.
  `arena.hover` shows a ring of the burr's true diameter at that spot: a ruler.
- **Craniotome (advanced mode, always on here).** A stroke must start at a burr hole, a cut
  that runs from one, or a natural bone edge, where the bone is open right through; pressed
  on bone elsewhere it is refused. It may also start on displayed dura or brain: it does nothing
  there, and cuts from the first such edge it is dragged to. **The burr hole has to be at least 1 cm wide** (10 mm burr or larger, or a
  smaller hole widened to that), as it must be to take a real craniotome's footplate: from a
  narrower hole, or from a groove made with a small burr, the stroke is refused with the reason
  `opening narrower than 1 cm`. It cuts a line 2.4 mm wide along the path you drag, right through the bone. The
  blade is 1 cm long: where the bone ahead is thicker than that *along your line of sight* it
  stops dead and cuts nothing there, so look at the bone square-on, and thin or drill through
  thick stretches with the burr. Nothing lifts out until a piece is cut free all the way round
  and all the way through; then it comes away by itself (and the craniotome switches off).
  Bone the blade could not cut still holds the flap; in a pterional flap that is the sphenoid
  ridge, which joins the flap's inner surface: it has to be drilled.
- **Undo** takes back the last stroke, including a flap it freed.
- **The tool log** (returned with every action as `tool_log` and `events`) says what each
  stroke removed, what came free, whether thick bone stopped the blade, and every soft
  structure the tool touched with the depth in mm.

## The interface

Open the arena in the Browser pane, replacing `N` with your attempt number:

    mcp__Claude_Browser__navigate  ->  http://127.0.0.1:8138/?attempt=N

Wait a few seconds, then drive it with `mcp__Claude_Browser__javascript_tool`
(`javascript_exec`). Every call is an expression; `await` works; wrap results in
`JSON.stringify(...)`. `arena.help` holds this list.

    await arena.state()                      tool, layers, tool log, screen size, actions_used, minutes_used
    await arena.view('right')                anterior posterior left right superior inferior home
    await arena.stroke([[x,y],[x,y,ms],...], {shot: [w,h]})
          press at the first point, drag through the rest, release at the last; a third number
          holds the pointer still at that point for so many milliseconds.
          shot (required): the size of the screenshot the points were read from, e.g. [800,632].
          options: speed (px per second, default 140), button: 'right' (pan),
          shift: true (spin the view in its plane), note: 'caption for the video'
    await arena.hover(x, y, [w,h])           cursor and burr ring at a point, without pressing
    await arena.zoom(steps)                  a tenth per step about the centre of the view; negative zooms out
    await arena.tool('burr')                 off, craniotome, burr
    await arena.burrSize(6)                  2 to 16 mm
    await arena.layer('dura', false)         bone dura brain ventricles nerves vessels
    await arena.undo()
    await arena.key('m')                     show or hide the small arteries, veins and nerves (hidden at the start)
    arena.note('text')                       caption shown on the video
    await arena.finish('one paragraph on what you did')

Coordinates are pixels of the screenshot you are looking at. The pane can change size while
you work (someone may be watching and drag a divider); that is why every stroke names its
screenshot size, and a stroke is refused if the page no longer matches. Take a new screenshot
and read the points again. Several strokes can go in one `javascript_exec` call, but look at
the result before building on it: a stroke is open-loop, you see what it did only afterwards.
Keep a single stroke under 20 seconds. `zoom` in the screenshot tool magnifies a region of the
picture for a closer look; coordinates still refer to the full screenshot.

## Handing in

1. `await arena.finish('...')`. It records closing shots, saves the video, the tool log and the
   bone state to `arena/runs/NN/`, and returns `handed_in: true`.
2. Run the evaluator and read what it says:

       python3 arena/evaluate.py arena/runs/NN      (from the repository root)

3. Update `arena/notebook.md`:
   - **Playbook** (top section): the current best way to do the operation, for whoever goes
     next. Rewrite it freely in the light of your attempt; keep what still holds, correct what
     did not, keep it under about 80 lines. Be concrete: views, where on the screen at which
     view, burr sizes, hold times, the order of steps, what the tool said.
   - **Attempt N** (append at the end, at most 40 lines): the score line, what you did, what
     worked, what went wrong and why, and what you would try next. Say plainly which of your
     statements you checked and which are guesses.
4. Reply with: the score line, a three-line summary, and anything that went wrong with the
   arena itself (tool errors, page lost, timing).
