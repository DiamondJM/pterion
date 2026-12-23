#!/usr/bin/env python3
"""Bring the last of the brain's surface vessels out of the cortex, and make them round.

Usage:  python3 tools/build_surface.py [atlas folder] [--list]     (after tools/build_under.py; once per atlas)

Three faults were left in the arteries and veins of the brain's surface.

-   Some still went into a gyrus and out of it again, most of them for a few mm.
-   Some ran in a channel closed all round within one gyrus: the brain had given way about them, not under them.
-   Some were flat as a ribbon, or pinched to a thread. courses.py makes an artery thin where it runs in the brain,
    and those that were brought out later stayed thin.

1.  Every such stretch is lifted towards the surface, by RISE at most. One further than DEEP from any place where a
    vessel can run gets a new course instead, the cheapest way (courses.Space) over the surface of the brain, or
    along a sulcus that the model has closed, near to where it ran. The ends stay on what they join. What branches off
    a vessel that has moved goes along with it at its root.
2.  A vessel with any of the faults gets a new round wall, a tube to each of its branches. It is as wide as it was, but
    a place narrower than what lies on both sides of it is filled up to them.
3.  Whatever of the brain lies over a vessel is pressed down under it (build_layers.press), and its pia with it. Each
    hemisphere gives way under its own vessels, so that those in the fissure between the two come to lie on it.
    A vessel deeper than ROOF in a narrow sulcus stays there. White matter that would show through its cortex is
    drawn back under it.

Left as they are: the trunks at the base, the perforating arteries, the veins on the walls of the ventricles, and the
vessels of brainstem and cerebellum. A vessel that had its mirror image on the left becomes two parts.

Needs numpy and scipy.
"""
import json
import multiprocessing
import os
import re
import sys
import time

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_layers as BL  # noqa: E402
import build_under as BU  # noqa: E402
import build_vessels as BV  # noqa: E402
import courses  # noqa: E402

H = 0.4               # mm: voxels
OPEN = 1.3            # mm: a gap in the brain narrower than twice this is a sulcus or a channel, not open space
LIFT = 0.3            # mm above the brain that the middle of a vessel is led
SULCUS = 1.0          # mm: what it costs to run in a closed sulcus rather than over the surface
BURIED = 0.8          # of its radius: a vessel whose middle is this deep in the brain is in it
ROUND, SEEN = 24, 5.0   # directions, and mm, looked in for what closes a vessel in
SHUT, SAME = 0.9, 0.85  # share of them that meet brain, and share of those that meet one gyrus: a channel
FLAT = 0.5            # the narrow way across a vessel over the wide
PINCH = 0.45          # the narrow way across over the vessel's usual radius
RISE = 1.2            # mm: the most a vessel is lifted. The brain gives way for the rest
DEEP = 2.5            # mm from room for it: a stretch deeper than this gets a new course
FAR = 8.0             # mm: a new course that goes further than this from the old is not taken
LEAD = 7              # places (0.7 mm) on either side of a bad stretch that take part in its new course
FOLLOW = 8.0          # mm along a branch over which it goes along with what it comes from
TOUCH = 0.9           # mm between two vessels that hang together
ROOF = 1.6            # mm of brain over a vessel, at most, that is pressed down under it
GIVE = 2.0            # mm: the most the brain gives way
EVEN = (5, 3, 1)      # rounds of giving way, and how many times each is spread over the surface
COVER = 0.8           # mm of cortex over the white matter at least, on the side of the brain,
BESIDE = 45.0         # mm from the midline
LEAST = 0.4           # mm: the brain gives way as for a vessel of this radius at least
LEFT_ALONE = re.compile(r'cerebell|vermis|trunk of (left|right) callosomarginal|collicular', re.I)
flip = np.array([-1.0, 1, 1])


def side_of(p):
    return 1 if re.match('left', p['name'], re.I) else -1 if re.match('right', p['name'], re.I) else 0


def runs(bad, join=2):
    return courses.runs(bad, join)


