#!/usr/bin/env python3
"""The brainstem and the cisterns about it: the pons, the tentorial edge, the trochlear nerve and the PCA.

Usage:  python3 tools/build_stem.py data      (after tools/build_deep.py, before tools/build_brain.py)

Needs numpy and scipy. Runs once on an atlas (it leaves `stem` in atlas.json).

In the dataset the pons is a block with a flat top that stands out from under the midbrain, a third too wide in front,
and with the medulla, the basilar artery and the veins it lies up to 4 mm in front of the clival dura, in the bone. The
free edge of the tentorium goes down into the side of the pons. There are two P2 segments side by side, and beside them
a "thalamogeniculate artery" as wide as they are, which comes from P1.

1.  The brainstem. Its outline from the interpeduncular fossa down to the pontomedullary sulcus is that of the average
    of the ten scans of tools/scan_fit.py (tools/stem_fit.npz), held off the clival dura far enough for the basilar
    artery. The fourth ventricle's floor is where the scans have it. `shaped` does this to build_brain.py's volume;
    here only what lies on the brainstem is moved.
2.  The vessels, nerve roots and veins on the brainstem go with its surface (`Pull`), less and less over FADE mm from it.
3.  The PCA. The two P2 become one, midway between them, and what came off either comes off it. The thalamogeniculate
    artery is a perforator of P2, of the size it has in cadavers (0.35 mm: Milisavljevic et al., Neurosurgery 1991;28:523).
4.  The tentorium. Its free edge goes beside the midbrain and upper pons, under the temporal lobe, and on over the roof
    of Meckel's cave to the cavernous sinus. The sheet follows, less and less towards where it is attached.
5.  The trochlear nerve goes round the brainstem at the pontomesencephalic sulcus, along the free edge and just under it,
    and into the wall of the cavernous sinus. It is 0.8 mm wide in the cistern, about as measured in cadavers.

Viewer space: X = patient left, Y = superior, Z = anterior, mm.
"""
import os
import re
import sys

import numpy as np
from scipy import ndimage as ndi
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import courses as C       # noqa: E402

FIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stem_fit.npz')
LO, SHAPE, H = np.array([-36.0, -66, -46]), (144, 204, 136), 0.5
FIFTH = re.compile(r'trigeminal|ophthalmic nerve|maxillary nerve|mandibular nerve', re.I)
STEM = re.compile(r'half of (pons|midbrain|medulla)', re.I)
LEVEL = 0.62           # of the white matter's signal: the surface of the brainstem in the average scan
TOP = (2.0, 9.0)       # y: the scans' outline holds below the first, the dataset's above the second
FOOT = (-22.0, -31.0)  # and likewise further down
GAP = (3.3, 1.8)       # mm between brainstem and clival dura, in the midline and 9 mm beside it
CORD = (-40.0, -54.0)  # y over which that is let go below the foramen magnum
WAIST = 1.4            # mm: the most that is added to the side of the midbrain
FADE = (2.5, 9.0)      # mm from the brainstem over which what lies there ceases to go with it
RIDES = {'Posterior cerebral artery', 'Vertebrobasilar system', 'Circle of Willis', 'Deep cerebral veins', 'Neck arteries',
         'Jugular and neck veins', 'Cranial nerves in the neck'}
MERGED = ('FJ5161', 'FJ1714')          # the P2 that stays, and the one that is merged with it
GENICULATE, BASAL, TENT = 'FJ1675', 'FJ5046', 'FJ7446'
WIDER, NARROWER = 1.2, 0.6             # P2 to 2.1 mm, the basal vein to 2.2 mm
# The top of the fourth ventricle, from the end of the aqueduct back to where the scans have the floor: place, radius.
FUNNEL = (((-0.4, 0.0, -11.3), 1.2), ((0.0, -12.0, -22.0), 2.6))
VELUM = 1.6            # mm: thickness of the roof there
TENTORIAL = 0.3        # mm: the most for the radius of the two tentorial arteries of the carotid
PERFORATOR = 0.18                      # mm: radius
# The tentorium, right side: z, the free edge (x, y), and where the sheet is held (x, y; None: where it is).
EDGE = [(12, (-14.2, -1.9), (-15.6, -3.4)), (9, (-14.9, -2.7), (-16.5, -4.6)), (6, (-16.3, -3.0), (-19.5, -6.2)),
        (3, (-17.2, -3.2), (-21.5, -7.2)), (0, (-17.6, -3.2), (-22.5, -8.0)), (-3, (-17.8, -3.0), (-23.5, -9.3)),
        (-6, (-17.7, -2.7), (-25.5, -11.8)), (-9, (-17.4, -2.3), None), (-12, (-16.7, -1.6), None), (-15, (-15.6, -0.3), None),
        (-18, (-13.4, 1.7), None), (-21, None, None), (-60, None, None)]
