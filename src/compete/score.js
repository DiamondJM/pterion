// The scoring of a run in Compete: what the tools have harmed, and what the operation achieved.
//
// A run has two bars. Safety starts at 50; harm and time take from it. (The code, the recordings
// and the database call it health.) Progress starts at 0 and goes to 50 as the operation is done.
// The score is the two added up, at any moment: what the bars show when the run is handed in is
// what it scores. A critical event, such as opening a great artery, makes it zero, and so does letting
// health run out (outcome 'critical' either way; `critical` names the structure when there is one).
//
// Nothing here touches the page. damage() needs only the tool log. progressOf() looks at which
// cells of the bone grid are gone, against the zones tools/build_compete.py worked out. If any of
// it changes, raise that operation's RULES, so every run records the rules it was scored under. Its
// board lists the runs scored under its BOARD_FROM and every rule since: leave BOARD_FROM where it is
// when the old scores can still stand beside the new, or raise it to RULES too to start the board empty.

// 2: time costs from the start, and more (2026-12-15). 3: dura opens, and covers what is under it until then (2026-12-16).
// 4: scored as under 3, but runs are recorded with their movement; the boards start empty (2026-12-16)
// 5: the score is health (50, drained by harm and time) plus progress (up to 50) (2026-12-16). Dura that is hidden is no longer let off
//    over the sphenoid and zygoma; the one run listed by then had not used that, so still rule 5.
// 6: the orbitozygomatic flap reaches forward across the frontal bone to the supraorbital foramen (2026-12-16)
// From 7 on, each operation has its own number, so that a change to one empties only its own board.
// 7: (pterional) the five parts of the craniotomy count only as far as their bone came away in a piece
//    rather than ground down, as in the orbitozygomatic below (2026-12-17)
// 7: (orbitozygomatic) scored by its cuts: a McCarty keyhole, the lateral wall down to the inferior orbital
//    fissure, the malar eminence, the arch, roof and rims, each counted only as far as its bone came away in a
//    piece rather than ground down (2026-12-17)
// 8 (pterional, orbitozygomatic), 7 (far-lateral): the brain is refitted so that its parts meet
//    (tools/build_brain.py), which sets its surface some 0.3 mm further out, so the sphenoid ridge zone takes
//    about 10% more bone; CN VIII lies in the cerebellopontine angle and is graded major. Small enough that the
//    runs under the rules before stay on the boards (2026-12-20)
// 9 (pterional, orbitozygomatic), 8 (far-lateral): the cochlea, vestibule and semicircular canals are hollowed
//    out of each temporal bone and graded major (tools/labyrinth.py); CN VII takes a new course through the
//    bone. Only a run that drills into the petrous bone can tell the difference, so the runs before stay. Under
//    the same numbers the brain's surfaces are smoothed (tools/build_brain.py), which gives back some of the
//    sphenoid ridge zone that 8 added (about 1730 cells to 1665) (2026-12-20)
// 10 (pterional, orbitozygomatic), 9 (far-lateral): the bipolar, charged by how wide the vessel is where it is
//    closed. Small vessels and nerves that an operation does not display (outside the skull, and in the orbit but
//    for the orbitozygomatic) are no longer charged for. The burr goes into brain through a hole of its own size.
//    The runs before could only have scored less or the same for what they did, so they stay. Under the same
//    numbers the great venous sinuses are critical to coagulate or to drill into, and the bridging veins go by where they are
//    closed; the vessels of the brain's surface are brought out onto it (tools/build_layers.py) (2026-12-20)
//    Still under the same numbers, the burr cuts vessels through. What it is charged for is as before, and a
//    recording says which were cut, so earlier runs play and score as they did (2026-12-21)
//    Still the same numbers: the brain is fitted to MRI scans (tools/build_deep.py, build_brain.py). Its outside stays, so
//    two zones of the pterional and orbitozygomatic each gain one cell, under 0.01 of a point (2026-12-21)
//    Still the same numbers: the air sinuses are hollowed out of the skull (tools/build_sinuses.py). Of the orbitozygomatic's
//    zones, 72 cells of some 15,000 by the frontal sinus are now air and still have to be opened (2026-12-21)
// 1 (temporal-lobectomy): the first operation inside the brain. The opening earns 5 of the 50; the rest is for what the
//    aspirator takes, or cuts free. Only here: dura is opened for nothing, time takes 2 a minute, brain outside the temporal
//    lobe is stray, and the deep nuclei have grades of their own (2026-12-22)
// 11 (pterional, orbitozygomatic), 10 (far-lateral), 2 (temporal-lobectomy): the burr through an artery of the dura costs
//    DURAL_ARTERY_HIT, and takes it only where the dura under it opens; before, most cost nothing and those off the carotid what a large vessel does.
//    The side branches of the Sylvian vein count as small vessels. In the lobectomy time takes 1 a
//    minute, not 2. Small enough that the runs before stay on the boards (2026-12-22)
// 12 (pterional, orbitozygomatic), 3 (temporal-lobectomy): a full frontotemporal bone flap may be taken in each (WIDE, `wide` in
//    tools/build_compete.py), and past that the first 10 cm3 are free and the rest 1 a cm3, not 2 from 1.5 cm3 on. It can only
//    have cost the runs before more, by 20 at most, so they stay (2026-12-22)
// 4 (temporal-lobectomy): the knife through a sphenoparietal sinus that the bipolar has closed first costs nothing more. Cortex of the
//    frontal lobe and of the insula is charged for by itself, sooner and dearer than other brain outside the temporal lobe. The runs
//    before took next to none of it, so they stay (2026-12-22)
// 5 (temporal-lobectomy): a sphenoparietal sinus on a flap of dura that folds back is not cut. It is only where the blade goes
//    through it. The runs before were charged for it, by 8 at most, so they stay (2026-12-23)
// 6 (temporal-lobectomy): the parts of the temporal lobe earn all their points at 90% taken, not at 75 or 80. A run that took less than
//    that could have scored up to a few points more before; they stay (2026-12-24)
// 7 (temporal-lobectomy): closing the sphenoparietal sinus costs 1 out on the convexity and 8 from the temporal pole inward. Before it was
//    nothing from 45 mm out and 5 nearer the midline. Earlier runs stay (2026-12-24)
// 8 (temporal-lobectomy): the knife's blade through an artery of the dura costs DURAL_ARTERY_HIT for each branch, as the burr does, unless
//    the bipolar has closed that one first. Before it was nothing. Earlier runs stay (2026-12-24)
// 13 (pterional, orbitozygomatic): the parts earn all their points at 80% opened, the sphenoid ridge and the McCarty keyhole at 60%. Before,
//    it was between 50 and 75%. In the orbitozygomatic, flap, orbital bar and zygoma in one piece earn 6 (`whole`), taken from the parts
//    that had 4 points and now have 3. The runs before were scored again for this, their safety as it was, and keep their rules
//    number, which says what their harm goes by (2026-12-24)
// 14 (orbitozygomatic): a vessel or nerve of the orbit that the burr or the craniotome cuts through on its way to the bone costs what
//    ORBIT_CUT mm into it do. Before, only what the tip touched was charged. The dorsal nasal artery, which leaves the orbit at the rim,
//    is free like the other small branches there. The periorbita keeps both tools off all of them until the burr has gone through it
//    (orbitCovers in src/main.js), which is in what the log lists and not in the scoring. Runs from before the log had what was cut cannot be told; earlier runs stay (2026-12-24)
export const RULES = { 'pterional': 13, 'orbitozygomatic': 14, 'far-lateral': 10, 'temporal-lobectomy': 8 };
/** For each operation, the earliest rules whose runs its board lists beside those under RULES. */
export const BOARD_FROM = { 'pterional': 7, 'orbitozygomatic': 7, 'far-lateral': 6, 'temporal-lobectomy': 1 };
/** Whether a run is one its operation's board lists. */
export const listed = (r) => r.rules >= BOARD_FROM[r.surgery] && r.rules <= RULES[r.surgery];
export const OPERATIONS = ['pterional', 'orbitozygomatic', 'far-lateral', 'temporal-lobectomy'];

