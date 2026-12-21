#!/usr/bin/env python3
"""Put the vessels of the brain's surface on it, and the venous sinuses in the dura.

Usage:  python3 tools/build_layers.py data      (after tools/build_vessels.py and tools/build_compete.py)

Needs numpy. Rewrites data/atlas.bin and data/atlas.json in place. It is for once only: run again,
it says so and stops, and to do it over the atlas is built from the start.

1.  Vessels. The vessels come from another model than the brain, and run through its tissue in many places:
    more than half of each vein of Trolard lay inside a gyrus. What goes into the brain and comes out again is
    lifted until the middle of the tube is outside: towards the dura on the convexity, and by the shortest way
    out elsewhere. It does not go through dura. A tube moves as a whole at each place and the move fades out
    along it, so that it keeps its shape and its joins. Left alone are the perforating arteries, the vessels of
    the brainstem, arteries that go into the brain and end there, and stretches more than SUNK mm deep, which
    run down a sulcus that the model of the brain has closed.
2.  Grooves. Between brain and dura there is often less room than a vein is wide, and at its two ends a vessel is
    held. There the brain gives way instead: whatever of it lies over the lower part of a tube is pressed
    in, with sloping sides. Neighbouring parts of the brain share their points, and move alike.
3.  Sinuses. The great sinuses came through the outside of the dura here and there. The dura is raised over them,
    so that it covers them, and its points carry how far each lies over a sinus (`tint`, a byte a point), which
    the viewer shows as a band. The sinuses themselves stay as they are.
4.  Nerves. Those of the eye muscles are led through the superior orbital fissure (tools/orbital_nerves.py).
5.  The cavernous sinuses. The dura of the data runs on the inner side of them only, and nearly half of their wall
    lay in the temporal lobe. Each gets a leaf of dura of its own, let into the vault's, with `tint` as above. It
    covers the nerves in the wall of the sinus too, as far as the superior orbital fissure in front, and goes on
    behind over the trigeminal root and its three divisions as Meckel's cave, open to the back. The brain is pressed
    back until it lies outside that leaf.

Run tools/build_compete.py before it: the zone of the sphenoid ridge is measured to the brain's surface, and
the grooves would move it.

Viewer space: X = patient left, Y = superior, Z = anterior, mm.
"""
import json
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_vessels as BV  # noqa: E402
import orbital_nerves  # noqa: E402

H = 0.5               # mm: voxels
FAR = 12.0            # mm: how far distances are worked out
GAP = 0.2             # mm between a vessel's wall and the dura
CONVEX = 16.0         # mm: a vessel this near the vault's dura is lifted towards it
OUT = 0.15            # the middle of a tube comes to lie this share of its radius outside the brain
SPREAD = 2.0          # mm over which a move is evened out along a vessel
ANCHOR = 4.0          # mm from what a vessel is fixed to, over which it is let go
SUNK = 4.0            # mm: a stretch that goes deeper than this runs in a sulcus the brain model has closed, and stays
WAY_DOWN = 6          # beads of it (some 0.8 mm each, and a little more) on either side, on the way down
MOST = 6.0            # mm: the furthest a vessel is moved
GIVE = 3.0            # mm: the most the brain gives way
LID = 7.0             # mm under the dura: a vessel deeper than this lies in a fissure, not on the outside of the brain
SKIM = 1.5            # mm: an artery that ends in the cortex no deeper than this is not diving into it
BED = 0.35            # brain is kept this share of the radius below the middle of a tube
SLOPE = 0.7           # and rises again this steeply beside it

INSIDE = re.compile(r'central branch|striate|thalamoperforat|thalamogeniculate|thalamotuberal|hypothalamic branch|'
                    r'mammillary artery|perforat|choroid|septum pellucidum|vein of .*caudate|internal cerebral vein|'
                    r'great cerebral vein|basal vein|cavernous|petrous|tentorial|clivus|mening|tympanic|sinus|ophthalmic|extracranial|'
                    r'neck part|cervical|plexus|hypophys', re.I)
TALL = 5.0            # mm: the most the dura is raised over a sinus
SETTLED = re.compile(r'insular part|sphenoid part|trunk of superior terminal', re.I)    # in the fissure already
# The arteries and veins of the brainstem go into it, in places by a pit made for them: left alone.
STEM = re.compile(r'pontine|medullary|mesencephalic|spinal|labyrinthine|interpeduncular|inferior vein of vermis', re.I)
CORTICAL = re.compile(r'paracentral', re.I)            # not a perforator for all its name
SURFACE = {'Circle of Willis', 'Internal carotid artery', 'Anterior cerebral artery', 'Middle cerebral artery', 'Posterior cerebral artery',
           'Vertebrobasilar system', 'Cortical veins', 'Deep cerebral veins'}
COVERED = re.compile(r'superior sagittal sinus|sinus confluence|transverse sinus|sigmoid sinus|occipital sinus|marginal sinus', re.I)
CAVERNOUS = re.compile(r'^right cavernous sinus$', re.I)    # the left is its mirror image
LEAF = 0.9            # mm: how thick the dura over the cavernous sinus is
OFF = 0.2             # mm between it and the sinus
SINKS = 0.6           # mm under the face of the vault's dura that it runs out
# The nerves in its wall, each from the place (z, mm) where it goes into the dura. In front they go as far as the
# vault's dura: the superior orbital fissure, and the foramina rotundum and ovale.
HELD = [(r'^%s oculomotor nerve$', 23.5), (r'^%s trochlear nerve$', 19.0), (r'^%s abducens nerve$', 11.0),
        (r'^%s (ophthalmic|maxillary|mandibular|nasociliary|frontal|lacrimal) nerve$', -9.0), (r'^%s trigeminal nerve$', -9.0)]
TWIG = r'^%s middle meningeal nerve$'       # a branch of V2: only skimmed over, next to the others
MOUTH = -4.0          # z, mm: Meckel's cave opens here, on the ridge of the petrous bone, for the trigeminal root
ROOM = 0.7            # mm about the nerves
SPAN = 4.0            # mm: the leaf bridges hollows between them narrower than a ball of this radius
CLEAR = 0.25          # mm between it and the brain
HEMISPHERE = {'Frontal lobe', 'Parietal lobe', 'Temporal lobe', 'Occipital lobe', 'Limbic lobe and insula', 'White matter and commissures', 'Basal ganglia'}
BACK = 14.0           # mm behind a place where the brain is pressed in, over which the press fades out
flip = np.array([-1.0, 1, 1])


# ---------------------------------------------------------------- volumes