class Brain:
    """The brain as voxels: which part each is of, how deep, and where a vessel can run."""
    def __init__(self, parts, geo):
        self.parts = [p for p in parts if p['kind'] == 'brain' and p['group'] != 'Spinal cord']
        every = np.concatenate([geo[p['id']][0] for p in self.parts])
        g = self.g = BB.Grid(every.min(0) - 6, every.max(0) + 6, H)
        L = self.L = np.zeros(g.shape, np.int16)
        for n, p in enumerate(self.parts, 1):
            got = BB.solid(*geo[p['id']], g)
            if got:
                lo, m = got
                L[tuple(slice(lo[d], lo[d] + m.shape[d]) for d in range(3))][m] = n
        inner = ('White matter and commissures', 'Basal ganglia')
        self.inner = np.array([False] + [p['group'] in inner and p['name'] != 'Corpus callosum' for p in self.parts])
        full = L > 0
        side = np.array([0] + [side_of(p) for p in self.parts])[L]
        self.half = {s: BL.Field(ndi.gaussian_filter((side == s).astype(np.float32), 1.5 / H), g) for s in (1, -1)}
        # mm outside each hemisphere, whatever of the other one is there
        self.clear = {s: BL.Field(ndi.distance_transform_edt(~((side != -s) & (L > 0))).astype(np.float32) * H, g) for s in (1, -1)}
        self.depth = BL.Field(np.where(full, ndi.distance_transform_edt(full) * H - H / 2, H / 2 - ndi.distance_transform_edt(~full) * H).astype(np.float32), g)

    def space(self, parts, geo):
        """A courses.Space in which the only room is open space over the brain, and closed sulci."""
        g, L = self.g, self.L
        full = L > 0
        off = ndi.distance_transform_edt(~full).astype(np.float32) * H
        lab, _ = ndi.label(off > OPEN)
        free = (ndi.distance_transform_edt(lab != lab[1, 1, 1]) * H <= OPEN) & (off > LIFT)
        sac = geo[BV.SAC]
        inn, _, cg = BU.sides(sac)
        at = np.ix_(*[np.clip(((g.lo[d] + (np.arange(g.shape[d]) + 0.5) * H - cg.lo[d]) / cg.h).astype(int), 0, inn.shape[d] - 1) for d in range(3)])
        dura = BL.filled([geo[p['id']] for p in parts if p['kind'] == 'dura'], g)
        free &= ndi.binary_dilation(inn[at], iterations=2) & ~dura
        # Two gyri side by side, over the gap between them if there is one.
        near = L[tuple(ndi.distance_transform_edt(~full, return_distances=False, return_indices=True))]
        key = np.where(self.inner, 0, np.arange(len(self.inner)))[near]
        fold = np.zeros(L.shape, bool)
        for ax in range(3):
            for s in (1, -1):
                o = np.roll(key, s, ax)
                fold |= (o != key) & (o > 0) & (key > 0)
        fold &= ~dura
        s = courses.Space.__new__(courses.Space)
        s.g = g
        s.deep = np.minimum(ndi.distance_transform_edt(~free), ndi.distance_transform_edt(~fold) + SULCUS / H).astype(np.float32) * H
        s.off = np.minimum(off, 20)
        s.white = self.inner[L]
        s.dura = np.minimum(ndi.distance_transform_edt(~dura) * H, 20).astype(np.float32)
        s.inside = full
        return s

    def shut(self, c):
        """For each place of a line, whether it runs in a channel within one gyrus."""
        g = self.g
        f = courses.frames(courses.tangents(c))
        a, s = np.arange(ROUND) * 2 * np.pi / ROUND, np.arange(0.2, SEEN, 0.2)
        way = np.cos(a)[None, :, None] * f[:, None, 0] + np.sin(a)[None, :, None] * f[:, None, 1]
        i = ((c[:, None, None] + way[:, :, None] * s[None, None, :, None] - g.lo) / g.h).astype(int)
        i = np.clip(i, 0, np.array(g.shape) - 1)
        hit = self.L[i[..., 0], i[..., 1], i[..., 2]]
        met = (hit > 0).any(2)
        first = np.take_along_axis(hit, (hit > 0).argmax(2)[..., None], 2)[..., 0]
        out = np.zeros(len(c), bool)
        for k in np.flatnonzero(met.mean(1) > SHUT):
            x = first[k][met[k]]
            x = x[~self.inner[x]]
            out[k] = len(x) > 0 and np.bincount(x).max() / len(x) > SAME
        return out

    def out(self, c):
        """The way out of the hemisphere each place of a line is in, evened out along it."""
        n = np.zeros_like(c)
        for s, solid in self.half.items():
            m = np.where(c[:, 0] > 0, 1, -1) == s
            if m.any():
                n[m] = -solid.slope(c[m], 1.0)
        return BL.unit(ndi.gaussian_filter1d(n, 2.0, axis=0, mode='nearest'))

    def sky(self, c, way):
        """Whether each place is under the outside of its hemisphere, near enough for the brain to give way."""
        out = np.zeros(len(c), bool)
        for s, clear in self.clear.items():
            m = np.where(c[:, 0] > 0, 1, -1) == s
            for x in np.arange(0.4, ROOF + 0.1, 0.4):
                out[m] |= (clear.at(c[m] + x * way[m]) > 0.3) & (clear.at(c[m] + (x + 1.6) * way[m]) > 1.2)     # not into a narrow sulcus
        return out

    def bad(self, c, r):
        return (self.depth.at(c) > BURIED * r) | self.shut(c)