export const HEALTH = 50;     // what the health bar starts at: a point of harm takes one off it
export const PROGRESS = 50;   // what the progress bar can reach: the points of an operation's zones and its flap
export const HAND_IN = 25;    // progress a run needs before it can be handed in: health alone is no result
const GRAZE = 1;              // mm a burr coming through the inner table may reach for nothing
const DURA_HOLE = 2, DURA_PER_CM2 = 2; // for opening the dura at all, and for how much of it
const CRITICAL_BURR = 1;      // mm of burr in the carotid, vertebral or basilar artery that ends the run
const CRITICAL_FOOT = 0.5;    // the same for the craniotome's footplate, which is 1 mm thick either way
// For bone outside the field: cm3 that are free, points for each one more, points at most. SINCE_12: only a great deal of it counts.
const STRAY = { free: 10, per: 1, cap: 20 }, STRAY_WAS = { free: 1.5, per: 2, cap: 20 };
export const WIDE = 99;       // label of the bone of a full frontotemporal flap that is no part of the field otherwise
const SINCE_12 = { 'pterional': 12, 'orbitozygomatic': 12, 'temporal-lobectomy': 3 };
// Inside the brain (operations marked `soft`), by the volume the aspirator took or cut loose:
const GRAVE_MM3 = 10;         // of a part graded critical (putamen, globus pallidus) that ends the run
const DEEP_TOUCH = 5, DEEP_PER_CM3 = 20, DEEP_CAP = 15; // for a part graded deep (claustrum, caudate): at all, by how much, at most
const BRAIN_FREE = 0.5, BRAIN_PER_CM3 = 3, BRAIN_CAP = 20; // for brain outside the operation's field
const CORTEX = { free: 0.1, per: 8, cap: 15 }; // for the cortex across the Sylvian fissure, each of these: cm3 let off as a graze, points a cm3, points at most
const ACROSS = [
  { id: 'frontal', title: 'Frontal lobe cortex taken', is: (p) => p.group === 'Frontal lobe' },
  { id: 'insula', title: 'Insula taken', is: (p) => /insula$/.test(p.name) },
];
const SINCE_4 = { 'temporal-lobectomy': 4 }; // the rules since which that, and a sinus closed before it is cut, count so
const SINCE_5 = { 'temporal-lobectomy': 5 }; // the rules since which the log tells what the blade cut from what a flap took with it
const SINCE_7 = { 'temporal-lobectomy': 7 }; // the rules since which closing the sphenoparietal sinus costs what SINUS_BY_POLE says
const SINCE_8 = { 'temporal-lobectomy': 8 }; // the rules since which the knife through an artery of the dura costs what the burr does
const SINCE_14 = { 'orbitozygomatic': 14 }; // the rules since which cutting through a structure of the orbit costs, touched or not
const ORBIT_CUT = 1;          // mm: how deep in it a tool that has cut it through counts as, at least
const CAPS = { dura: 8, brain: 30, vessels: 40, orbit: 20 };
const TIME_PER_MIN = 5;       // health (an operation may have its own: `drain`), from the first second, until there is none left
export const TIME_LIMIT = 3600; // seconds: a run is handed in by itself after this
const OPEN = 0.9;             // share of a line of sight's bone that has to be gone for it to count as open
export const WHOLE = 'Flap, orbital bar and zygoma in one piece';
const LIFTED = 254;           // a cell of bone that came away in a piece (LIFTED in carve.js)
const ELOQUENT = /\bmedulla\b|\bpons\b|midbrain|brainstem|spinal cord/i;