def distance(mask, reach, h=H):
    """mm from each voxel to the nearest one of the mask, up to `reach`."""
    d = np.where(mask, 0, 1e6).astype(np.float32)
    for ax in range(3):
        o = d.copy()
        for k in range(1, int(reach / h) + 1):
            a, b = [slice(None)] * 3, [slice(None)] * 3
            a[ax], b[ax] = slice(k, None), slice(None, -k)
            a, b = tuple(a), tuple(b)
            np.minimum(o[a], d[b] + k * k, out=o[a])
            np.minimum(o[b], d[a] + k * k, out=o[b])
        d = o
    return np.minimum(np.sqrt(d) * h, reach)


def filled(meshes, g):
    out = np.zeros(g.shape, bool)
    for v, f in meshes:
        inside = np.all((v.max(0) > g.lo) & (v.min(0) < g.lo + np.array(g.shape) * g.h))
        r = BB.solid(v, f, g) if inside else None
        if r:
            lo, m = r
            out[tuple(slice(lo[d], lo[d] + m.shape[d]) for d in range(3))] |= m
    return out


class Field:
    """A volume that can be asked for its value, and its slope, at any point."""
    def __init__(self, a, g):
        self.a, self.lo, self.h = a, g.lo, g.h

    def at(self, p):
        q = np.clip((p - self.lo) / self.h - 0.5, 0, np.array(self.a.shape) - 1.001)
        i = q.astype(int)
        w = q - i
        out = np.zeros(len(p))
        for c in np.ndindex(2, 2, 2):
            k = np.prod([w[:, d] if c[d] else 1 - w[:, d] for d in range(3)], 0)
            out += k * self.a[i[:, 0] + c[0], i[:, 1] + c[1], i[:, 2] + c[2]]
        return out

    def slope(self, p, e=0.75):
        n = np.stack([self.at(p + e * u) - self.at(p - e * u) for u in np.eye(3)], 1)
        return unit(n)


def unit(n):
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


class Near:
    """Points in cells of `r` mm; pairs(q) gives every (i, j, distance) with q[i] within r of point j."""
    def __init__(self, p, r):
        self.p, self.r = p, r
        self.lo = p.min(0) - 2 * r
        self.dim = ((p.max(0) - self.lo) / r).astype(int) + 3
        key = self.key(((p - self.lo) / r).astype(int))
        self.order = np.argsort(key, kind='stable')
        self.keys = key[self.order]

    def key(self, c):
        return (c[:, 0] * self.dim[1] + c[:, 1]) * self.dim[2] + c[:, 2]

    def pairs(self, q):
        c = ((q - self.lo) / self.r).astype(int)
        ok = np.all((q > self.lo + self.r) & (c < self.dim - 1), 1)
        rows = np.nonzero(ok)[0]
        I, J, D = [], [], []
        for d in np.ndindex(3, 3, 3):
            k = self.key(c[rows] + np.array(d) - 1)
            a, b = np.searchsorted(self.keys, k), np.searchsorted(self.keys, k, 'right')
            n = b - a
            i = np.repeat(rows, n)
            j = self.order[np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + np.repeat(a, n)]
            dist = np.linalg.norm(q[i] - self.p[j], axis=1)
            m = dist < self.r
            I.append(i[m]); J.append(j[m]); D.append(dist[m])
        return np.concatenate(I), np.concatenate(J), np.concatenate(D)


def add(i, x, n):
    if x.ndim == 1:
        return np.bincount(i, x, n)
    return np.stack([np.bincount(i, x[:, k], n) for k in range(x.shape[1])], 1)


# ---------------------------------------------------------------- 1. vessels

def axis_of(v):
    """For each point of a tube's wall: the middle of the tube there, its direction, and its radius."""
    v = np.asarray(v, float)
    rad = np.full(len(v), 1.0)
    few = np.unique(np.floor(v / 0.4).astype(np.int64) @ np.array([1, 4096, 4096 ** 2]), return_index=True)[1]
    for _ in range(3):
        R = np.clip(2.4 * rad, 1.4, 6)
        i, j, d = Near(v[few], float(np.percentile(R, 98))).pairs(v)
        j = few[j]
        w = np.clip(1 - (d / R[i]) ** 2, 0, 1)
        m = d < R[i]
        i, j, w = i[m], j[m], w[m]
        s = add(i, w, len(v))
        mean = add(i, w[:, None] * v[j], len(v)) / s[:, None]
        x = v[j] - mean[i]
        cov = np.stack([np.bincount(i, w * x[:, a] * x[:, b], len(v)) for a in range(3) for b in range(3)], 1).reshape(-1, 3, 3)
        t = np.linalg.eigh(cov)[1][:, :, 2]
        c = mean + t * ((v - mean) * t).sum(1, keepdims=True)
        r = np.linalg.norm(v - c, axis=1)
        rad = np.clip(add(i, w * r[j], len(v)) / s, 0.15, 5)
    return c, t, rad


def beads(tubes):
    """The vessels of one side as beads some 0.8 mm apart along them, and for each point of a wall those it goes with."""
    C, R, own, at = [], [], [], 0
    for v in tubes:
        c, t, r = axis_of(v)
        _, k = np.unique(np.floor(c / 0.8).astype(int) @ np.array([1, 4096, 4096 ** 2]), return_inverse=True)
        k = k.reshape(-1)
        n = np.bincount(k)
        C.append(add(k, c, len(n)) / n[:, None])
        R.append(add(k, r, len(n)) / n)
        own.append((c, at, len(n)))
        at += len(n)
    return np.concatenate(C), np.concatenate(R), own


def carried(v, own, beads_c, move):
    """The points of one tube after its beads have moved."""
    c, at, n = own
    i, j, d = Near(beads_c[at:at + n], 4.0).pairs(c)
    w = np.exp(-(d / 0.9) ** 2 / 2) + 1e-9
    return v + add(i, w[:, None] * move[at + j], len(v)) / add(i, w, len(v))[:, None]


def dives(C, R, kind, tube, tissue, others):
    """Which beads are on a stretch that goes into the brain and ends there: it is meant to, and stays.
    One that goes in and comes out again is not. `tube`: which vessel each bead is of; `others`: points of
    the trunks and sinuses, where a vessel does not end but joins."""
    depth = tissue.at(C)
    i, j, d = Near(C, 2.6).pairs(C)
    # The free ends of vessels: a bead with neighbours to one side only and no other vessel at hand.
    m = (tube[i] == tube[j]) & (i != j)
    lean = np.linalg.norm(add(i[m], (C[j[m]] - C[i[m]]) / d[m][:, None], len(C)), axis=1) / np.maximum(np.bincount(i[m], minlength=len(C)), 1)
    joined = np.zeros(len(C), bool)
    joined[i[(tube[i] != tube[j]) & (d < 1.0 + R[i] + R[j])]] = True
    k, _, _ = Near(others, 3.0).pairs(C)
    joined[k] = True
    end = (lean > 0.8) & ~joined & (depth > SKIM) & (kind == 0)       # arteries only: no vein ends in the cortex here

    def along(on, start, reach):
        """The beads of `on` that can be come to from `start` along their vessel, within `reach` steps."""
        m = (tube[i] == tube[j]) & (d < 1.7) & on[i] & on[j]
        a, b = i[m], j[m]
        got = start & on
        for _ in range(reach):
            new = got.copy()
            new[a[got[b]]] = True
            if (new == got).all():
                break
            got = new
        return got
    down = along(depth > SKIM, end, 10 ** 6)            # from the end back to where it comes near the surface
    return along(depth > 0.1, down | (depth > SUNK), WAY_DOWN)