def apart(a, b):
    """Whether two vessels, by name, are of opposite sides: they may touch at the midline but do not hang together."""
    a, b = (re.search(r'\b(left|right)\b', x, re.I) for x in (a, b))
    return bool(a and b and a[0].lower() != b[0].lower())


def widths(t, ch):
    """The narrow way and the wide way across a vessel, as radii, at each place of a chain."""
    c, f = t.c[ch], courses.frames(courses.tangents(t.c[ch]))
    out = np.full((len(ch), 2), np.nan)
    for i in range(len(ch)):
        x = t.v[np.abs((t.v - c[i]) @ f[i, 2]) < 0.6] - c[i]
        x = x[np.linalg.norm(x, axis=1) < 4 * max(t.r[ch[i]], 0.3)]
        if len(x) > 7:
            q = x @ f[i, :2].T
            q -= q.mean(0)
            out[i] = np.sqrt(2 * np.maximum(np.linalg.eigvalsh(q.T @ q / len(q)), 0))
    return out


def long(p):
    return np.linalg.norm(np.diff(p, axis=0), axis=1).sum()


def flat(w, r):
    out = (w[:, 0] < FLAT * w[:, 1]) | (w[:, 0] < PINCH * np.nanmedian(r))
    out[:2] = out[-2:] = False            # an end is not a fault
    return out