export async function loadOperation(id) {
  const [op, bin] = await Promise.all([
    fetch(`data/compete/${id}.json`, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`${id}.json: ${r.status}`); return r.json(); }),
    fetch(`data/compete/${id}.bin`, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`${id}.bin: ${r.status}`); return r.arrayBuffer(); }),
  ]);
  const [nx, ny, nz] = op.grid.size;
  const label = new Uint8Array(nx * ny * nz);
  // Index zone cells while decoding the runs. Scanning this entire volume once per zone
  // used to visit over 200 million cells just to open the orbitozygomatic's lobby tab.
  const zones = new Map();
  for (const z of op.zones) {
    z.at = new Uint32Array(z.cells);
    const entries = zones.get(z.label) || [];
    entries.push({ zone: z, count: 0 });
    zones.set(z.label, entries);
  }
  let at = 0;
  for (const run of new Uint32Array(bin)) {
    const n = run >>> 8, value = run & 255, end = at + n;
    if (!n || end > label.length) throw new Error(`${id}.bin does not fit its grid`);
    if (value) label.fill(value, at, end);
    for (const entry of zones.get(value) || []) {
      if (entry.count + n > entry.zone.at.length) throw new Error(`${id}.bin does not fit its zones`);
      for (let i = at; i < end; i++) entry.zone.at[entry.count++] = i;
    }
    at = end;
  }
  if (at !== label.length) throw new Error(`${id}.bin does not fit its grid`);
  op.label = label;
  // The cells of each zone, and for a zone judged by looking through it, which line each is on.
  for (const entries of zones.values()) for (const { zone: z, count } of entries) {
    if (count !== z.cells) throw new Error(`${id}.bin does not fit its zones`);
    if (z.view) z.line = linesOf(z.at, z.view, nx, ny);
  }
  return op;
}

/** Number the lines of sight along `d`: cells with the same number lie behind one another. */
function linesOf(cells, d, nx, ny) {
  const n = Math.hypot(...d), [a, b, c] = d.map((v) => v / n);
  // Two directions across d; the first lies in the grid's x or y, so straight views give whole cells.
  const e = Math.abs(a) > 0.9 ? [0, 1, 0] : [1, 0, 0];
  const f = [b * e[2] - c * e[1], c * e[0] - a * e[2], a * e[1] - b * e[0]];
  const ids = new Map(), out = new Uint32Array(cells.length);
  for (let k = 0; k < cells.length; k++) {
    const i = cells[k], x = i % nx, y = ((i / nx) | 0) % ny, z = (i / (nx * ny)) | 0;
    const key = Math.round(x * e[0] + y * e[1] + z * e[2]) * 4096 + Math.round(x * f[0] + y * f[1] + z * f[2]);
    let id = ids.get(key);
    if (id === undefined) ids.set(key, id = ids.size);
    out[k] = id;
  }
  out.count = ids.size;
  return out;
}

// ---------------------------------------------------------------- harm

/** 0 up to a, 1 from b on, and evenly between. */
const ramp = (v, a, b) => Math.max(0, Math.min(1, (v - a) / (b - a)));
const TRIFLE = 0.15; // for closing any vessel at all: coagulating small ones is part of the work
// The dural venous sinuses. The great ones may be neither cut nor closed, but for the front third of the
// superior sagittal sinus; the lesser ones may be taken.
const GREAT_SINUS = /superior sagittal sinus|sinus confluence|transverse sinus|sigmoid sinus|straight sinus/i;
// mm of a burr of this radius in a great sinus that ends the run. The sinus lies right under the bone, and a ball
// that has only taken the last of the bone off it is already up to half its radius in. So this is where the dura
// would give (duraStands in main.js), and never past the middle of the ball, which is as deep as is measured.
// That is for a sinus with bone on it. On one that is bare the burr goes through at once (sinusPressed in main.js), and the log has it as `severed`.
export const sinusStands = (r) => Math.min(Math.max(1.5, 0.5 * r + 0.5), r);
const SINUS_BURR = { 'pterional': 10, 'orbitozygomatic': 10, 'far-lateral': 9, 'temporal-lobectomy': 1 }; // the rules since which it does
const LESSER_SINUS = /inferior sagittal sinus|occipital sinus|marginal sinus|petrosal sinus/i;
const FRONT_THIRD = 2 / 3;   // of the way along the superior sagittal sinus, from the confluence forward
const SSS_FRONT = 8;         // for closing it there
const SPHENOPARIETAL = { convexity: 45, closed: 5, cut: 8 }; // mm from the midline past which closing it is free; what it costs nearer, and cut
// Since SINCE_7: the sinus comes down the convexity and turns inward round the temporal pole, whose tip is 35.5 mm from the midline.
const SINUS_BY_POLE = { pole: 38, lateral: 1, proximal: 8 }; // mm from the midline within which it is at the pole or nearer the cavernous sinus; what closing it costs
const TROLARD = { near: 20, points: 10 };  // mm from the superior sagittal sinus within which closing the vein costs this
const TEMPORAL_POLE = 42;    // z of the front of the temporal lobes, mm
const LABBE_BACK = 60;       // mm behind the pole from which on the vein of Labbé is a major one
const NERVE_TORN = 15;       // for the aspirator in one of the twelve cranial nerves
const CRANIAL_NERVE = /^(left|right) (olfactory tract|half of optic chiasm|optic tract|(optic|oculomotor|trochlear|trigeminal|ophthalmic|maxillary|mandibular|abducens|facial|vestibulocochlear|glossopharyngeal|vagus|accessory|hypoglossal) nerve)/i;