def lift(C, R, tube, held, tissue, dura, vault, leave):
    """How far each bead moves. Those in `leave` do not, and what is beside them less."""
    i, j, d = Near(C, 3 * SPREAD).pairs(C)
    m = (tube[i] == tube[j]) | (d < 1.2)          # along each vessel, and across where two meet
    i, j, d = i[m], j[m], d[m]
    w = np.exp(-(d / SPREAD) ** 2 / 2)
    total = add(i, w, len(C))
    even = lambda x: add(i, w[:, None] * x[j], len(C)) / total[:, None]
    let = np.clip((held - 0.5) / ANCHOR, 0, 1) * ~leave
    U = np.zeros_like(C)
    up = vault.at(C)
    need = (tissue.at(C) > -0.3) | (up < LID)     # the rest was well placed to begin with, and only follows its neighbours
    near = np.clip((CONVEX - up) / 4, 0, 1)[:, None]
    for n in range(60):
        P = C + U
        deep = tissue.at(P) + OUT * R                 # > 0: this far to go
        way = unit(near * -vault.slope(P, 2.0) + (1 - near) * -tissue.slope(P, 1.0))
        way = unit(even(way))
        room = dura.at(P) - R - GAP                   # < 0: in the dura, or against it
        step = np.where((deep > 0) & need, np.minimum(deep, 1.0), 0)
        # Against the dura there is no way on: it slides along it at most, and is pressed off it.
        off = dura.slope(P)
        move = way * (step * np.clip(room / 0.5 + 0.5, 0, 1))[:, None] + off * np.clip(-room, 0, 0.6)[:, None]
        V = U * np.where((deep < -0.4) | ~need, 0.92, 1)[:, None] + move * let[:, None]     # no further out than it has to be
        # Evened out for most of the way; at the end each finds its own place, within what its neighbours allow.
        k = 0.6 if n < 45 else 0.25
        U = (1 - k) * V + k * even(V) * np.minimum(let * 4, 1)[:, None]
        far = np.linalg.norm(U, axis=1)
        U *= np.minimum(1, MOST / np.maximum(far, 1e-9))[:, None]
        if n % 20 == 19:
            print('    %d: %d places still in' % (n + 1, ((tissue.at(C + U) > 0.1) & ~leave).sum()), flush=True)
    return U


# ---------------------------------------------------------------- 2. grooves

def press(verts, tris, C, R, way, open_):
    """How far each point of the brain has to give. verts: every point once; tris: every face of every part.
    A tube wants the brain below its middle, by BED of its radius, for its own width, and rising from there."""
    P = verts.copy()
    bary = np.array([(a, b, 4 - a - b) for a in range(5) for b in range(5 - a)]) / 4
    reach = float(R.max()) + 2.5
    order = Near(C, reach)
    i, j, d = order.pairs(P)
    i = i[d < R[j] + 2.5]
    close = np.zeros(len(P), bool)
    close[i] = True
    T = tris[close[tris].any(1)]
    # The same face belongs to the parts on both sides of it.
    T = T[np.unique(np.sort(T, 1) @ np.array([1, len(P), len(P) ** 2], dtype=np.int64), return_index=True)[1]]
    for _ in range(8):
        S = np.einsum('kb,tbd->tkd', bary, P[T]).reshape(-1, 3)
        I, J, O, W = [], [], [], []
        for s in range(0, len(S), 150000):
            i, j, d = order.pairs(S[s:s + 150000])
            m = d < R[j] + 3
            i, j = i[m] + s, j[m]
            x = S[i] - C[j]
            up = (x * way[j]).sum(1)
            side = np.linalg.norm(x - up[:, None] * way[j], axis=1)
            over = up + BED * R[j] - SLOPE * np.maximum(0, side - R[j] - 0.25)
            # In a fissure only what is in the tube itself has to go, and straight away from its middle.
            out = np.linalg.norm(x, axis=1)
            over = np.where(open_[j], over, R[j] + 0.1 - out)
            m = (over > 0.03) & (up < 3.0 + R[j]) & (up > -2 * R[j] - 1)
            I.append(i[m]); J.append(j[m]); O.append(over[m])
            W.append(np.where(open_[j[m]][:, None], way[j[m]], -x[m] / np.maximum(out[m], 0.05)[:, None]))
        i, j, over = np.concatenate(I), np.concatenate(J), np.concatenate(O)
        if not len(i):
            break
        # Each place gives as far as it must; the corners of its face go with it.
        best = np.zeros(len(S))
        np.maximum.at(best, i, over)
        first = over >= best[i] - 1e-9
        dirs = np.zeros_like(S)
        dirs[i[first]] = np.concatenate(W)[first]
        t, k = np.divmod(np.arange(len(S)), len(bary))
        push = np.zeros(len(P))
        go = np.zeros_like(P)
        for c in range(3):
            w = np.where(bary[k, c] > 0.2, 1.0, 0.0) * best
            np.maximum.at(push, T[t, c], w)
            go += add(T[t, c], dirs * w[:, None], len(P))
        P -= unit(go) * np.minimum(push, 1.0)[:, None]
        far = np.linalg.norm(P - verts, axis=1)
        P = verts + (P - verts) * np.minimum(1, GIVE / np.maximum(far, 1e-9))[:, None]
    return P - verts


# ---------------------------------------------------------------- 3. sinuses

