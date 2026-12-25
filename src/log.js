// A record of what was done with the bone tools during this visit: every stroke, what bone it
// took, which soft structures the tool reached and how far into them, and anything that changes
// what a stroke means (undo, structures shown or hidden). It is there so that a piece of work
// can be reviewed or scored afterwards. Nothing is sent anywhere; it is kept in the page until
// it is saved to a file or the page is closed.
//
// Events, oldest first. `t` is seconds since the page loaded.
//   stroke      tool, size (burr, mm), advanced, ms, removed { bone: mm3 }, contacts [...],
//               freed (mm3 of bone that came loose, advanced mode), blocked (the advanced
//               craniotome met bone too thick for it), torn (mm2 of dura opened), undone (set later by an undo),
//               divided [names] (vessels on the dura that were cut where the knife or the burr went through it),
//               crossed [names] (of those, the ones the knife's blade itself went through; the others were distal to them),
//               onFlap [names] (vessels on the dura that went whole with a flap the knife let fold back),
//               severed [names] (vessels the burr went through, or the aspirator tore by being held on them),
//               coagulated [{ name, id, kind, group, at, width, along, shown, sinus }] (vessels the bipolar closed: where, how wide
//               in mm, how far along the vessel, 0 to 1, and for a vein of Trolard how far
//               from the superior sagittal sinus, mm)
//               periorbita (true: the burr opened the periorbita, which is not drawn),
//   refused     tool, reason: a stroke the tool would not start
//   undo        what: 'bone' or 'structures'
//   restore     what: 'bone' or 'all'
//   visibility  shown [...names], hidden [...names]
//   mode        advanced: true or false
// Structures under dura that is whole are not touched, so they are not listed.
// A contact is { name, kind, group, depth, samples, shown }: depth is the most the tool
// overlapped the structure, in mm (never more than the tool's radius), samples how many
// positions of the tool touched it, shown whether the structure was displayed at the time.

/** The four headings contacts are counted under. */
export const CONTACT_CLASS = { dura: 'dura', brain: 'brain', ventricle: 'brain', artery: 'vessels', vein: 'vessels', nerve: 'nerves' };

export const log = {
  events: [],
  onchange: null,

  add(type, fields = {}) {
    const e = { t: Math.round(performance.now() / 10) / 100, type, ...fields };
    this.events.push(e);
    if (this.onchange) this.onchange();
    return e;
  },

  clear() {
    this.events.length = 0;
    if (this.onchange) this.onchange();
  },

  /** Strokes that still stand (not undone), and what they touched, by class of structure. */
  summary() {
    const out = { strokes: 0, removed: 0, dura: tally(), brain: tally(), vessels: tally(), nerves: tally(), hidden: 0 };
    for (const e of this.events) {
      if (e.type !== 'stroke' || e.undone) continue;
      out.strokes++;
      for (const v of Object.values(e.removed)) out.removed += v;
      const seen = new Set();
      for (const c of e.contacts) {
        if (!c.shown) { out.hidden++; continue; }
        const k = out[CONTACT_CLASS[c.kind]];
        if (!k) continue;
        if (!seen.has(k)) { seen.add(k); k.strokes++; }
        k.deepest = Math.max(k.deepest, c.depth);
      }
    }
    return out;
  },

  json() {
    return JSON.stringify({ app: 'Pterion', saved: new Date().toISOString(), summary: this.summary(), events: this.events }, null, 1);
  },
};

function tally() { return { strokes: 0, deepest: 0 }; }