# The trochlear nerve, right side.
TROCHLEAR = [(-0.3, -1.2, -17.6), (-4, -1.4, -17.6), (-8, -1.6, -15.8), (-11.5, -1.8, -13.0), (-14.6, -2.2, -9.5), (-16.4, -2.7, -6),
             (-17.0, -3.2, -2.5), (-17.0, -3.7, 1), (-16.9, -4.2, 4.5), (-17.0, -4.3, 8), (-17.8, -3.4, 12), (-18.3, -2.2, 16),
             (-18.7, -1.3, 20), (-19.0, -1.0, 24)]
UNDER = 0.9            # mm between the middle of the sheet and an artery under it
NERVE = (0.40, 0.60)   # mm: its radius in the cistern, and further on

unit = C.unit


def step(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def sdf(m):
    return (ndi.distance_transform_edt(~m) - ndi.distance_transform_edt(m)).astype(np.float32) * H


def at(a, p, order=1):
    q = np.clip((np.asarray(p, float) - LO) / H - 0.5, 0, np.array(a.shape) - 1.001)
    return ndi.map_coordinates(a, q.T, order=order, mode='nearest', output=np.float32)


def slope(a, p):
    return unit(np.stack([at(a, p + 0.5 * u) - at(a, p - 0.5 * u) for u in np.eye(3)], 1))


class Stem:
    """Signed distances (mm, negative inside) to the brainstem as it was (`old`) and is to be (`new`), and to the clival
    dura and the bone in front of it (`wall`). The same on both sides."""
    def __init__(self, parts, mesh):
        g = BB.Grid(LO, LO + np.array(SHAPE) * H, H)
        old, dura, ventricle = (np.zeros(SHAPE, bool) for _ in range(3))
        for m in parts:
            for mirrored in (False, True) if m.get('mirrorName') else (False,):
                into = (old if STEM.search(m['name']) else dura if m['id'] == 'FJ3890' else
                        ventricle if re.search('fourth ventricle$', m['name'], re.I) else None)
                if into is not None:
                    got = BB.solid(*mesh(m, mirrored), g)
                    if got:
                        BB.paint(into, got[0], got[1], True)
        ventricle = ndi.binary_dilation(ventricle)      # it is drawn with a gap to the pons
        x, y, z = (LO[k] + (np.arange(SHAPE[k]) + 0.5) * H for k in range(3))
        x, y, z = np.abs(x)[:, None, None], y[None, :, None], z[None, None, :]
        dura |= dura[::-1]
        front = dura & (x < 17) & (y < 1) & (z > -14 + np.minimum(0, (y + 30) * 0.4))
        wall = np.cumsum(front, 2) > 0
        # Where the dura ends, at the foramen magnum, its last level is carried on.
        some = wall.any(2)
        for i in range(SHAPE[0]):
            js = np.nonzero(some[i])[0]
            if len(js):
                wall[i, :js[0]] = wall[i, js[0]]
        self.wall = sdf(wall)
        fit = np.load(FIT)
        ijk = np.stack(np.meshgrid(*[np.arange(n) for n in SHAPE], indexing='ij'), -1).reshape(-1, 3)
        q = (LO + (ijk + 0.5) * H - fit['lo']) / float(fit['h']) - 0.5
        scan, self.v4 = (ndi.map_coordinates(fit[k].astype(np.float32) / 200, q.T, order=1, mode='constant', cval=0).reshape(SHAPE) for k in ('t1', 'v4'))
        target = sdf(scan > LEVEL)
        o = sdf(old)
        self.old = o = (o + o[::-1]) / 2
        # The floor of the fourth ventricle, less and less of it towards the obex.
        floor = (ventricle | ventricle[::-1]) & (target < 0) & (x < 11) & (y < 2) & (z > -24) & (o < 9 * step((y + 34) / 13))
        # Where the pons goes over into the midbrain the dataset has a step: some of that is filled.
        waist = (target < 0) & (o < WAIST * step((y + 5) / 4) * step((TOP[1] - y) / 4)) & (z > -13) & (z < 2) & (x < 15.5)
        full = sdf((o < 0) | floor | waist)
        hold = 12 * (step((y - TOP[0]) / (TOP[1] - TOP[0])) + step((FOOT[0] - y) / (FOOT[0] - FOOT[1])))
        gap = GAP[0] + (GAP[1] - GAP[0]) * step((x - 2) / 7) - 14 * step((CORD[0] - y) / (CORD[0] - CORD[1]))
        new = np.maximum(np.maximum(full, target - hold), gap - self.wall)
        new = ndi.gaussian_filter(new, 1.6)
        self.new = (new + new[::-1]) / 2


class Pull:
    """How far what lies on the brainstem goes when its surface does."""
    def __init__(self, s):
        self.s = s
        m = s.old < 0
        p = LO + (np.argwhere(m & ~ndi.binary_erosion(m)) + 0.5) * H
        p = p[at(s.new, p) > -3]
        self.tree = cKDTree(p)
        d, k = self.tree.query(p, 60)
        w = np.exp(-(d / 2.0) ** 2 / 2)
        w /= w.sum(1, keepdims=True)
        q = p.copy()
        for _ in range(8):
            q = q - np.maximum(at(s.new, q), 0)[:, None] * slope(s.new, q)
            q = p + ((q - p)[k] * w[:, :, None]).sum(1)
        self.by = q - p

    def __call__(self, p):
        d, k = self.tree.query(p, 40)
        w = np.exp(-((d - d[:, :1]) / 2.5) ** 2 / 2)
        by = (self.by[k] * w[:, :, None]).sum(1) / w.sum(1, keepdims=True)
        out = np.maximum(at(self.s.old, p), 0)
        inside = np.maximum(-at(self.s.new, p), 0)
        return by * ((1 - step((out - FADE[0]) / (FADE[1] - FADE[0]))) * (1 - step((inside - 4) / 8)))[:, None]


def settled(c, r, s, chains, sink=0.5, under=None):
    """Places along a tube, brought out of the brainstem and in from the dura; and under the tentorium."""
    c = c.copy()
    for ch in chains:
        p = c[ch]
        was = p.copy()
        for _ in range(60):
            push = np.maximum(sink * r[ch] - at(s.new, p), 0)[:, None] * slope(s.new, p)
            push += np.maximum(r[ch] + 0.25 - at(s.wall, p), 0)[:, None] * slope(s.wall, p)
            if under is not None:
                push += under.clear(p, r[ch])
            if np.abs(push).max() < 0.05:
                break
            if len(ch) > 6:
                push = ndi.gaussian_filter1d(push, 1.5, axis=0, mode='nearest')
            p = p + 0.6 * push
        c[ch] = was + (ndi.gaussian_filter1d(p - was, 1.2, axis=0, mode='nearest') if len(ch) > 6 else p - was)
    return c


def tube(c, r, n=9):
    """A closed tube along c."""
    c = np.asarray(c, float)
    r = np.broadcast_to(np.asarray(r, float), len(c))
    f = C.frames(C.tangents(c))
    a = np.arange(n) * 2 * np.pi / n
    v = (c[:, None] + r[:, None, None] * (np.cos(a)[None, :, None] * f[:, None, 0] + np.sin(a)[None, :, None] * f[:, None, 1])).reshape(-1, 3)
    i, j = np.arange(len(c) - 1)[:, None] * n, np.arange(n)[None]
    k = (j + 1) % n
    t = [np.stack(np.broadcast_arrays(i + j, i + k, i + n + k), -1).reshape(-1, 3),
         np.stack(np.broadcast_arrays(i + j, i + n + k, i + n + j), -1).reshape(-1, 3)]
    e, last = len(v), (len(c) - 1) * n
    v = np.concatenate([v, [c[0] - f[0, 2] * r[0] * 0.6, c[-1] + f[-1, 2] * r[-1] * 0.6]])
    t += [np.stack([np.full(n, e), k[0], j[0]], 1), np.stack([np.full(n, e + 1), last + j[0], last + k[0]], 1)]
    return v, np.concatenate(t)


def joined(tubes):
    v, f, n = [], [], 0
    for a, b in tubes:
        v.append(a)
        f.append(b + n)
        n += len(a)
    return np.concatenate(v), np.concatenate(f)


def spline(p, gap=0.6):
    p = np.asarray(p, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    q = PchipInterpolator(s, p)(np.linspace(0, s[-1], max(int(s[-1] / gap), 3) + 1))
    e = ndi.gaussian_filter1d(q, 2.0, axis=0, mode='nearest')
    e[0], e[-1] = q[0], q[-1]
    return e


class Edge:
    """The move of the tentorium (right side): of its free edge, and less and less towards where it is held."""
    def __init__(self, v):
        z = np.arange(-60, 13, 1.0)
        inner, outer = [], []
        for a in z:
            q = v[np.abs(v[:, 2] - a) < 0.8]
            if len(q) < 4:
                q = v[np.argsort(np.abs(v[:, 2] - a))[:12]]
            inner.append(q[q[:, 0] > q[:, 0].max() - 0.8, :2].mean(0))
            outer.append(q[q[:, 0] < q[:, 0].min() + 0.8, :2].mean(0))
        self.z = z
        self.a, self.b = (ndi.gaussian_filter1d(np.array(k), 1.0, axis=0, mode='nearest') for k in (inner, outer))
        way = EDGE[::-1]
        at_z = np.array([e[0] for e in way], float)

        def move(k, was):
            old = np.stack([np.interp(at_z, z, was[:, d]) for d in range(2)], 1)
            new = np.array([o if e[k] is None else e[k] for e, o in zip(way, old)])
            by = np.stack([np.interp(z, at_z, (new - old)[:, d]) for d in range(2)], 1)
            return ndi.gaussian_filter1d(by, 1.5, axis=0, mode='nearest')
        self.da, self.db = move(1, self.a), move(2, self.b)

    def lay(self, v):
        """Where the sheet has come to lie: its free edge, and the way it goes from there."""
        self.sheet = cKDTree(v)
        self.at = self.a + self.da
        self.to = np.zeros_like(self.at)
        for i, a in enumerate(self.z):
            q = v[(np.abs(v[:, 2] - a) < 1) & (v[:, 0] > self.at[i, 0] - 8) & (v[:, 0] < self.at[i, 0] - 2), :2]
            self.to[i] = q.mean(0) - self.at[i] if len(q) else (-1, -1)
        self.to = unit(ndi.gaussian_filter1d(unit(self.to), 1.5, axis=0, mode='nearest'))

    def clear(self, p, r):
        """The way for a tube to keep under the sheet."""
        a, to = (np.stack([np.interp(p[:, 2], self.z, k[:, d]) for d in range(2)], 1) for k in (self.at, self.to))
        down = np.stack([-to[:, 1], to[:, 0]], 1)
        d = p[:, :2] - a
        on = (p[:, 2] < 7) & (p[:, 2] > -20) & ((d * to).sum(1) > -r) & ((d * to).sum(1) < 12)
        need = np.clip(r + UNDER - (d * down).sum(1), 0, 3) * on
        push = np.concatenate([down * need[:, None], np.zeros((len(p), 1))], 1)
        # Behind the free edge, straight down from it.
        d, k = self.sheet.query(p)
        push[:, 1] -= np.clip(r + 0.2 + self.sheet.data[k, 1] - p[:, 1], 0, 3) * (p[:, 2] <= -20) * (d < r + 1.2)
        # And under the trochlear nerve.
        q = self.nerve[cKDTree(self.nerve[:, ::2]).query(p[:, ::2])[1]]
        beside = 1 - step((np.linalg.norm((p - q)[:, ::2], axis=1) - 1.5) / 1.5)
        push[:, 1] -= np.clip(r + NERVE[0] + 0.6 - (q - p)[:, 1], 0, 3) * beside
        return push

    def __call__(self, p):
        a, b, da, db = (np.stack([np.interp(p[:, 2], self.z, k[:, d]) for d in range(2)], 1) for k in (self.a, self.b, self.da, self.db))
        t = np.clip(((p[:, :2] - a) * (b - a)).sum(1) / np.maximum(((b - a) ** 2).sum(1), 0.5), 0, 1)[:, None]
        return np.concatenate([da * (1 - t) + db * t, np.zeros((len(p), 1))], 1)


def shaped(s, L, names, cls, g, keep=None):
    """Step 1, on build_brain.py's volume, but for the voxels in `keep`. Changes L."""
    lo = np.round((LO - g.lo) / g.h).astype(int)
    a, b = np.maximum(lo, 0), np.minimum(lo + SHAPE, L.shape)
    box = tuple(slice(p, q) for p, q in zip(a, b))
    sub = L[box]
    p = g.lo + (np.stack(np.meshgrid(*[np.arange(p, q) for p, q in zip(a, b)], indexing='ij'), -1).reshape(-1, 3) + 0.5) * g.h
    new, old = at(s.new, p).reshape(sub.shape), at(s.old, p).reshape(sub.shape)
    x, y = p[:, 0].reshape(sub.shape), p[:, 1].reshape(sub.shape)
    lab = {n.lower(): i + 1 for i, n in enumerate(names)}
    stem = np.isin(sub, [i + 1 for i, n in enumerate(names) if cls[i] == 'B' or re.search('nigra|red nucleus', n, re.I)])
    out = stem & (new > 0) & (y < TOP[1])
    sub[out] = 0
    v4 = [i + 1 for i, n in enumerate(names) if re.search('fourth ventricle$', n, re.I)]
    fill = (new < 0) & (old > -0.5) & np.isin(sub, v4 + [0]) & (y < TOP[1]) & (y > -34)
    (a0, r0), (a1, r1) = FUNNEL
    a0, way = np.array(a0), np.array(a1) - a0
    t = np.clip((p - a0) @ way / (way @ way), 0, 1)
    funnel = (np.linalg.norm(p - a0 - t[:, None] * way, axis=1) < r0 + (r1 - r0) * t).reshape(sub.shape) & (y < -0.5)
    fill &= ~funnel
    funnel &= stem | (sub == 0)
    if keep is not None:
        fill &= ~keep[box]
        funnel &= ~keep[box]
    for side, half in (('left', x > 0), ('right', x <= 0)):
        whose = np.isin(sub, [lab['%s half of %s' % (side, k)] for k in ('pons', 'midbrain', 'medulla oblongata')])
        near = ndi.distance_transform_edt(~whose, return_distances=False, return_indices=True)
        k = fill & half
        sub[k] = sub[tuple(n[k] for n in near)]
    # The ventricle behind its floor, where most of the scans have it and the pons has taken its room.
    behind = [i + 1 for i, n in enumerate(names) if cls[i] == 'Cb'] + [0]
    room = (at(s.v4, p).reshape(sub.shape) > 0.5) & (new > 0) & (y < -7) & np.isin(sub, behind)
    if keep is not None:
        room &= ~keep[box]
    sub[room | funnel] = v4[0]
    parted, n = ndi.label(np.isin(sub, v4), np.ones((3, 3, 3)))
    size = np.bincount(parted.ravel())
    size[0] = 0
    sub[(parted > 0) & (size[parted] < size.max())] = 0
    # Its roof up there, the superior medullary velum: without it the ventricle would lie open to the cistern.
    velum = (ndi.distance_transform_edt(~np.isin(sub, v4)) * g.h < VELUM) & (sub == 0) & (y < 0) & (y > -9)
    if keep is not None:
        velum &= ~keep[box]
    sub[velum & (x > 0)] = lab['left half of pons']
    sub[velum & (x <= 0)] = lab['right half of pons']
    # Nothing of it lies loose.
    parted, n = ndi.label(np.isin(sub, [i + 1 for i, k in enumerate(names) if cls[i] == 'B' or re.search('nigra|red nucleus', k, re.I)]))
    size = np.bincount(parted.ravel())
    size[0] = 0
    sub[(parted > 0) & (size[parted] < 0.02 * size.max())] = 0
    print('brainstem: %.2f ml outside its outline taken, %.2f ml added, %.2f ml of the fourth ventricle' % (out.sum() * g.h ** 3 / 1000, fill.sum() * g.h ** 3 / 1000, room.sum() * g.h ** 3 / 1000))


def main(data):
    meta, buf = BB.read_atlas(data)
    if meta.get('stem') or not meta.get('deep') or meta.get('led'):
        sys.exit('This wants an atlas that comes straight from tools/build_deep.py.')
    parts = {m['id']: m for m in meta['parts']}

    def mesh(m, mirrored=False):
        return BB.atlas_mesh(m, buf, mirrored)
    s = Stem(meta['parts'], mesh)
    pull = Pull(s)
    geo, tubes = {}, {}

    def of(m):
        """The part as a tube. It is moved by its middle, and its wall is made anew about that: a wall whose points are
        moved one by one is pinched where it bends."""
        if m['id'] not in tubes:
            tubes[m['id']] = C.Tube(m, m['name'], *mesh(m))
        return tubes[m['id']]

    # 2. What lies on the brainstem.
    for m in meta['parts']:
        if not (m['kind'] == 'nerve' or m['kind'] in ('artery', 'vein') and m['group'] in RIDES) or m['id'] in (MERGED[1], GENICULATE):
            continue
        v = mesh(m)[0]
        near = at(s.old, v) < FADE[1]
        if near.any() and v[near, 1].min() < TOP[1] and np.abs(pull(v)).max() > 0.05:
            t = of(m)
            by = pull(t.c)
            if FIFTH.search(m['name']):     # the root goes with the pons; what is in Meckel's cave stays
                by *= (1 - step((t.c[:, 2] + 8) / 8))[:, None]
            t.new = t.c + by

    # 3. The PCA.
    keep, gone = (C.Tube(parts[i], parts[i]['name'], *mesh(parts[i])) for i in MERGED)
    ch, was = keep.chains[0], gone.c[gone.chains[0]]
    half = (was[cKDTree(was).query(keep.c[ch])[1]] - keep.c[ch]) / 2
    keep.new[ch] = keep.c[ch] + ndi.gaussian_filter1d(half, 3, axis=0, mode='nearest')
    keep.new[ch] += pull(keep.new[ch])
    keep.new = settled(keep.new, keep.r, s, keep.chains, 1.3)
    keep.wide[:] = WIDER
    keep.wide[ch] = 1 + (WIDER - 1) * np.clip(np.minimum(np.arange(len(ch)), np.arange(len(ch))[::-1]) / 8, 0, 1)
    geo[MERGED[0]] = (keep.bent(), keep.f)
    p2 = keep.new[ch]
    trunk = [(keep.c[ch], p2), (was, p2[cKDTree(p2).query(was)[1]])]
    for m in meta['parts']:
        if m['kind'] != 'artery' or m['group'] not in ('Posterior cerebral artery', 'Circle of Willis') or m['id'] in MERGED + (GENICULATE,):
            continue
        t = of(m)
        by = np.zeros_like(t.c)
        for p in t.c[t.chains[0][[0, -1]]]:
            d, a, b = min(((np.linalg.norm(a - p, axis=1).min(), a, b) for a, b in trunk), key=lambda q: q[0])
            if d < 1.9:
                k = np.linalg.norm(a - p, axis=1).argmin()
                by += (b[k] - a[k] - pull(p[None])[0]) * (1 - step(np.linalg.norm(t.c - p, axis=1) / 7))[:, None]
        t.new = t.new + by
        if np.abs(by).max() > 0.05:
            print('  %s: root moved %.1f mm with P2' % (m['name'], np.linalg.norm(by, axis=1).max()))
    m = parts[GENICULATE]
    t = C.Tube(m, m['name'], *mesh(m))
    k = [c for c in t.chains if t.c[c][:, 2].max() < 0 and len(c) > 6]
    a = t.c[k[0]][t.c[k[0]][:, 2].argmax()]
    b = p2[np.linalg.norm(p2 - a, axis=1).argmin()]
    lines = [spline([b, (a + b) / 2 + [0, 0.4, 0], a])] + [ndi.gaussian_filter1d(t.c[c], 1.5, axis=0, mode='nearest') for c in k]
    geo[GENICULATE] = joined([tube(q, PERFORATOR * (np.ones(len(q)) if i == 0 else np.full(len(q), 0.8) if i == 1 else np.linspace(0.8, 0.6, len(q))))
                              for i, q in enumerate(lines)])
    print('  thalamogeniculate artery: %d pieces, off P2 at %s' % (len(lines), b.round(1)))
    m = parts[BASAL]
    t = of(m)
    ch = t.chains[0]
    t.wide[:] = NARROWER
    t.wide[ch] = 1 + (NARROWER - 1) * step(np.minimum(np.arange(len(ch)), np.arange(len(ch))[::-1]) / 10)

    # 4. The tentorium, and the arteries in it.
    sheet = mesh(parts[TENT])[0].astype(float)
    edge = Edge(sheet)
    geo[TENT] = (sheet + edge(sheet), mesh(parts[TENT])[1])
    for i in ('FJ5216', 'FJ5215'):      # only as far as they run in it
        t = of(parts[i])
        print('  %s: %.1f mm wide in the dataset' % (t.name, 2 * np.median(t.r)))
        t.wide = np.minimum(1, TENTORIAL / np.maximum(t.r, 0.05))
        t.new = t.new + edge(t.new) * (1 - step((cKDTree(sheet).query(t.new)[0] - 1.5) / 4))[:, None]
    edge.lay(geo[TENT][0])

    # 5. The trochlear nerve.
    for i, side in (('FJ4039', 1), ('FJ3981', -1)):
        t = C.Tube(parts[i], parts[i]['name'], *mesh(parts[i]))
        ch = t.chains[0]
        if t.c[ch[0], 2] > 0:
            ch = ch[::-1]
        ahead = ch[t.c[ch, 2] > TROCHLEAR[-1][2] + 1]
        way = spline(np.concatenate([TROCHLEAR, (t.c[ahead] * [side, 1, 1])[::6], (t.c[ahead[-1:]] * [side, 1, 1])]))
        r = np.interp(way[:, 2], (6, 16), NERVE)
        far = way[:, 2] > TROCHLEAR[-1][2]
        r[far] = np.minimum(np.maximum(t.r[ahead][cKDTree(t.c[ahead] * [side, 1, 1]).query(way[far])[1]], 0.3), NERVE[1])
        for _ in range(30):         # beside the brainstem, not in it
            push = (np.maximum(r + 0.15 - at(s.new, way), 0) * (way[:, 2] < 8))[:, None] * slope(s.new, way)
            push[:2] = 0
            way = way + ndi.gaussian_filter1d(push, 2, axis=0, mode='nearest')
        edge.nerve = way[way[:, 2] < 12]
        v, f = tube(way, ndi.gaussian_filter1d(r, 2, mode='nearest'), 12)
        geo[i] = (v * [side, 1, 1], f if side > 0 else f[:, ::-1])

    # The trunks and branches on the pons keep clear of it and of the dura.
    for m in meta['parts']:
        if m['kind'] in ('artery', 'vein') and m['id'] in tubes and m['id'] != BASAL \
                and m['group'] in ('Vertebrobasilar system', 'Deep cerebral veins', 'Circle of Willis') \
                and not re.search('central branch|spinal|dorsal medullary|posteromedian', m['name'], re.I):
            t = of(m)
            t.new = settled(t.new, t.r, s, t.chains, -99 if re.search('pontine artery', m['name'], re.I) else 0.5,
                            edge if re.search('superior cerebellar artery', m['name'], re.I) else None)

    for i, t in tubes.items():
        if i in geo or np.abs(t.new - t.c).max() < 0.05 and t.wide.min() > 0.99:
            continue
        for ch in t.chains:
            if len(ch) > 8:
                by = ndi.gaussian_filter1d(t.new[ch] - t.c[ch], 2.0, axis=0, mode='nearest')
                way = C.eased(t.c[ch] + by, t.r[ch])
                way[[0, -1]] = t.new[ch[[0, -1]]]
                t.new[ch] = t.c[ch] + ndi.gaussian_filter1d(way - t.c[ch], 1.0, axis=0, mode='nearest')
        geo[i] = (t.bent(), t.f)

    meta['parts'] = [m for m in meta['parts'] if m['id'] != MERGED[1]]
    meta['stem'] = 1
    size = BB.write_atlas(data, meta, buf, geo)
    print('%d parts moved with the brainstem; atlas %.1f MB' % (len(geo), size / 1e6))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