// The arteries that run in the dura inside the skull. The burr goes over them for this, and the knife through them; they go only with the dura.
const DURAL_ARTERY = /^(?!.*(orbital branch|recurrent|pterygo)).*(mening|superior tympanic|clivus branch|tentorial)/i;
const DURAL_ARTERY_HIT = 1;
const SYLVIAN_BRANCH = /^FJ519[56]\b/; // of the superficial middle cerebral veins, those that run off over the frontal and the temporal lobe
const SINCE_11 = { 'pterional': 11, 'orbitozygomatic': 11, 'far-lateral': 10, 'temporal-lobectomy': 2 }; // the rules since which these two count so
const since11 = (op, rules) => rules >= (SINCE_11[op.id] || 0);
const DRAIN_WAS = { 'temporal-lobectomy': 2 }; // what a minute took before those rules, where it was not what it is now

const small = (w) => TRIFLE + 1.25 * ramp(w, 1, 2.2); // less than tearing it costs, wherever it is closed
const great = (w) => TRIFLE + 12 * ramp(w, 0.8, 2);

/** Whether closing a vessel here is a critical event. `along` is how far along it, 0 to 1 from where it empties. */
const critically = (grade, c) => grade.startsWith('critical')
  || (GREAT_SINUS.test(c.name) && !(/superior sagittal/i.test(c.name) && c.along >= FRONT_THIRD));

/**
 * What closing a vessel with the bipolar costs. It goes by how wide the vessel is at that place, mm,
 * so the last branches of a great vessel cost next to nothing and its trunk a great deal. A small
 * vessel never costs much. `c` is as
 * in the log: { name, id, at, width, along, sinus }, where `at` is [x to the patient's left, y up, z forward] in mm.
 */
export function closing(grade, c) {
  const how = grade.replace('+', ''), w = c.width || 0;
  if (critically(grade, c)) return 12;
  if (/superior sagittal sinus/i.test(c.name)) return SSS_FRONT;
  if (LESSER_SINUS.test(c.name)) return 0;
  if (/sphenoparietal sinus/.test(c.name)) return Math.abs(c.at[0]) >= SPHENOPARIETAL.convexity ? 0 : SPHENOPARIETAL.closed;
  if (/vein \(of Labbe\)/.test(c.name)) return TEMPORAL_POLE - c.at[2] < LABBE_BACK ? small(w) : great(w);
  if (/vein \(of Trolard\)/.test(c.name)) return c.sinus <= TROLARD.near ? TROLARD.points : small(w);
  // Nor is there any harm in closing the vessels of the dura: the meningeal ones, and the carotid's branches to the tentorium and clivus.
  if (how === 'free' || /mening|tentorial|clivus branch/i.test(c.name)) return 0;
  if (SYLVIAN_BRANCH.test(c.id || '')) return small(w);
  if (/superficial middle cerebral vein/.test(c.name)) return TRIFLE + 12 * ramp(w, 0.6, 1.6); // the Sylvian veins
  return how === 'major' ? great(w) : small(w);
}
/** What to say of the critical event that ended a run: { name, how }. */
export const disaster = (c) => `Critical event: ${c.name} ${c.how}`;

/**
 * What the tools have harmed. `strokes` are the log's stroke events (and, while one is under
 * way, a stand-in for it): { tool, removed, torn, contacts: [{ name, kind, group, depth, shown }], coagulated: [{ name, at, width }] }.
 * What lay under dura that was still whole is not among the contacts (see touch in main.js).
 * Returns { lost, items, critical, events }: points lost under each heading, what they were lost for
 * (worst first), and the critical event, if there was one: { name, how, depth }; `events` has every one. Runs from before rule 3 are
 * charged for dura as they were then: by how deep the burr went. `caps` limits what each heading
 * can lose; training, which keeps no score, passes none.
 */