def finer(v, f, pick, longest):
    """Split every edge longer than `longest` of the triangles pick(v, f) chooses, and whatever shares it."""
    for _ in range(5):
        e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
        key, inv = np.unique(e[:, 0] * len(v) + e[:, 1], return_inverse=True)
        inv = inv.reshape(3, -1).T                       # the three edges of each triangle
        a, b = key // len(v), key % len(v)
        cut = np.zeros(len(key), bool)
        cut[inv[pick(v, f)].ravel()] = True
        cut &= np.linalg.norm(v[a] - v[b], axis=1) > longest
        if not cut.any():
            break
        new = np.full(len(key), -1)
        new[cut] = len(v) + np.arange(cut.sum())
        v = np.concatenate([v, (v[a[cut]] + v[b[cut]]) / 2])
        m = new[inv]
        have = m >= 0
        n = have.sum(1)
        done = [f[n == 0]]
        for k in range(3):                               # one edge cut
            t = (n == 1) & have[:, k]
            p, q, r_, x = f[t, k], f[t, (k + 1) % 3], f[t, (k + 2) % 3], m[t, k]
            done += [np.stack([p, x, r_], 1), np.stack([x, q, r_], 1)]
        for k in range(3):                               # all but one
            t = (n == 2) & ~have[:, k]
            p, q, r_, x, y = f[t, k], f[t, (k + 1) % 3], f[t, (k + 2) % 3], m[t, (k + 1) % 3], m[t, (k + 2) % 3]
            done += [np.stack([p, q, x], 1), np.stack([p, x, y], 1), np.stack([x, r_, y], 1)]
        t = n == 3
        (p, q, r_), (x, y, z) = f[t].T, m[t].T
        done += [np.stack(c, 1) for c in ((p, x, z), (x, q, y), (z, y, r_), (x, y, z))]
        f = np.concatenate(done)
    return v, f


def samples(v, f, step=0.45):
    """Points all over a mesh, about `step` apart."""
    n = int(np.ceil(np.percentile(np.linalg.norm(v[f] - v[np.roll(f, 1, 1)], axis=2), 98) / step))
    w = np.array([(a, b, n - a - b) for a in range(n + 1) for b in range(n + 1 - a)]) / n
    p = np.einsum('kb,tbd->tkd', w, v[f]).reshape(-1, 3)
    return p[np.unique(np.floor(p / (0.8 * step)).astype(np.int64) @ np.array([1, 4096, 4096 ** 2]), return_index=True)[1]]


