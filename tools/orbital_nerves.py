"""The nerves of the eye muscles, from the cavernous sinus through the superior orbital fissure.

In the dataset the oculomotor nerve goes straight on through the optic strut and comes into the orbit beside the optic
nerve, as if by the optic canal (on the left it runs into the optic nerve). The trochlear nerve goes under and through
the optic nerve, and the abducens nerve through the wall of the internal carotid artery and the bone in front of it.

Here they are led through the fissure in the order they have there (Lieber and Fernandez-Miranda, Anatomy of the Orbit,
J Neurol Surg B 2020;81:319-332): the oculomotor nerve under the anterior clinoid process and just lateral to the
optic strut, where it divides, the superior division above and the inferior below, with the nasociliary nerve beside
them; the trochlear nerve above, medial to the frontal nerve, crossing over to the superior oblique; and the abducens
nerve lateral to the carotid and medial to the ophthalmic nerve, then lowest in the fissure. The dataset's own courses
are kept behind and in front of that.

COURSE gives where each should run at some places along z, on the right (the left is the mirror image); from there
the nerves are moved off bone, the optic nerve, the carotid and one another. Called by tools/build_layers.py.
"""
import re

import numpy as np

STEP = 0.5            # mm along z between the places a course is worked out at
# name: (radius, mm; [(z, x, y), ...]). The first and the last place are where it leaves its old course and rejoins it.
COURSE = {
    r'^%s oculomotor nerve$': (0.60, [(24, None, None), (26, -17.3, -0.9), (28, -17.7, -1.1), (30, -18.1, -1.9), (32, -18.0, -2.2),
                                      (34, -17.9, -1.5), (36, -18.7, -0.7), (38, -19.4, -0.2), (40.5, None, None)]),
    r'^inferior branch of %s oculomotor nerve$': (0.50, [(29.3, -18.0, -1.9), (31, -18.0, -2.4), (33, -17.7, -2.7), (34, -17.5, -3.2), (36, -17.9, -4.2), (38, -18.0, -5.5), (40, None, None)]),
    r'^superior branch of %s oculomotor nerve$': (0.45, [(35.3, -18.4, -1.2), (37, -19.7, -1.0), (39, -21.0, -1.2), (41, -21.9, -1.6), (42.5, -22.3, -2.4), (45, None, None)]),
    r'^%s nasociliary nerve$': (0.35, [(28, None, None), (32, -19.5, -1.5), (34, -19.1, -1.9), (36, -19.0, -1.5), (38, -18.3, -0.4), (41, None, None)]),
    r'^%s trochlear nerve$': (0.60, [(24, None, None), (28, -19.3, -1.1), (30, -20.0, -0.9), (32, -20.2, -0.8), (34, -20.0, -0.8), (36, -19.7, 0.0),
                                     (38, -19.2, 0.8), (40, -18.3, 1.1), (42, -17.4, 1.0), (45, -16.7, 0.4), (48, -17.0, -0.5), (51, None, None)]),
    r'^%s abducens nerve$': (0.40, [(10, None, None), (12.5, -16.6, -14.6), (14, -17.0, -13.0), (16, -17.0, -10.5), (18, -16.6, -6.5), (20, -16.3, -5.8), (22, -16.4, -5.6), (24, -16.7, -5.3), (26, -17.2, -5.0),
                                    (28, -17.7, -4.8), (30, -18.0, -4.6), (32, -17.8, -4.5), (34, -18.3, -4.1), (36, -19.4, -3.4), (38, -20.6, -2.5), (40, -21.6, -2.0), (42, None, None)]),
}
FIXED = {r'^%s ophthalmic nerve$': 0.85, r'^%s (frontal|lacrimal) nerve$': 0.6}    # these stay, and are kept clear of
ONE = [('^%s oculomotor', '^inferior branch', 33.5), ('^%s oculomotor', '^superior branch', 36.5), ('^inferior branch', '^superior branch', 36.5)]    # one nerve up to there


def middle(v, z, reach=0.7):
    """The middle of a nerve at each of the places z."""
    out = np.full((len(z), 2), np.nan)
    for i, a in enumerate(z):
        m = np.abs(v[:, 2] - a) < reach
        if m.sum() >= 4:
            out[i] = (v[m, :2].min(0) + v[m, :2].max(0)) / 2
    return out


def smooth(a, n):
    for _ in range(n):
        b = np.concatenate([a[:1], a, a[-1:]])
        a = (b[:-2] + 2 * b[1:-1] + b[2:]) / 4
    return a