export function damage(op, strokes, rules = RULES[op.id], caps = CAPS) {
  const dura = { deep: 0, sum: 0, strokes: 0 };
  const seen = new Map(); // structure -> how it was reached
  const closed = new Map(); // vessel -> what each closing of it costs
  const took3 = new Map(); // graded part of the brain -> mm3 aspirated
  const dural = new Map(); // artery of the dura -> how deep the burr was in it, 0 for the knife
  const cut = new Set(); // sphenoparietal sinuses the knife went through, not closed before
  const events = []; // critical events: one for each structure and stroke
  const event = (e, name, how, depth = 0) => {
    const was = events.find((v) => v.stroke === e && v.name === name);
    if (!was) events.push({ stroke: e, name, how, depth }); else was.depth = Math.max(was.depth, depth);
  };
  for (const e of strokes) {
    for (const c of Array.isArray(e.coagulated) ? e.coagulated : []) {
      const grade = op.structures[c.name] || 'minor';
      if (critically(grade, c)) event(e, c.name, 'coagulated');
      if (!closed.has(c.name)) closed.set(c.name, { heading: grade.startsWith('orbital') ? 'orbit' : 'vessels', each: [] });
      const byPole = /sphenoparietal sinus/i.test(c.name) && rules >= (SINCE_7[op.id] || Infinity);
      closed.get(c.name).each.push(byPole ? (Math.abs(c.at[0]) > SINUS_BY_POLE.pole ? SINUS_BY_POLE.lateral : SINUS_BY_POLE.proximal)
        : closing(grade, since11(op, rules) ? c : { ...c, id: '' }));
    }
    const burr = e.tool === 'burr';
    // The aspirator is meant for brain and the knife for dura, so neither is charged
    // for those; the vessels they reach count as for the burr.
    const soft = e.tool === 'aspirator' || e.tool === 'knife', knife = e.tool === 'knife';
    if (knife) for (const n of new Set([...(e.divided || []), ...(rules >= (SINCE_5[op.id] || 0) ? [] : e.contacts.map((c) => c.name))])) if (/sphenoparietal sinus/i.test(n) && !(closed.has(n) && rules >= (SINCE_4[op.id] || 0))) cut.add(n);
    // Only those the blade went through, not what is distal to them.
    if (knife && rules >= (SINCE_8[op.id] || 0)) for (const n of e.crossed || []) if (DURAL_ARTERY.test(n) && !closed.has(n) && !dural.has(n)) dural.set(n, 0);
    const took = Object.values(e.removed || {}).reduce((a, v) => a + v, 0);
    const retracted = !took || op.retract.reduce((a, n) => a + (e.removed[n] || 0), 0) >= took / 2;
    for (const c of e.contacts) {
      let how;
      if (c.kind === 'dura') {
        // Only for runs from before rule 3 (see below). Dura that was switched off was let off then
        // while the deep bone was drilled; now hiding it makes no difference.
        if (!burr || (!c.shown && op.retract.length && retracted)) continue;
        dura.deep = Math.max(dura.deep, c.depth); dura.sum += c.depth; dura.strokes++;
        continue;
      }
      if (c.kind === 'brain' || c.kind === 'ventricle') {
        if (soft) {
          // Brain is what the aspirator is for, but not the brainstem.
          if (e.tool !== 'aspirator') continue;
          if (ELOQUENT.test(`${c.group} ${c.name}`)) event(e, c.name, 'aspirated');
          const grade = op.structures[c.name];
          if (c.kind === 'brain' && (grade === 'critical' || grade === 'deep')) {
            const mm3 = (took3.get(c.name) || 0) + (Number(c.mm3) || 0);
            took3.set(c.name, mm3);
            if (grade === 'critical' && mm3 >= GRAVE_MM3) event(e, c.name, 'aspirated');
          }
          continue;
        }
        how = ELOQUENT.test(`${c.group} ${c.name}`) ? 'stem' : 'brain';
      } else {
        const s = op.structures[c.name] || 'minor';
        how = s.replace('+', '');
        if (knife && GREAT_SINUS.test(c.name)) {
          event(e, c.name, 'cut');
          continue;
        }
        if (knife && LESSER_SINUS.test(c.name)) continue;
        if (burr && c.kind === 'artery' && DURAL_ARTERY.test(c.name) && since11(op, rules)) {
          // Only a ball in as far as would open the dura has gone through it: one that takes the last of the bone off it has not.
          if (Math.round(c.depth * 10) / 10 >= sinusStands((e.size || 6) / 2)) dural.set(c.name, Math.max(dural.get(c.name) || 0, c.depth));
          continue;
        }
        // To the tenth of a millimetre, as the log has it, so that a replay comes to the same.
        if (burr && GREAT_SINUS.test(c.name) && rules >= (SINUS_BURR[op.id] || 0) && Math.round(c.depth * 10) / 10 >= sinusStands((e.size || 6) / 2)) {
          event(e, c.name, 'opened', c.depth);
        }
        if (e.tool === 'aspirator' && c.kind === 'nerve' && how !== 'critical' && CRANIAL_NERVE.test(c.name)) how = 'nerve';
        if (how === 'free') continue;
        // The footplate runs between bone and dura: of the vessels it meets only those outside the dura.
        if (!burr && !soft && !s.endsWith('+') && how !== 'orbital') continue;
        if (how === 'critical') {
          if (c.depth >= (burr ? CRITICAL_BURR : CRITICAL_FOOT)) {
            if (c.kind === 'nerve') event(e, c.name, soft ? 'aspirated' : 'injured'); else event(e, c.name, 'opened', c.depth);
          }
          how = 'major';
        }
      }
      const key = `${burr}|${c.name}`;
      const h = seen.get(key) || { name: c.name, how, burr, deep: 0, sum: 0, hits: 0, past: 0, cusa: false };
      if (e.tool === 'aspirator') h.cusa = true;
      h.deep = Math.max(h.deep, c.depth); h.sum += c.depth; h.hits++;
      if (c.depth > GRAZE) h.past++;
      seen.set(key, h);
    }
    // Logs from before 2026-12-25 name no sinus there.
    if (burr) for (const name of e.severed || []) if (GREAT_SINUS.test(name)) event(e, name, 'opened', e.contacts.find((c) => c.name === name)?.depth || 0);
    if (rules >= (SINCE_14[op.id] || Infinity)) for (const name of e.severed || []) {
      if (!(op.structures[name] || '').startsWith('orbital')) continue;
      const key = `${burr}|${name}`, h = seen.get(key) || { name, how: 'orbital', burr, deep: 0, sum: 0, hits: 0, past: 0, cusa: false };
      if (!e.contacts.some((c) => c.name === name)) h.hits++; // a touch in the same stroke has been counted
      h.deep = Math.max(h.deep, ORBIT_CUT);
      seen.set(key, h);
    }
  }
  const lost = { dura: 0, brain: 0, vessels: 0, orbit: 0 };
  const items = [];
  const charge = (heading, points, name, deep) => {
    if (points < 0.05) return;
    lost[heading] += points;
    items.push({ heading, name, depth: deep, points });
  };
  const cm2 = strokes.reduce((a, e) => a + (Number(e.torn) || 0), 0) / 100;
  if (op.dura) { /* to be opened: it earns instead (progressOf) */ } else if (rules >= 3) charge('dura', cm2 > 0 ? DURA_HOLE + DURA_PER_CM2 * cm2 : 0, `Dura opened, ${cm2 < 0.1 ? 'under 0.1' : cm2.toFixed(1)} cm²`);
  else charge('dura', 1.5 * Math.max(0, dura.deep - 1) + 0.3 * Math.max(0, dura.sum - dura.strokes), 'Dura', dura.deep);
  for (const h of seen.values()) {
    if (h.how === 'brain' || h.how === 'stem') {
      charge('brain', (h.how === 'stem' ? 2 : 1) * (h.burr ? 3 * h.deep + 0.5 * h.sum : 0.75 * h.deep + 0.1 * h.sum), h.name, h.deep);
    } else if (h.how === 'orbital') {
      charge('orbit', 3 * h.deep + h.hits, h.name, h.deep);
    } else if (h.how === 'nerve') {
      charge('vessels', NERVE_TORN, h.name, h.deep);
    } else if (h.how === 'major') {
      charge('vessels', 3 + 4 * h.deep + (h.hits - 1), h.name, h.deep);
    } else {
      // Torn with the aspirator, even a small vessel bleeds: always worse than closing it with the bipolar first.
      charge('vessels', (h.cusa ? 1.5 : 0) + 1.5 * Math.max(0, h.deep - GRAZE) + 0.5 * Math.max(0, h.past - 1), h.name, h.deep);
    }
  }
  for (const [name, mm3] of took3) if (mm3 >= 0.5) charge('brain', Math.min(DEEP_CAP, DEEP_TOUCH * Math.min(1, mm3 / 8) + DEEP_PER_CM3 * mm3 / 1000), name);
  for (const [name, deep] of dural) charge('vessels', DURAL_ARTERY_HIT, name, deep);
  for (const n of cut) charge('vessels', SPHENOPARIETAL.cut, `${n}, cut`);
  // The dearest place a vessel was closed counts in full, and closing it again a quarter (the sphenoparietal sinus: nothing, SINCE_7).
  for (const [name, { heading, each }] of closed) {
    const most = Math.max(...each), once = /sphenoparietal sinus/i.test(name) && rules >= (SINCE_7[op.id] || Infinity);
    charge(heading, once ? most : most + 0.25 * (each.reduce((a, v) => a + v, 0) - most), `${name}, coagulated`);
  }
  // Past a heading's cap nothing more is lost, and what is listed under it adds up to the cap.
  for (const k of Object.keys(lost)) {
    if (lost[k] <= caps[k]) continue;
    for (const h of items) if (h.heading === k) h.points *= caps[k] / lost[k];
    lost[k] = caps[k];
  }
  items.sort((a, b) => b.points - a.points);
  // The deepest is the one named, if a vessel was opened.
  const worst = events.reduce((a, v) => (!a || v.depth > a.depth ? v : a), null);
  const critical = worst && { name: worst.name, how: worst.how, depth: worst.depth, closed: worst.how === 'coagulated' };
  return { lost, items, critical, events };
}