def cover(v, f, sinuses, brain):
    """The dura with its outer face raised over the sinuses, and how far each of its points lies over one, 0 to 255."""
    v, f = BB.weld(v, f)
    S = np.concatenate([samples(a, b) for a, b in sinuses])

    def outside(v, f):
        pts, _ = BV.inner_face(v.astype(np.float32), f[:, [0, 2, 1]], brain.astype(np.float32))
        among = {tuple(p) for p in np.round(pts, 3)}
        return np.array([tuple(p) in among for p in np.round(v.astype(np.float32), 3)])
    first = outside(v, f)
    k, _, _ = Near(S, 9.0).pairs(v)
    by = np.zeros(len(v), bool)
    by[k] = True
    seed = f[(first[f].sum(1) >= 2) & by[f].any(1)]
    # Which face a point is on is told by the triangles it came from.
    tag = np.zeros(len(f), bool)
    tag[(first[f].sum(1) >= 2) & by[f].any(1)] = True
    centre = v[seed].mean(1)
    normal = unit(np.cross(v[seed][:, 1] - v[seed][:, 0], v[seed][:, 2] - v[seed][:, 0]))
    near_seed = Near(centre, 5.0)

    def pick(v, f):
        c = v[f].mean(1)
        n = unit(np.cross(v[f][:, 1] - v[f][:, 0], v[f][:, 2] - v[f][:, 0]))
        i, j, d = near_seed.pairs(c)
        o = np.abs(((c[i] - centre[j]) * normal[j]).sum(1))
        ok = np.zeros(len(f), bool)
        ok[i[(o < 0.15) & ((n[i] * normal[j]).sum(1) > 0.95) & (d < 3)]] = True
        i, _, d = Near(S, 3.5).pairs(c)
        close = np.zeros(len(f), bool)
        close[i] = True
        return ok & close
    v, f = finer(v, f, pick, 1.35)
    print('  dura made finer: %d points' % len(v))
    chosen = pick(v, f)
    on = np.zeros(len(v), bool)
    on[f[chosen].ravel()] = True
    n = np.zeros_like(v)
    t = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for c in range(3):
        n += add(f[:, c], t, len(v))
    n = unit(n)
    i, j, d = Near(v, 4.0).pairs(v)
    m = on[i] & on[j]
    i, j, d = i[m], j[m], d[m]
    n[on] = unit(add(i, np.exp(-(d / 2) ** 2 / 2)[:, None] * n[j], len(v)))[on]
    w = np.nonzero(on)[0]
    side, high = np.full(len(v), 99.0), np.full(len(v), -99.0)
    for s in range(0, len(w), 4000):
        q = w[s:s + 4000]
        a, b, _ = Near(S, 11.0).pairs(v[q])
        x = S[b] - v[q[a]]
        up = (x * n[q[a]]).sum(1)
        off = np.linalg.norm(x - up[:, None] * n[q[a]], axis=1)
        ok = (up > -9) & (up < 8)
        np.minimum.at(side, q[a[ok]], off[ok])
        ok &= off < 0.9
        np.maximum.at(high, q[a[ok]], up[ok])
    rise = np.clip(high + 0.35, 0, TALL)
    near = d < 4
    i, j, d = i[near], j[near], d[near]
    flank = np.zeros(len(v))
    np.maximum.at(flank, i, rise[j] - 0.9 * np.maximum(0, d - 0.6))
    k = np.exp(-(d / 0.8) ** 2 / 2)
    soft = add(i, k * flank[j], len(v)) / np.maximum(add(i, k, len(v)), 1e-9)
    rise = np.maximum(soft, rise) * on
    # Where the dura folds, at the edge of the petrous bone, no spikes: no steeper than its surroundings allow,
    # and little where the face turns away from the way it is raised.
    raw = np.zeros_like(v)
    for c in range(3):
        raw += add(f[:, c], t, len(v))
    rise *= np.clip(((unit(raw) * n).sum(1) - 0.3) / 0.4, 0, 1)
    close = (d < 2.5) & (i != j)
    for _ in range(6):
        low = np.full(len(v), 99.0)
        np.minimum.at(low, i[close], (rise[j] + 1.3 * d)[close])
        rise = np.minimum(rise, low)
    tone = np.clip(1.25 - side / 1.6, 0, 1) * on
    tone = add(i, k * tone[j], len(v)) / np.maximum(add(i, k, len(v)), 1e-9) * on
    print('  raised over the sinuses at %d points, by up to %.1f mm' % ((rise > 0.05).sum(), rise.max()))
    assert len(v) < 65536, '%d points' % len(v)
    big = rise > 4
    if big.any():
        print('  raised over 4 mm at %d points, such as' % big.sum(), v[np.nonzero(big)[0][::max(1, big.sum() // 6)]].round(0).tolist())
    return v + n * rise[:, None], f, np.round(255 * np.clip(tone, 0, 1)).astype(np.uint8), (v[on], (n * rise[:, None])[on], n[on])


def kept_in(q, face, n):
    """What ends in a sinus and comes out through the dura's outer face there, put back under it."""
    near = Near(face, 3.0)
    i, j, d = near.pairs(q)
    if not len(i):
        return q
    w = np.exp(-(d / 0.8) ** 2 / 2)
    all_ = add(i, w, len(q))
    has = all_ > 1e-6
    way = unit(add(i, w[:, None] * n[j], len(q)))
    h = np.where(has, add(i, w * ((q[i] - face[j]) * n[j]).sum(1), len(q)) / np.maximum(all_, 1e-12), -99)
    push = np.where(h > -0.5, np.minimum(h + 0.5, 4.0), 0)
    if push.max() < 0.55:                      # only what does come out
        return q
    i, j, d = Near(q, 2.0).pairs(q)            # and what is beside it as far, fading
    most = np.zeros(len(q))
    np.maximum.at(most, i, push[j] * np.clip(1.6 - d / 1.25, 0, 1))
    return q - way * most[:, None]


def seated(q, tri, way):
    """A vessel on the dura, brought up wherever it has sunk into it. `tri`: its outer face, wound to face the
    brain; `way`: outward at each."""
    C, R, own = beads([q])
    i, j, d = Near(tri.mean(1), 4.0).pairs(C)
    near = np.unique(i)
    if not len(near):
        return q
    depth = np.full(len(C), -9.0)
    use = np.unique(j)
    depth[near] = BV.facing(C[near], tri[use])
    out = unit(add(i, np.exp(-(d / 1.0) ** 2 / 2)[:, None] * way[j], len(C)))
    push = np.where((depth > -2) & (depth < 1.2), np.clip(depth + R - BV.SINK, 0, 1.5), 0)
    push[push < 0.05] = 0
    if not push.any():
        return q
    i, j, d = Near(C, 2.5).pairs(C)
    most = np.zeros(len(C))
    np.maximum.at(most, i, push[j] * np.clip(1.5 - d / 1.6, 0, 1))
    return carried(q, own[0], C, out * most[:, None])


def along_with(q, old, went, _):
    """Vessels lying on the dura, taken up with it where it has been raised."""
    i, j, d = Near(old, 4.0).pairs(q)
    w = np.exp(-(d / 1.2) ** 2 / 2)[:, None]
    sums = add(i, w, len(q))
    near = np.full(len(q), 9.0)
    np.minimum.at(near, i, d)
    return q + add(i, w * went[j], len(q)) / np.maximum(sums, 1e-12) * np.clip((4 - near) / 1.5, 0, 1)[:, None]


# ---------------------------------------------------------------- 4. the cavernous sinuses

def signed(full, h, reach):
    a = distance(~full, reach, h)
    a[~full] = -distance(full, reach, h)[~full]
    return -(a + np.where(full, -h / 2, h / 2))          # > 0 outside


def blurred(a, s):
    """Gaussian blur, s in voxels, along every axis."""
    n = int(np.ceil(3 * s))
    k = np.exp(-(np.arange(-n, n + 1) / s) ** 2 / 2)
    k /= k.sum()
    for ax in range(a.ndim):
        b = np.pad(a, [(n, n) if d == ax else (0, 0) for d in range(a.ndim)], mode='edge')
        a = sum(w * np.take(b, range(q, q + a.shape[ax]), ax) for q, w in enumerate(k))
    return a


def surface(phi, g):
    """The surface phi = 0 (phi < 0 inside), a point to every cell it goes through."""
    s = phi < 0
    n = np.array(phi.shape) - 1
    total, count = np.zeros((*n, 3)), np.zeros(n, int)
    corner = lambda c: tuple(slice(c[d], c[d] + n[d]) for d in range(3))
    for ax in range(3):
        for c in np.ndindex(2, 2, 2):
            if c[ax]:
                continue
            e = list(c)
            e[ax] = 1
            a, b = phi[corner(c)], phi[corner(e)]
            m = (a < 0) != (b < 0)
            t = np.where(m, a / np.where(a == b, 1, a - b), 0)
            count += m
            for d in range(3):
                total[..., d] += m * (t if d == ax else c[d])
    has = count > 0
    number = np.full(n, -1)
    number[has] = np.arange(has.sum())
    cells = np.argwhere(has)
    v = g.lo + (cells + total[has] / count[has][:, None] + 0.5) * g.h
    faces = []
    for ax in range(3):
        u, w = (ax + 1) % 3, (ax + 2) % 3
        a = [slice(1, -1)] * 3
        a[ax] = slice(0, -1)
        b = list(a)
        b[ax] = slice(1, None)
        cross = s[tuple(a)] != s[tuple(b)]
        at = np.argwhere(cross) + np.array([0 if d == ax else 1 for d in range(3)])
        into = s[tuple(a)][cross]
        q = []
        for du, dw in ((0, 0), (1, 0), (1, 1), (0, 1)):
            c = at.copy()
            c[:, u] -= du
            c[:, w] -= dw
            q.append(number[tuple(c.T)])
        q = np.stack(q, 1)
        q[~into] = q[~into][:, ::-1]
        faces += [q[:, [0, 1, 2]], q[:, [0, 2, 3]]]
    return v, np.concatenate(faces)


def cavity(vault, seed, h, gate=1.5):
    """What of the space on the brain's side of the vault's dura is in reach from the brain. The dura has a few small
    holes at the vessels: the way goes only where there is room for a ball of `gate` mm, and then up to the dura."""
    free = signed(vault, h, 4.0) > gate
    on = seed & free
    while True:
        new = on.copy()
        for ax in range(3):
            for way in (slice(1, None), slice(None, -1)):
                to = [slice(None)] * 3
                to[ax] = way
                back = [slice(None)] * 3
                back[ax] = slice(None, -1) if way.start else slice(1, None)
                new[tuple(to)] |= on[tuple(back)]
        new &= free
        if new.sum() == on.sum():
            return (signed(on, h, 4.0) < gate + h / 2) & ~vault
        on = new


def sleeve(sinus, nerves, twig, sac, keep_off, brains):
    """The leaf of dura over a cavernous sinus and the nerves in its wall, with Meckel's cave behind it:
    (mesh, tint) and `out`, how far a point is outside it, mm. `nerves` are (mesh, z it starts from)."""
    h = 0.4
    lo, hi = sinus[0].min(0) - 9, sinus[0].max(0) + 9
    lo[2], hi[2] = MOUTH - 6, 42.0
    g = BB.Grid(lo, hi, h)
    z = g.lo[2] + (np.arange(g.shape[2]) + 0.5) * h
    vault = filled([sac], g)
    inner = cavity(vault, filled(brains, g), h)
    within = signed(inner, h, 8.0)                   # < 0 on the brain's side of the dura
    cords = np.zeros(g.shape, bool)
    for m, start in nerves:
        cords |= filled([m], g) & (z >= start)
    cords &= within < 1.5                            # not what has gone out through the dura
    vein = blurred(signed(filled([sinus], g), h, 8.0), 1.5)
    near = signed(cords, h, 8.0)
    near = np.minimum(near, signed(filled([twig], g) & (near < 5.0) & (within < 1.5), h, 8.0) + 1.3)
    phi = np.minimum(vein, blurred(near, 0.8) - (ROOM - OFF))
    # Drawn over the whole bundle as a sheet is, not into the gaps in it.
    phi = np.minimum(phi, signed(phi < SPAN, h, 12.0) + SPAN)
    phi = blurred(phi, 2.0)
    # That and what is about it, running smoothly on into the vault's dura: SINKS under its face, so that the
    # leaf goes in cleanly at its edge and the two never lie in the same place.
    a, b = phi - OFF - LEAF, blurred(signed(vault, h, 8.0), 1.0) + SINKS
    k = 2.5
    t = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    whole = b * (1 - t) + a * t - k * t * (1 - t)
    leaf = np.maximum.reduce([whole, -(whole + LEAF), a - 3.0, -(b + 0.6), blurred(within, 1.0) - SINKS - 0.2, np.broadcast_to(MOUTH - z, g.shape)])
    if keep_off:
        leaf = np.maximum(leaf, 0.3 - blurred(signed(filled(keep_off, g), h, 4.0), 1.0))
    v, f = surface(leaf, g)
    # The band is over the sinus only, and fades out where the leaf comes down to the vault.
    tone = np.clip((3.6 - Field(vein, g).at(v)) / 1.8, 0, 1) * np.clip((Field(b, g).at(v) - SINKS) / 1.2, 0, 1)
    over = np.maximum.reduce([whole, a - 0.8, np.broadcast_to(MOUTH - z, g.shape)])
    return (v, f), np.round(255 * tone).astype(np.uint8), Field(over, g), g


def set_back(verts, out, g, tissue_meshes, side):
    """How far each point of the brain moves so that none is within CLEAR of the leaf. Seen along the way from the
    sinus into the brain, a column of tissue that starts inside the leaf is squeezed together from there to
    BACK mm behind it."""
    tissue = filled(tissue_meshes, g)
    full = tissue & (out.a < CLEAR)
    if not full.any():
        return np.zeros_like(verts)
    p = g.lo + (np.argwhere(full) + 0.5) * g.h
    w = unit(out.slope(p, 1.0)).mean(0)
    w = unit((w * [1, 1, 0.3])[None])[0]
    u = unit(np.cross(w, [0, 0, 1.0])[None])[0]
    z = np.cross(w, u)
    c = 0.4
    lo = np.array([(p @ u).min(), (p @ z).min()]) - 8
    n = np.ceil((np.array([(p @ u).max(), (p @ z).max()]) + 8 - lo) / c).astype(int)
    # Where each column leaves the leaf (the last place along it that is too near), and from there inward how far
    # the tissue goes on: what lies beyond a gap is on the other side of the sinus.
    s = np.arange((p @ w).min() - 1, (p @ w).max() + 10, 0.2)
    mid = np.stack(np.meshgrid(*[lo[d] + (np.arange(n[d]) + 0.5) * c for d in range(2)], indexing='ij'), -1).reshape(-1, 2)
    last, first, ended = np.full(len(mid), -np.inf), np.full(len(mid), np.inf), np.zeros(len(mid), bool)
    brain = Field(tissue.astype(float), g)
    for x in s[::-1]:
        q = mid[:, :1] * u + mid[:, 1:] * z + x * w
        within = np.all((q > g.lo) & (q < g.lo + np.array(g.shape) * g.h), 1)
        near, there = within & (out.at(q) < CLEAR), within & (brain.at(q) > 0.5)
        fresh = near & ~np.isfinite(last)
        last[fresh] = x
        on = np.isfinite(last) & ~ended
        first[on & there] = x
        ended |= on & ~there & (np.isfinite(first) | (last - x > 1.0))
    last = last.reshape(n)
    deep = np.where(np.isfinite(first), last.ravel() - first, 0).reshape(n)
    print('  %s: %d mm3 of brain in it, up to %.1f mm deep, pressed towards %s' % ('right' if side > 0 else 'left', full.sum() * g.h ** 3, deep.max(), w.round(2)))
    # A little more round about, so that no point between two columns is left behind, then evened out.
    wide = deep.copy()
    r = 3
    for a in range(-r, r + 1):
        for b in range(-r, r + 1):
            if a * a + b * b <= r * r:
                wide = np.maximum(wide, np.roll(deep, (a, b), (0, 1)))
    wide = np.maximum(blurred(wide, 3.0), deep)
    level = np.where(np.isfinite(last), last, np.nan)
    seen = np.isfinite(level)
    fill = np.where(seen, level, 0.0)
    level = np.where(seen, level, blurred(fill, 4.0) / np.maximum(blurred(seen.astype(float), 4.0), 1e-6))
    level[blurred(seen.astype(float), 4.0) < 1e-4] = level[seen].min()
    two = BB.Grid(np.array([0, *lo]), np.array([0, *lo]) + c, c)
    look = lambda m: Field(np.repeat(m[None], 3, 0), two).at(np.concatenate([np.full((len(verts), 1), 0.6), np.stack([verts @ u, verts @ z], 1)], 1))
    inside = np.all((np.stack([verts @ u, verts @ z], 1) > lo) & (np.stack([verts @ u, verts @ z], 1) < lo + (n - 1) * c), 1)
    P, H, x = look(wide), look(level), verts @ w
    s0 = x - H                                   # where it is: 0 at the leaf, < 0 within it
    m = inside & (P > 0.02) & (s0 > -P - 1.5) & (s0 < BACK)
    new = (s0 + P) * BACK / (BACK + P)
    return np.where(m, np.maximum(new - s0, 0), 0)[:, None] * w


def cavernous(parts, geo, sac):
    """Cover both cavernous sinuses and press the brain back from them. Changes `geo`; returns the new parts and their tints."""
    tints, extra = {}, []
    sinus = next(p for p in parts if CAVERNOUS.search(p['name']))
    beside = [geo[p['id']] for p in parts if p['kind'] == 'brain' and (p['group'] == 'Brainstem' or re.search('pituitary gland', p['name'], re.I))]
    # The hemispheres only: the brainstem and hypothalamus lie beside the sinus, not in it. The ventricles are walled
    # by the brain and move with it.
    soft = [p for p in parts if (p['kind'] == 'brain' and p['group'] in HEMISPHERE) or p['kind'] == 'ventricle']
    for side in (1, -1):
        sv, sf = geo[sinus['id']]
        def nerve(what):
            return [geo[p['id']] for p in parts if p['kind'] == 'nerve' and re.search(what % ('right' if side > 0 else 'left'), p['name'], re.I)]
        nerves = [(m, start) for what, start in HELD for m in nerve(what)]
        assert len(nerves) == 10, len(nerves)
        (lv, lf), lt, out, g = sleeve((sv * (flip if side < 0 else 1), sf), nerves, nerve(TWIG)[0], geo[sac['id']], beside,
                                      [geo[p['id']] for p in parts if p['kind'] == 'brain' and p['group'] in HEMISPHERE])
        name = "Dural wall of %s cavernous sinus and Meckel's cave" % ('right' if side > 0 else 'left')
        leaf = {**{k: sac[k] for k in ('kind', 'group', 'tissue')}, 'id': sinus['id'] + ('-W' if side > 0 else '-WL'), 'name': name}
        extra.append(leaf)
        geo[leaf['id']], tints[leaf['id']] = (lv, lf), lt
        print('  %s: %d points' % (name, len(lv)))
        assert len(lv) < 65536
        was = np.concatenate([geo[p['id']][0] for p in soft])
        for _ in range(2):              # and once more, for what lies askew to the first way
            give = set_back(np.concatenate([geo[p['id']][0] for p in soft]), out, g, [geo[p['id']] for p in soft if p['kind'] == 'brain'], side)
            at = 0
            for p in soft:
                v, f = geo[p['id']]
                u = give[at:at + len(v)]
                at += len(v)
                if np.abs(u).max() > 0.02:
                    geo[p['id']] = (v + u, f)
        give = np.concatenate([geo[p['id']][0] for p in soft]) - was
        rest = filled([geo[p['id']] for p in soft if p['kind'] == 'brain'], g) & (out.a < 0)
        print('    pressed back by up to %.1f mm; %.0f mm3 left in it' % (np.linalg.norm(give, axis=1).max(), rest.sum() * g.h ** 3))
    return extra, tints


# ---------------------------------------------------------------- the whole

def settled(p):
    """The trunks at the base of the brain, and what lies in the lateral fissure."""
    return bool((p.get('major') and BV.HELD.search(p['name'])) or SETTLED.search(p['name']))


def report(what, tissue, C, R):
    d = tissue.at(C)
    print('  %s: %d of %d places in tissue; 95th and 99th percentile of depth %.1f and %.1f mm' % (
        what, (d > 0.1).sum(), len(d), *np.percentile(np.maximum(d, 0), [95, 99])))


def main(data):
    np.seterr(all='ignore')
    t0 = time.time()
    meta, buf = BB.read_atlas(data)
    parts = meta['parts']
    brains = [p for p in parts if p['kind'] == 'brain' and p['group'] != 'Spinal cord']
    geo = {p['id']: BB.atlas_mesh(p, buf) for p in parts}
    both = lambda p: [geo[p['id']][0]] + ([geo[p['id']][0] * flip] if p.get('mirrorName') else [])
    every = np.concatenate([geo[p['id']][0] for p in brains])
    g = BB.Grid(every.min(0) - 14, every.max(0) + 14, H)
    sac = next(p for p in parts if p['id'] == BV.SAC)
    if 'tint' in sac:
        sys.exit('This atlas has been through build_layers.py already: start again from build_data.py.')

    def solidity():
        full = filled([geo[p['id']] for p in brains], g)
        a = distance(~full, FAR)
        a[~full] = -distance(full, FAR)[~full]
        return Field(a + np.where(full, -H / 2, H / 2), g)

    tissue = solidity()
    duras = [m for p in parts if p['kind'] == 'dura' for m in ([geo[p['id']]] + ([(geo[p['id']][0] * flip, geo[p['id']][1])] if p.get('mirrorName') else []))]
    dura = Field(distance(filled(duras, g), 6.0), g)
    vault = Field(distance(filled([geo[sac['id']]], g), 24.0), g)
    print('volumes (%.0fs)' % (time.time() - t0))

    # 1. Vessels.
    mine = [p for p in parts if p['kind'] in ('artery', 'vein') and p['group'] in SURFACE
            and (not INSIDE.search(p['name']) or CORTICAL.search(p['name']))]
    fixed = np.concatenate([v for p in parts if p['group'] == 'Dural venous sinuses' or settled(p) for v in both(p)])
    moved, groove = {}, []
    for side in (1, -1):
        which = [p for p in mine if (side > 0 or p.get('mirrorName')) and not settled(p)]
        tubes = [geo[p['id']][0] * (flip if side < 0 else 1) for p in which]
        C, R, own = beads(tubes)
        fi, fj, fd = Near(fixed, ANCHOR + 1).pairs(C)
        held = np.full(len(C), ANCHOR + 1.0)
        np.minimum.at(held, fi, fd)
        tube = np.concatenate([np.full(n, k) for k, (_, _, n) in enumerate(own)])
        kind = np.array([p['kind'] == 'vein' for p in which]).astype(int)[tube]
        leave = dives(C, R, kind, tube, tissue, fixed)
        leave |= np.array([bool(STEM.search(p['name'])) for p in which])[tube]
        print('  left where they dive in: ' + ', '.join('%s (%d of %d)' % (p['name'], leave[tube == k].sum(), (tube == k).sum()) for k, p in enumerate(which) if leave[tube == k].any()), flush=True)
        report('before, %s' % ('right and middle' if side > 0 else 'mirrored'), tissue, C, R)
        U = np.zeros_like(C) if '--still' in sys.argv else lift(C, R, tube, held, tissue, dura, vault, leave)
        report('after', tissue, C + U, R)
        print('  moved by up to %.1f mm, median of those moved %.1f' % (np.linalg.norm(U, axis=1).max(), np.median(np.linalg.norm(U, axis=1)[np.linalg.norm(U, axis=1) > 0.2]) if (np.linalg.norm(U, axis=1) > 0.2).any() else 0))
        if '--list' in sys.argv:
            d0, d1, far = tissue.at(C), tissue.at(C + U), np.linalg.norm(U, axis=1)
            rows = [(((d1 > 0.3) & (tube == k) & ~leave).sum(), (tube == k).sum(), d1[(tube == k) & ~leave].max(initial=0), far[tube == k].max(), ((d0 > .3) & (tube == k)).sum(), vault.at(C[tube == k]).mean(), p['name']) for k, p in enumerate(which)]
            for x in sorted(rows, key=lambda x: -x[0])[:40]:
                print('    %4d of %4d still in, deepest %.1f, moved %.1f, was in %d, under dura %.0f  %s' % x)
        for p, v, o in zip(which, tubes, own):
            moved.setdefault(p['id'], {})[side] = (v, carried(v, o, C, U))
        # The trunks do not move, but lie on the brain too.
        trunks = [p for p in mine if settled(p) and (side > 0 or p.get('mirrorName'))]
        Ct, Rt, _ = beads([geo[p['id']][0] * (flip if side < 0 else 1) for p in trunks])
        groove.append((np.concatenate([(C + U)[~leave], Ct]), np.concatenate([R[~leave], Rt])))
    print('vessels (%.0fs)' % (time.time() - t0))

    # 2. Grooves. The way out of the brain at each bead, evened out along the vessel.
    C, R = np.concatenate([c for c, _ in groove]), np.concatenate([r for _, r in groove])
    near = np.clip((CONVEX - vault.at(C)) / 4, 0, 1)[:, None]
    way = unit(near * -vault.slope(C, 2.0) + (1 - near) * -tissue.slope(C, 1.0))
    i, j, d = Near(C, 6.0).pairs(C)
    way = unit(add(i, np.exp(-(d / 2.5) ** 2 / 2)[:, None] * way[j], len(C)))
    use = tissue.at(C) < 2.0           # what could not be brought out is not dug for
    solidv = [geo[p['id']] for p in brains]
    allv = np.concatenate([v for v, _ in solidv])
    one, inv = np.unique(np.round(allv, 3), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    at, faces = 0, []
    for v, f in solidv:
        faces.append(inv[f + at])
        at += len(v)
    give = press(one, np.concatenate(faces), C[use], R[use], way[use], (vault.at(C) < LID)[use])
    size = np.linalg.norm(give, axis=1)
    print('brain: %d of %d points give way, by up to %.1f mm, %.1f in the middle (%.0fs)' % ((size > 0.05).sum(), len(one), size.max(), np.median(size[size > 0.05]) if (size > 0.05).any() else 0, time.time() - t0))
    at = 0
    for p, (v, f) in zip(brains, solidv):
        u = give[inv[at:at + len(v)]]
        at += len(v)
        if np.abs(u).max() > 0.02:
            geo[p['id']] = (v + u, f)
    report('in the end', solidity(), C, R)

    # 3. Sinuses.
    v, f, tint, up = cover(*geo[sac['id']], [(m, geo[p['id']][1]) for p in parts if COVERED.search(p['name']) for m in both(p)], every)
    geo[sac['id']] = (v, f)
    pts, _ = BV.inner_face(v.astype(np.float32), f[:, [0, 2, 1]], every.astype(np.float32))
    among = {tuple(p) for p in np.round(pts, 3)}
    outer = v[f[np.array([tuple(p) in among for p in np.round(v.astype(np.float32), 3)])[f].all(1)]]
    turn = unit(np.cross(outer[:, 1] - outer[:, 0], outer[:, 2] - outer[:, 0]))
    for p in parts:
        if BV.DURAL.search(p['name']) and not p.get('mirrorName'):
            q, t = geo[p['id']]
            new = seated(along_with(q, *up), outer[:, [0, 2, 1]], turn) if re.search('mening', p['name'], re.I) else along_with(q, *up)
            if np.abs(new - q).max() > 0.05:
                print('  %s brought up onto the dura, by up to %.1f mm' % (p['name'], np.linalg.norm(new - q, axis=1).max()))
            geo[p['id']] = (new, t)
        elif (p['kind'] == 'vein' and p['group'] in SURFACE and not re.search('medullary|pontine', p['name'], re.I)) or (p['kind'] == 'dura' and p is not sac):
            here = moved.setdefault(p['id'], {})
            for side in (1, -1) if p.get('mirrorName') else (1,):
                was, now = here.get(side, (geo[p['id']][0] * (flip if side < 0 else 1),) * 2)
                new = kept_in(now, up[0] + up[1], up[2])
                if np.abs(new - now).max() > 0.02:
                    print('  %s%s put back under the dura by a sinus' % (p['name'], ' (left)' if side < 0 else ''))
                here[side] = (was, new)
    print('dura: %d points (%.0fs)' % (len(v), time.time() - t0))

    # 4. The nerves of the eye muscles, and the cavernous sinuses they come through.
    def solid(meshes):
        lo = [-32, -24, 8] if side > 0 else [2, -24, 8]
        k = BB.Grid(lo, np.add(lo, [30, 36, 46]), 0.3)
        out = Field(signed(filled(meshes, k), 0.3, 6.0), k)
        return lambda q: (out.at(q), unit(out.slope(q, 0.5)))
    for side in (1, -1):
        orbital_nerves.reroute(parts, geo, side, solid)
    extra, tints = cavernous(parts, geo, sac)
    tints[sac['id']] = tint
    print('cavernous sinuses (%.0fs)' % (time.time() - t0))

    # Out again. A vessel that no longer is the mirror image of its fellow becomes two parts.
    out, blob, n, split, worst = [], bytearray(), 0, 0, 0.0

    def put(m, v, f):
        while len(blob) % 4:
            blob.append(0)
        m['vOff'], m['vCount'] = len(blob), len(v)
        blob.extend(np.asarray(v, '<f4').tobytes())
        m['iOff'], m['iCount'] = len(blob), f.size
        blob.extend(np.asarray(f, '<u2').tobytes())
        if m['id'] in tints:
            m['tint'] = len(blob)
            blob.extend(np.asarray(tints[m['id']], 'u1').tobytes())
        out.append(m)
    for m in parts + extra:
        v, f = geo[m['id']]
        here = moved.get(m['id'], {})
        far = max([np.linalg.norm(b - a, axis=1).max() for a, b in here.values()], default=0)
        if far < 0.03:
            put(m, v, f)
            continue
        n += 1
        worst = max(worst, far)
        if m.get('mirrorName') and np.linalg.norm(here[-1][1] * flip - here[1][1], axis=1).max() > 0.05:
            split += 1
            other = {k: x for k, x in m.items() if k != 'mirrorName'}
            other['id'], other['name'] = m['id'] + '-L', m.pop('mirrorName')
            put(m, here[1][1], f)
            put(other, here[-1][1], f[:, [0, 2, 1]])
        else:
            put(m, here[1][1], f)
    meta['parts'] = out
    with open(os.path.join(data, 'atlas.bin'), 'wb') as h:
        h.write(blob)
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('%d vessels moved, by up to %.1f mm; %d of them now differ on the left. %d parts, %.1f MB (%.0fs)' % (n, worst, split, len(out), len(blob) / 1e6, time.time() - t0))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