def even(r):
    """A vessel's radius along it without the swelling at its forks, and with no place narrower than both sides of it."""
    n = min(9, len(r) // 2 * 2 - 1)
    if n >= 3:
        r = ndi.median_filter(r, min(n, 5), mode='nearest')
        r = ndi.grey_opening(r, n, mode='nearest')
    r = np.minimum(np.maximum.accumulate(r), np.maximum.accumulate(r[::-1])[::-1])
    return ndi.gaussian_filter1d(r, 2.5, mode='nearest')


def tube(p, r, joined):
    """A round wall about a line of places 0.7 mm apart. An end that joins nothing goes on for half a place."""
    t = courses.tangents(p)
    a, b = (0.01 if j else 0.4 for j in joined)
    p = np.concatenate([[p[0] - a * t[0]], p, [p[-1] + b * t[-1]]])
    return BU.swept(p, np.concatenate([r[:1], r, r[-1:]]))


class Vessel:
    def __init__(self, m, name, v, f, held):
        self.m, self.name, self.v, self.f, self.held = m, name, v, f, held
        self.t = t = courses.Tube(m, name, *BB.weld(v, f))
        self.chains = [ch for ch in t.chains if len(ch) >= 3]
        self.old = [t.c[ch] for ch in self.chains]
        self.new = [c.copy() for c in self.old]
        self.r = [even(t.r[ch]) for ch in self.chains]
        self.flat = [flat(widths(t, ch), t.r[ch]) for ch in self.chains]
        self.size = max((np.percentile(r, 90) for r in self.r), default=0)
        self.remade = any(x.any() for x in self.flat) and not held
        self.sunk = []

    def lead(self, brain, space, placed, walls):
        """New courses for its bad stretches. `placed`: (old line, new line, radius, name) of the vessels that are done,
        `walls`: the points of their walls as they were."""
        def root(p, r):
            best = None
            for a, b, wide in [x[:3] for x in placed if not apart(x[3], self.name)] + [(x, y, z) for x, y, z in zip(self.old[:n], self.new[:n], self.r[:n])]:
                d = np.linalg.norm(a - p, axis=1) - wide
                k = d.argmin()
                if d[k] < r + TOUCH and (best is None or d[k] < best[0]):
                    best = d[k], b[k] - a[k]
            return None if best is None else best[1]
        for n in range(len(self.chains)):
            old, r = self.old[n], self.r[n]
            along = courses.share_of(old) * long(old)
            ends = [root(old[0], r[0]), root(old[-1], r[-1])]
            for k in (0, -1):                # the sinuses are not round: by their walls
                if ends[k] is None and walls.query(old[k])[0] < r[k] + TOUCH:
                    ends[k] = np.zeros(3)
            p = old.copy()
            for u, d in zip(ends, (along, along[-1] - along)):
                if u is not None and np.linalg.norm(u) > 0.02:
                    x = np.clip(1 - d / FOLLOW, 0, 1)
                    p += u * (x * x * (3 - 2 * x))[:, None]
            last = len(p) - 1
            hold = np.ones(len(p))
            for u, d in zip(ends, (along, along[-1] - along)):
                if u is not None:                    # where it joins another vessel it follows that one
                    hold *= np.clip(d / 2.5, 0, 1)
            deep = space.at(space.deep, p)
            for i, j in runs(((deep > DEEP) | (deep > 0.6) & ~brain.sky(p, brain.out(p))) & brain.bad(p, r), LEAD):
                i, j = max(i - 2 * LEAD, 0), min(j + 2 * LEAD, last)
                piece, size = p[i:j + 1], float(np.median(r[i:j + 1]))
                if i == 0 and ends[0] is None:       # a free end may move too
                    q = space.way(piece[::-1], size, piece[-1], None, None, None)[::-1]
                else:
                    q = space.way(piece, size, piece[0], piece[-1] if j < last or ends[1] is not None else None, None, None)
                q = courses.resampled(q, share=courses.share_of(piece))
                if max(cKDTree(piece).query(q)[0].max(), cKDTree(q).query(piece)[0].max()) < FAR and long(q) > 0.8 * long(piece) and brain.bad(q, r[i:j + 1]).sum() < 0.7 * brain.bad(piece, r[i:j + 1]).sum():
                    p[i:j + 1] = q
            start = p.copy()
            bad = brain.bad(p, r)
            if bad.any():
                near = np.clip(1.3 - ndi.distance_transform_edt(~bad) / 5, 0, 1) * hold
                for _ in range(12):
                    need = np.clip(brain.depth.at(p) + 0.15 * r + 0.1, 0, 1) * near
                    way = brain.out(p)
                    room = np.clip((space.at(space.dura, p + 0.4 * way) - r - 0.1) / 0.4, 0, 1)
                    p = p + ndi.gaussian_filter1d(0.4 * way * (need * room)[:, None], 2.0, axis=0, mode='nearest') * hold[:, None]
                    u = p - start
                    p = start + u * np.minimum(1, RISE / np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9))
            far = np.linalg.norm(p - old, axis=1).max()
            if far > 0.05:
                self.remade = True
            self.sunk.append(brain.bad(p, r) | (np.linalg.norm(p - old, axis=1) > 0.2) | self.flat[n])
            self.new[n] = p
        self.far = max((np.linalg.norm(a - b, axis=1).max() for a, b in zip(self.old, self.new)), default=0)

    def wall(self, done):
        """Its new wall. `done`: (line, radius, name, points of its wall) of what it may hang on. Every end that joins
        something ends inside it. A branch shares a point with the tube it comes from, and a vein with the sinus it
        drains into, so that the bipolar (src/vesseltree.js) finds no gap there."""
        v, f, at, mine = [], [], 0, []
        done = [x for x in done if not apart(x[2], self.name)]
        for n, (p, r) in enumerate(zip(self.new, self.r)):
            s = ndi.gaussian_filter1d(p, 1.2, axis=0, mode='nearest')
            s[0], s[-1] = p[0], p[-1]
            along = courses.share_of(s) * long(s)
            joined, own = [False, False], [None, None]
            for k, d in ((0, along), (-1, along[-1] - along)):
                best = None
                for m, (q, wide, *_) in enumerate(mine + done):
                    if m == len(mine) and best is not None and k == 0:      # it begins on its own trunk
                        break
                    x = np.linalg.norm(q - s[k], axis=1)
                    i = x.argmin()
                    gap = x[i] - wide[i]
                    if gap < (2.5 if n and k == 0 else r[k] + TOUCH) and (best is None or gap < best[0]):
                        best = gap, q[i], wide[i], x[i], m
                if best is None:
                    continue
                joined[k] = True
                _, q, wide, x, own[k] = best
                u = (q - s[k]) * (1 - min(1, 0.4 * wide / max(x, 1e-6)))
                w = np.clip(1 - d / max(2.5, 2 * np.linalg.norm(u)), 0, 1)
                s = s + u * (w * w * (3 - 2 * w))[:, None]
                r = np.minimum(r, np.where(d < 1.0, max(wide, 0.6 * r[k]), np.inf))
            mine.append((s, r))
            a, b = tube(s, r, joined)
            for k in (0, -1):                # the point that closes this end
                if own[k] is not None:
                    branch = own[k] < len(v)
                    w = v[own[k]] if branch else done[own[k] - len(v)][3]
                    w = w[np.linalg.norm(w - (a[-2 - k] if branch else p[k]), axis=1).argmin()]
                    if branch or 'sinus' in done[own[k] - len(v)][2].lower() and np.linalg.norm(w - a[-2 - k]) < 4:
                        a[-2 - k] = w
            v.append(a)
            f.append(b + at)
            at += len(a)
        self.lines = mine
        return np.concatenate(v), np.concatenate(f)