/** Count, by label, the cells of `vol` that are gone and belong to something: `owns(i, row)` says whether cell i does. */
function tally(op, vol, owns) {
  const count = {};
  if (!vol || !vol.active || vol.bounds.isEmpty()) return count;
  const { min, max } = vol.bounds, b = vol.indexBox(min.x, min.y, min.z, max.x, max.y, max.z), { nx, ny, data } = vol, label = op.label;
  for (let z = b.z0; z <= b.z1; z++) {
    for (let y = b.y0; y <= b.y1; y++) {
      const row = y + z * ny;
      let i = b.x0 + row * nx;
      for (let x = b.x0; x <= b.x1; x++, i++) {
        if (data[i] <= 127 || (label[i] > 0 && label[i] < WIDE) || !owns(i, row)) continue;
        count[label[i]] = (count[label[i]] || 0) + 1;
      }
    }
  }
  return count;
}

/**
 * Bone that should have been left: taken outside the operation's field, or from a part of it that
 * has to stay (an orbital wall, the front of the condyle). `carve` and `grid` are the viewer's. In an operation inside
 * the brain the same goes for brain: `soft` is { resect, brainGrid }.
 */
export function strayBone(op, carve, grid, soft = null, rules = RULES[op.id]) {
  const lost = {}, items = [];
  if (carve.active && !carve.bounds.isEmpty()) grid.fill();
  const bone = tally(op, carve, (i) => grid.owner[i] !== 0);
  const generous = rules >= (SINCE_12[op.id] || Infinity), { free, per, cap } = generous ? STRAY : STRAY_WAS;
  const v = op.grid.voxel, cm3 = ((bone[0] || 0) + (generous ? 0 : bone[WIDE] || 0)) * v ** 3 / 1000;
  lost.stray = Math.min(cap, per * Math.max(0, cm3 - free));
  if (lost.stray >= 0.05) items.push({ heading: 'stray', name: `Bone taken outside the field, ${cm3.toFixed(1)} cm³`, points: lost.stray });
  let brain = {};
  if (op.soft && soft && soft.resect.active) {
    const g = soft.brainGrid;
    const across = rules >= (SINCE_4[op.id] || Infinity) ? ACROSS : [], cells = across.map(() => 0);
    const which = across.length ? [-1, ...g.parts.map((p) => across.findIndex((a) => a.is(p)))] : null; // for each part of the brain, plus one
    brain = tally(op, soft.resect, (i, row) => {
      if (!g.filled[row]) g.column(row);
      const k = which ? which[g.owner[i]] : -1;
      if (k >= 0) cells[k]++;
      return g.owner[i] !== 0 && k < 0;
    });
    across.forEach((a, k) => {
      const took = cells[k] * v ** 3 / 1000, points = Math.min(CORTEX.cap, CORTEX.per * Math.max(0, took - CORTEX.free));
      if (points >= 0.05) { lost[a.id] = points; items.push({ heading: `stray-${a.id}`, name: `${a.title}, ${took.toFixed(1)} cm³`, points }); }
    });
    const out = ((brain[0] || 0) + (brain[WIDE] || 0)) * v ** 3 / 1000;
    lost.brain = Math.min(BRAIN_CAP, BRAIN_PER_CM3 * Math.max(0, out - BRAIN_FREE));
    if (lost.brain >= 0.05) items.push({ heading: 'stray-brain', name: `Brain taken outside the temporal lobe, ${out.toFixed(1)} cm³`, points: lost.brain });
  }
  for (const g of op.guards) {
    const n = (g.of === 'brain' ? brain : bone)[g.label] || 0;
    const points = Math.min(g.cap, g.per_mm2 ? n * v * v * g.per_mm2 : n * v ** 3 / 1000 * g.per_cm3);
    if (points >= 0.05) { lost[g.id] = points; items.push({ heading: g.id, name: g.title, points }); }
  }
  return { lost, items };
}