def reroute(parts, geo, side, solid):
    """Move the nerves of one side (1 right, -1 left). `solid(meshes)` gives a function (points) -> (distance outside,
    way out). Changes `geo`."""
    word, m = ('right' if side > 0 else 'left'), np.array([side, 1.0, 1.0])
    named = lambda what: [p for p in parts if p['kind'] == 'nerve' and re.search(what % word if '%s' in what else what, p['name'], re.I)]
    shape = lambda what: [(geo[p['id']][0] * m, geo[p['id']][1] if side > 0 else geo[p['id']][1][:, ::-1]) for p in parts
                          if re.search(what % word, p['name'], re.I)]
    walls = [(solid([(geo[p['id']][0], geo[p['id']][1]) for p in parts if p['kind'] == 'bone']), 0.1),
             (solid([(geo[p['id']][0], geo[p['id']][1]) for p in named('^%s optic nerve$')]), 0.15),
             (solid([(geo[p['id']][0] * ([-1, 1, 1] if side < 0 and p.get('mirrorName') else 1), geo[p['id']][1]) for p in parts
                     if re.search('^right internal carotid artery, intracranial' if any(q.get('mirrorName') and re.search('^right internal carotid artery, intracranial', q['name'], re.I) for q in parts)
                                  else '^%s internal carotid artery, intracranial' % word, p['name'], re.I)]), 0.1)]
    lines = []
    for what, (r, way) in COURSE.items():
        p, = named(what)
        v = geo[p['id']][0] * m
        z = np.arange(way[0][0], way[-1][0] + STEP / 2, STEP)
        old = middle(v, z)
        ok = np.isfinite(old[:, 0])
        old = np.stack([np.interp(z, z[ok], old[ok, d]) for d in range(2)], 1)
        at = np.array([w[0] for w in way])
        there = np.array([[np.interp(w[0], z, old[:, d]) if w[1] is None else w[1 + d] for d in range(2)] for w in way])
        goal = smooth(np.stack([np.interp(z, at, there[:, d]) for d in range(2)], 1), 3)
        goal[0], goal[-1] = there[0], there[-1]
        lines.append(dict(p=p, r=r, z=z, old=old, goal=goal, x=goal.copy(), what=what, free=way[0][1] is not None))
    still = []
    for what, r in FIXED.items():
        for p in named(what):
            still.append((r, geo[p['id']][0] * m))
    grid = np.arange(10, 55, STEP)
    still = [(r, middle(v, grid)) for r, v in still]
    together = lambda a, b, z: any((a['what'].startswith(i) and b['what'].startswith(j) or b['what'].startswith(i) and a['what'].startswith(j)) and z < e for i, j, e in ONE)
    for it in range(400):
        for a in lines:
            push = 0.08 * (a['goal'] - a['x'])
            for b in lines:
                if b is a:
                    continue
                k = np.round((a['z'] - b['z'][0]) / STEP).astype(int)
                hit = (k >= 0) & (k < len(b['z'])) & ~np.array([together(a, b, z) for z in a['z']])
                d = a['x'][hit] - b['x'][k[hit]]
                n = np.maximum(np.linalg.norm(d, axis=1), 1e-3)
                push[hit] += 0.3 * np.maximum(a['r'] + b['r'] + 0.1 - n, 0)[:, None] * d / n[:, None]
            for r, c in still:
                q = c[np.clip(np.round((a['z'] - grid[0]) / STEP).astype(int), 0, len(grid) - 1)]
                d = a['x'] - q
                n = np.maximum(np.linalg.norm(d, axis=1), 1e-3)
                push += np.nan_to_num(0.5 * np.maximum(a['r'] + r + 0.05 - n, 0)[:, None] * d / n[:, None])
            q = np.concatenate([a['x'], a['z'][:, None]], 1) * m
            for f, room in walls:
                far, out = f(q)
                push += 0.4 * (np.maximum(a['r'] + room - far, 0)[:, None] * out * m)[:, :2]
            if not a['free']:
                push[0] = 0
            push[-1] = 0
            size = np.linalg.norm(push, axis=1, keepdims=True)
            a['x'] += push * np.minimum(1, 0.25 / np.maximum(size, 1e-9))
            by = smooth(a['x'] - a['goal'], 1)
            by[-1] = 0
            if not a['free']:
                by[0] = 0
            a['x'] = a['goal'] + by
    for a in lines:
        v, f = geo[a['p']['id']]
        w = v * m
        move = smooth(a['x'] - a['old'], 2)
        move[-1] = 0
        if not a['free']:
            move[0] = 0
        on = w[:, 2] < a['z'][-1]
        if not a['free']:
            on &= w[:, 2] > a['z'][0]
        by = np.stack([np.interp(w[:, 2], a['z'], move[:, d]) for d in range(2)] + [np.zeros(len(w))], 1) * on[:, None]
        geo[a['p']['id']] = ((w + by) * m, f)
        q = np.concatenate([a['x'], a['z'][:, None]], 1) * m
        print('  %s: moved by up to %.1f mm; in bone %d, optic nerve %d, carotid %d of %d places' % (
            a['p']['name'], np.linalg.norm(by, axis=1).max(), *[(g(q)[0] < 0).sum() for g, _ in walls], len(q)))
    return lines