def give_way(job):
    """How far each point of one hemisphere gives way under its own vessels, and about those of the other."""
    one, f, *beds = job
    BL.GIVE = GIVE
    e = np.concatenate([f[:, k] for k in ([0, 1], [1, 2], [2, 0])])
    e = np.concatenate([e, e[:, ::-1]])
    many = np.maximum(np.bincount(e[:, 0], minlength=len(one)), 1)[:, None]
    now = one.copy()
    for times in EVEN:
        for bed in beds:
            if len(bed[0]):
                now += BL.press(now, f, *bed)
        give = now - one
        # What gives way takes what is beside it along, so that no point is pulled out from among its neighbours.
        for _ in range(times):
            mean = BL.add(e[:, 0], give[e[:, 1]], len(one)) / many
            less = np.linalg.norm(mean, axis=1) < np.linalg.norm(give, axis=1)
            give = np.where(less[:, None], 0.8 * give + 0.2 * mean, mean)
        far = np.linalg.norm(give, axis=1, keepdims=True)
        now = one + give * np.minimum(1, GIVE / np.maximum(far, 1e-9))
    return now - one


def within(v, f, g):
    """The voxels of a grid that lie in a closed surface, which may reach out of the grid."""
    k = BB.Grid(np.minimum(v.min(0) - 2, g.lo), np.maximum(v.max(0) + 2, g.lo + np.array(g.shape) * H), H)
    off = np.round((g.lo - k.lo) / H).astype(int)
    lo, m = BB.solid(v, f, k)
    a = np.zeros(k.shape, bool)
    a[tuple(slice(lo[d], lo[d] + m.shape[d]) for d in range(3))] = m
    return a[tuple(slice(off[d], off[d] + g.shape[d]) for d in range(3))]