const sum = (o) => Object.values(o).reduce((a, v) => a + v, 0);
/** The health that harm alone has left. */
export const unharmed = (...harms) => Math.max(0, HEALTH - harms.reduce((a, h) => a + sum(h.lost), 0));
/** The health bar: what harm has left, less what `seconds` of time have drained. */
export const healthAt = (left, seconds, op = null, rules = op ? RULES[op.id] : 0) => Math.max(0, left - drain(op, rules) * seconds / 60);
/** What a minute takes from safety. */
export const drain = (op, rules) => (op && DRAIN_WAS[op.id] && !since11(op, rules) ? DRAIN_WAS[op.id] : op?.drain ?? TIME_PER_MIN);

// ---------------------------------------------------------------- the operation

/**
 * How far each zone has been opened, 0 to 1. A zone marked `lift` counts its bone that came away
 * in pieces, and the bone drilled away in it only up to as much again: the cuts that freed the
 * pieces count, bone ground away instead of lifted does not. A line of sight there is lifted when
 * half its cells are.
 */
function opened(op, carve, resect) {
  const share = (z, lifted, drilled, of) => (z.lift ? lifted + Math.min(drilled, lifted) : lifted + drilled) / of;
  return op.zones.map((z) => {
    const d = z.of === 'brain' ? resect.data : carve.data;
    if (!z.view) {
      let lifted = 0, drilled = 0;
      for (const i of z.at) if (d[i] === LIFTED) lifted++; else if (d[i] > 127) drilled++;
      return share(z, lifted, drilled, z.at.length);
    }
    const n = z.line.count, all = new Uint16Array(n), gone = new Uint16Array(n), up = new Uint16Array(n);
    for (let k = 0; k < z.at.length; k++) {
      const v = d[z.at[k]], l = z.line[k];
      all[l]++;
      if (v > 127) gone[l]++;
      if (v === LIFTED) up[l]++;
    }
    let lifted = 0, drilled = 0;
    for (let k = 0; k < n; k++) {
      if (gone[k] < OPEN * all[k]) continue;
      if (2 * up[k] >= all[k]) lifted++; else drilled++;
    }
    return share(z, lifted, drilled, n);
  });
}

const round = (v, n = 1) => Math.round(v * 10 ** n) / 10 ** n;

/**
 * How many of the parts that count lifted bone one piece holds, at most, of how many: a part is held from the share `held` of
 * its cells on. Pieces are told apart by the cuts between them, which were drilled, so this can be asked of the volume alone.
 */