def press(geo, parts, vessels, brain):
    """The brain pressed under the vessels. Changes the points of its parts and of the pia."""
    hemi = [p for p in brain.parts if p['group'] in BL.HEMISPHERE]
    C, R, way = [], [], []
    for x in vessels:
        for c, r, sunk in zip(x.new, x.r, x.sunk):
            at = ndi.binary_dilation(sunk, iterations=3)       # elsewhere it lies on the brain as it is
            C.append(c[at]), R.append(r[at]), way.append(brain.out(c)[at])
    C, R, way = np.concatenate(C), np.concatenate(R), np.concatenate(way)
    own = np.where(C[:, 0] > 0, 1, -1)
    R = np.maximum(R, LEAST)           # finer than the triangles of the brain's surface, it would slip between them
    # Only a thin roof is pressed down. A vessel with more brain above it lies in a sulcus the model has closed.
    sky = brain.sky(C, way)
    print('  %d places of vessels, %d of them with open space above' % (len(C), sky.sum()))
    allv = np.concatenate([geo[p['id']][0] for p in hemi])
    one, inv = np.unique(np.round(allv, 3), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    jobs, at, faces = [], 0, {1: [], -1: [], 0: []}
    for p in hemi:
        v, f = geo[p['id']]
        faces[side_of(p)].append(inv[f + at])
        at += len(v)
    for s in (1, -1):
        mine, other = (own == s) & sky, (own != s) & sky & (np.abs(C[:, 0]) < 6)
        jobs.append((one, np.concatenate(faces[s]), (C[mine], R[mine], way[mine], sky[mine]), (C[other], R[other], way[other], np.zeros(other.sum(), bool))))
    with multiprocessing.Pool(2) as pool:
        give = sum(pool.map(give_way, jobs))
    # White matter that comes through its cortex is drawn back under it.
    white = np.zeros(len(one), bool)
    at = 0
    for p in hemi:
        n = len(geo[p['id']][0])
        if 'cerebral white matter' in p['name']:
            white[inv[at:at + n]] = True
        at += n
    for s in (1, -1):
        now = one + give
        w = np.flatnonzero(white & (s * now[:, 0] > BESIDE))
        g = BB.Grid(now[w].min(0) - 4, now[w].max(0) + 4, H)
        about, at = [], 0
        for p in hemi:
            v, f = geo[p['id']]
            k = inv[at:at + len(v)]
            at += len(v)
            if side_of(p) == s and (s * now[k][:, 0]).max() > BESIDE - 6:
                about.append((k, f, white[k].all()))
        cortex = np.zeros(g.shape, bool)
        for k, f, w0 in about:
            if not w0:
                cortex |= within(now[k], f, g)
        for _ in range(2):
            tree = cortex.copy()
            for k, f, w0 in about:
                if w0:
                    tree |= within(one[k] + give[k], f, g)
            deep = BL.Field(np.where(tree, ndi.distance_transform_edt(tree) * H - H / 2, 0).astype(np.float32), g)
            for _ in range(4):
                p = one[w] + give[w]
                less = np.clip(COVER - deep.at(p), 0, None)
                give[w] += less[:, None] * brain.half[s].slope(p, 1.0)
        print('  white matter drawn back at %d points' % (np.linalg.norm(one[w] + give[w] - now[w], axis=1) > 0.05).sum())
    size = np.linalg.norm(give, axis=1)
    print('  brain: %d of %d points give way, by up to %.1f mm' % ((size > 0.05).sum(), len(one), size.max()))
    at = 0
    for p in hemi:
        v, f = geo[p['id']]
        u = give[inv[at:at + len(v)]]
        at += len(v)
        if np.abs(u).max() > 0.02:
            geo[p['id']] = v + u, f
    tree = cKDTree(one)
    for p in parts:
        if p['kind'] == 'pia':
            v, f = geo[p['id']]
            d, k = tree.query(v, 6, distance_upper_bound=4.0)
            ok = np.isfinite(d)
            w = np.where(ok, 1 / np.maximum(d, 0.05) ** 2, 0)
            u = (w[..., None] * give[np.where(ok, k, 0)]).sum(1) / np.maximum(w.sum(1), 1e-9)[:, None]
            if np.abs(u).max() > 0.02:
                geo[p['id']] = v + u, f


def main(data, show=False):
    np.seterr(all='ignore')
    t0 = time.time()
    meta, buf = BB.read_atlas(data)
    parts = meta['parts']
    if meta.get('surface'):
        sys.exit('This atlas has been through build_surface.py already.')
    geo = {p['id']: BB.atlas_mesh(p, buf) for p in parts}
    first = dict(geo)
    tints = {p['id']: buf[p['tint']:p['tint'] + p['vCount']] for p in parts if 'tint' in p}
    brain = Brain(parts, geo)
    space = brain.space(parts, geo)
    print('volumes (%.0fs)' % (time.time() - t0), flush=True)

    vessels, still = [], []
    for p in parts:
        if p['kind'] not in ('artery', 'vein') or p['group'] not in BL.SURFACE | {'Dural venous sinuses'}:
            continue
        inside = BL.INSIDE.search(p['name']) and not BL.CORTICAL.search(p['name']) and not re.search('deep middle cerebral', p['name'], re.I)
        held = bool(inside or BL.STEM.search(p['name']) or LEFT_ALONE.search(p['name']) or BV.HELD.search(p['name']) or p['group'] == 'Dural venous sinuses')
        for left in (False, True) if p.get('mirrorName') else (False,):
            v, f = geo[p['id']]
            x = Vessel(p, p['mirrorName'] if left else p['name'], v * flip if left else v, f[:, [0, 2, 1]] if left else f, held)
            x.left = left
            (still if held else vessels).append(x)
    print('%d vessels, %d more that stay (%.0fs)' % (len(vessels), len(still), time.time() - t0), flush=True)
    vessels.sort(key=lambda x: -x.size)
    placed = [(a, b, r, x.name) for x in still for a, b, r in zip(x.old, x.new, x.r)]
    before = after = 0
    walls, tree = [x.v for x in still], None
    for x in vessels:
        n = [len(w) for w in walls]
        if tree is None or sum(n) > 1.1 * tree.n:
            tree = cKDTree(np.concatenate(walls))
        x.lead(brain, space, placed, tree)
        walls.append(x.v)
        placed += [(a, b, r, x.name) for a, b, r in zip(x.old, x.new, x.r)]
        a = sum(brain.bad(c, r).sum() for c, r in zip(x.old, x.r))
        b = sum(brain.bad(c, r).sum() for c, r in zip(x.new, x.r))
        before, after = before + a, after + b
        if show and x.remade:
            print('    %-66s in the brain %3d -> %3d, flat %3d, moved %.1f mm' % (x.name, a, b, sum(q.sum() for q in x.flat), x.far))
    print('%d of %d vessels made anew; places in the brain %d -> %d, before it gives way (%.0fs)' % (sum(x.remade for x in vessels), len(vessels), before, after, time.time() - t0), flush=True)

    # A vessel that is no longer the mirror image of its fellow becomes two parts.
    extra, done = {}, [(b, r, x.name, x.v) for x in still for b, r in zip(x.new, x.r)]
    for x in vessels:
        if not x.remade:
            done += [(b, r, x.name, x.v) for b, r in zip(x.new, x.r)]
            continue
        m = x.m
        if m.get('mirrorName'):
            other = {k: y for k, y in m.items() if k != 'mirrorName'}
            other['id'], other['name'] = m['id'] + '-L', m.pop('mirrorName')
            extra[m['id']] = other
            v, f = geo[m['id']]
            geo[other['id']] = v * flip, f[:, [0, 2, 1]]
        geo[m['id'] + '-L' if x.left else m['id']] = made = x.wall(done)
        done += [(b, r, x.name, made[0]) for b, r in x.lines]
    parts = [y for p in parts for y in ([p, extra[p['id']]] if p['id'] in extra else [p])]
    meta['parts'] = parts
    # The brain gives way under the trunks in the fissures too, but they stay where they are.
    trunks = [x for x in still if re.search(r'\((M1|A1)\)', x.name)]
    for x in trunks:
        x.sunk = [brain.bad(c, r) for c, r in zip(x.new, x.r)]
    press(geo, parts, [x for x in vessels + trunks if x.chains], brain)
    replace = {i: m for i, m in geo.items() if m is not first.get(i)}
    assert all(len(geo[i][0]) == len(t) for i, t in tints.items())
    assert max(len(v) for v, _ in replace.values()) < 65536
    meta['surface'] = 1
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for p in parts:
            if p['id'] in tints:
                p['tint'] = at
                at += h.write(tints[p['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('%d parts changed (%.0fs)' % (len(replace), time.time() - t0))


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    main(args[0] if args else 'data', '--list' in sys.argv)