function inOnePiece(op, { data: d, nx, ny }) {
  const parts = op.zones.filter((z) => z.lift), least = new Map(parts.map((z) => [z.label, op.whole.held * z.cells]));
  let best = 0;
  const seen = new Set(), steps = [1, -1, nx, -nx, nx * ny, -nx * ny];
  for (const z of parts) for (const first of z.at) {
    if (d[first] !== LIFTED || seen.has(first)) continue;
    const queue = [first], count = new Uint32Array(256);
    seen.add(first);
    for (let q = 0; q < queue.length; q++) {
      const i = queue[q];
      count[op.label[i]]++;
      for (const s of steps) if (d[i + s] === LIFTED && !seen.has(i + s)) { seen.add(i + s); queue.push(i + s); }
    }
    let held = 0;
    for (const [label, n] of least) if (count[label] >= n) held++;
    best = Math.max(best, held);
  }
  return { held: best, of: parts.length };
}
/** The last answer of inOnePiece, for as long as no more bone has come away: it is asked many times during a stroke. */
let asked = null;
function wholeOf(op, carve) {
  let lifted = 0, sum = 0;
  for (const z of op.zones) if (z.lift) for (const i of z.at) if (carve.data[i] === LIFTED) { lifted++; sum = (sum + i) % 4294967291; }
  if (!asked || asked.op !== op || asked.lifted !== lifted || asked.sum !== sum) asked = { op, lifted, sum, ...inOnePiece(op, carve) };
  return asked;
}

/** The share of a zone that has to be opened for all its points, under these rules. */
export const fullAt = (op, z, rules = RULES[op.id]) => (FULL_WAS[op.id] && rules < FULL_WAS[op.id].until && FULL_WAS[op.id][z.id]) || z.full;
const FULL_WAS = { 'temporal-lobectomy': { until: 6, lateral: 0.8, hippocampus: 0.8, parahippocampal: 0.8, uncus: 0.75, amygdala: 0.75 } };

/**
 * The progress bar, and what it is made of. May be asked while a stroke is under way. `resect` is the brain taken, for an
 * operation inside it.
 */
export function progressOf(op, carve, strokes, resect = null, rules = RULES[op.id]) {
  const share = opened(op, carve, resect);
  const zones = op.zones.map((z, k) => ({
    id: z.id, title: z.title, about: z.about, points: z.points, opened: round(share[k], 3),
    earned: z.points * Math.min(1, share[k] / fullAt(op, z, rules)),
  }));
  const zonePoints = zones.reduce((a, z) => a + z.points, 0);
  const fromZones = zones.reduce((a, z) => a + z.earned, 0);
  // One flap is the aim: the largest piece counts, and only as far as it is this operation's flap.
  const cm3 = Math.max(0, ...strokes.map((e) => e.freed || 0)) / 1000;
  const flap = op.flap.points * Math.min(1, cm3 / op.flap.full_cm3) * Math.min(1, 2 * fromZones / zonePoints);
  // Inside the brain: the dura opened, and the largest piece that came away whole, as far as it is of the temporal lobe.
  const add = (id, title, points, k) => { zones.push({ id, title, points, opened: round(k, 3), earned: points * Math.min(1, k) }); return points * Math.min(1, k); };
  let more = 0;
  if (op.whole) { // all of it or nothing: the one piece is what it is for
    const { held, of } = wholeOf(op, carve), earned = held === of ? op.whole.points : 0;
    zones.push({ id: 'whole', title: WHOLE, points: op.whole.points, opened: round(held / of, 3), earned });
    more += earned;
  }
  if (op.dura) more += add('dura', 'Dura opened', op.dura.points, strokes.reduce((a, e) => a + (Number(e.torn) || 0) + (Number(e.reflected) || 0), 0) / 100 / op.dura.full_cm2);
  if (op.piece) {
    const largest = Math.max(0, ...strokes.map((e) => Number(e.brainPiece) || 0)) / 1000;
    let whole = 0;
    if (largest) for (const i of op.zones.find((z) => z.id === 'lateral').at) if (resect.data[i] === LIFTED) whole++;
    more += add('piece', 'Temporal pole in one piece', op.piece.points, Math.min(largest, whole * op.grid.voxel ** 3 / 1000) / op.piece.full_cm3);
  }
  return { progress: fromZones + flap + more, zones, flap: { cm3, earned: flap, points: op.flap.points } };
}

/** Score a run. `outcome` is 'completed' or 'critical'; a critical run scores zero. */
export function evaluate(op, { carve, grid, resect = null, brainGrid = null, strokes, seconds, outcome, rules = RULES[op.id] }) {
  if (carve.nx !== op.grid.size[0] || carve.ny !== op.grid.size[1] || carve.nz !== op.grid.size[2]) {
    throw new Error('The scoring data was made for another version of the atlas: run tools/build_compete.py');
  }
  const { progress, zones, flap } = progressOf(op, carve, strokes, resect, rules);
  const harm = damage(op, strokes, rules), stray = strayBone(op, carve, grid, { resect, brainGrid }, rules);
  const left = unharmed(harm, stray);
  // Both rounded first, so that the two numbers on the screen add up to the third.
  const alive = outcome === 'completed', health = alive ? round(healthAt(left, seconds, op, rules)) : 0, done = alive ? round(progress) : 0;
  return {
    rules: RULES[op.id], surgery: op.id, outcome, score: round(health + done), health, progress: done, seconds: Math.round(seconds),
    time_lost: round(left - healthAt(left, seconds, op, rules)),
    flap: { cm3: round(flap.cm3), earned: round(flap.earned), points: flap.points },
    zones: zones.map((z) => ({ ...z, earned: round(z.earned) })),
    harm: [...harm.items, ...stray.items].sort((a, b) => b.points - a.points)
      .map((h) => ({ ...h, points: round(h.points), ...(h.depth ? { depth: round(h.depth) } : {}) })).slice(0, 100),
    critical: harm.critical,
  };
}
