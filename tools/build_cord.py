#!/usr/bin/env python3
"""Run the medulla into the cervical cord, and give the cord its dura and its nerve roots.

Usage:  python3 tools/build_cord.py [atlas folder]     (after tools/build_carotid.py; once per atlas)

1.  The cord. The dataset's medulla ended 57 mm down in a flat stump, 17 mm wide, and the cord, thinner and of another colour,
    began inside it. From 41 mm down the two are drawn anew as one body. Its outline goes over from that of the medulla to that of
    the cord, which has the size the cord has in life at the height of each vertebra (Frostell et al., Front Neurol
    2016;7:238, doi 10.3389/fneur.2016.00238). At the foramen magnum it is divided, in one ring that both have, into the halves
    of the medulla and the cord. The cord has pia, as the brainstem has. The vessels, rootlets and pia that lay on the surface
    are carried with it.
2.  The dura. It starts within the edge of the cranial dura, all the way round the foramen magnum, and goes down to the lower end of
    C7. From C2 on it is 11 to 13.5 mm deep and 17 to 19 wide: depth on MRI of 1211 people at the discs (Machino et al., J Orthop 2021,
    doi 10.1016/j.jor.2021.03.005) and of 2453 behind the vertebrae (Nell et al., PLoS One 2019, doi
    10.1371/journal.pone.0222682), width from the areas the former give. It lies nearer to the vertebral bodies than to the arches, and
    nowhere in bone. It is drawn 0.55 mm thick; in life it is about 0.4 mm.
3.  The roots, C1 to C8. The rootlets come off the cord over 5 mm at C1 and 12 to 13 from C3 on, about one vertebra
    above the foramen they are for (levels from Frostell; numbers and lengths from Aydogmus & Cavdar, Int J Spine Surg
    2020;14:455, doi 10.14444/7060, and Mendez et al., Mayo Clin Proc 2021). C1 has a ventral root alone, as about half of people have.
    Each pair leaves the sac in one sleeve of dura, through this skeleton's own foramen, above the vertebra of its number,
    and behind the vertebral artery. Between C3 and C6 the skeleton's foramina are slots 3 to 4 mm high, half of what they are in
    life. There up to 2 mm is taken off the bone, so that a sleeve 5 mm thick goes through. The ganglion of the dorsal root lies in the sleeve. Sleeve and roots end together, just past it.
    No measurement in mm of the length of the sleeves was found: that is a choice made here.

Needs numpy, scipy, pyfqmr and manifold3d.
"""
import json
import os
import re
import sys
import time

import numpy as np
from scipy import ndimage as ndi
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_carotid as BC  # noqa: E402
import build_layers as BL  # noqa: E402
import build_pia as BP  # noqa: E402
import courses  # noqa: E402

HALVES = {'FJ1769': 1, 'FJ1831': -1}         # of the medulla: left and right
CORD, VAULT, STEM_PIA = 'FJ4426', 'FJ3890', 'PIA-the-brainstem'
SPINE = ['FJ6411', 'FJ6295', 'FJ6296', 'FJ3161', 'FJ3164', 'FJ3167', 'FJ3170', 'FJ3172']      # occiput, C1 to C7
VERTEBRAL = 'FJ5015-neck'
DURA, ROOTS = 'Cervical dura', 'Cervical nerve roots'                                        # groups
ANEW, CUT, STUMP, END = -41.0, -47.0, -56.5, -167.0      # viewer Y: drawn anew from; medulla above, cord below; end of the old medulla; of the cord
SETTLED = -58.0                              # viewer Y from which on the outline is the cord's alone
BOTTOM = -165.5                              # viewer Y where the dura is cut
# Viewer Y of the middle of C1 to C7 and T1: width and depth of the cord there, mm
CORD_SIZE = np.array([(-60, 11.5, 8.2), (-72, 12.3, 7.9), (-93, 13.1, 7.6), (-108, 13.3, 7.3), (-124, 13.1, 7.0), (-139, 12.1, 6.8), (-154, 11.0, 6.8), (-170, 10.2, 6.9)])
# The sac: viewer Y, half its width, half its depth, and the z of its middle
SAC = np.array([(-54, 10.6, 8.3, -25.6), (-62, 9.9, 7.6, -24.8), (-74, 9.4, 6.7, -22.6), (-86, 9.2, 6.2, -21.0), (-100, 9.1, 5.7, -19.0), (-114, 9.0, 5.4, -16.3),
                (-120, 9.0, 5.3, -15.2), (-126, 9.0, 5.4, -15.1), (-138, 8.8, 5.6, -15.6), (-150, 8.6, 5.9, -17.4), (-168, 8.4, 6.0, -21.0)])
MID = -0.6                                   # viewer X of the middle of the canal
THICK = 0.55                                 # mm: the dura
# For each root: viewer Y of the middle of its line of rootlets, and that line's length; dorsal and ventral rootlets; then where the
# sleeve goes: at the wall of the sac, in the foramen, and at its end, as (mm from the middle, viewer Y, viewer Z)
LEVEL = {
    1: (-50.5, 5.0, 0, 4, [(10.5, -53.2, -24.5), (13.5, -53.8, -25.0), (17.0, -54.6, -25.6)]),
    2: (-62.5, 8.5, 6, 5, [(9.8, -66.8, -23.6), (13.0, -68.2, -24.2), (18.0, -69.6, -24.8)]),
    3: (-76.0, 12.0, 6, 6, [(9.2, -82.0, -19.5), (13.5, -84.6, -17.0), (18.5, -84.6, -16.6)]),
    4: (-90.0, 12.5, 7, 6, [(9.0, -96.6, -17.0), (13.0, -99.2, -14.4), (18.0, -99.6, -15.3)]),
    5: (-104.5, 13.0, 8, 6, [(8.9, -110.4, -15.4), (13.0, -112.6, -13.0), (18.0, -112.2, -12.4)]),
    6: (-119.5, 13.0, 8, 6, [(8.8, -125.0, -14.6), (13.0, -127.0, -13.4), (18.0, -126.8, -13.8)]),
    7: (-134.0, 12.0, 7, 6, [(8.6, -140.4, -15.0), (13.0, -143.4, -12.2), (18.5, -146.0, -10.4)]),
    8: (-148.0, 10.5, 7, 6, [(8.4, -155.6, -18.0), (13.0, -160.0, -17.0), (18.0, -162.4, -14.6)]),
}
SLEEVE = {1: 1.5, 2: 2.6, 3: 2.6, 4: 2.7, 5: 2.8, 6: 2.8, 7: 2.9, 8: 2.8}       # mm: its radius, outside, where the foramen lets it
TRUNK = {1: (0, 0.55), 2: (0.9, 0.6), 3: (0.8, 0.6), 4: (0.85, 0.65), 5: (0.95, 0.75), 6: (1.0, 0.75), 7: (1.05, 0.75), 8: (1.0, 0.7)}      # mm: radii of dorsal and ventral root
GANGLION = 2.1                               # mm: its radius, if the foramen lets it
THREAD = (0.36, 0.28)                        # mm: radii of a dorsal and a ventral rootlet
LEAST = 2.4                                  # mm: a sleeve is never thinner than this but at C1. Where the foramen is, it is widened
FREE = 0.4                                   # mm between the dura and bone
H = 0.35                                     # mm: voxels
N = 96                                       # points round the cord
FACES = 42000                                # triangles of the dura
flip = np.array([-1.0, 1, 1])


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def section(v, f, y):
    """The points in which the edges of a mesh go through a level."""
    a, b = v[f].reshape(-1, 3), v[f[:, [1, 2, 0]]].reshape(-1, 3)
    m = (a[:, 1] > y) != (b[:, 1] > y)
    a, b = a[m], b[m]
    return a + ((y - a[:, 1]) / (b[:, 1] - a[:, 1]))[:, None] * (b - a)


def outline(p, c, ang):
    """How far out a level's points lie about c, in each direction."""
    d = p[:, [0, 2]] - c
    at, r = np.arctan2(d[:, 1], d[:, 0]), np.hypot(*d.T)
    out = np.full(len(ang), np.nan)
    wide = np.pi / len(ang) * 1.5
    for i, a in enumerate(ang):
        near = np.abs((at - a + np.pi) % (2 * np.pi) - np.pi) < wide
        if near.any():
            out[i] = r[near].max()
    ok = ~np.isnan(out)
    out = np.interp(ang, ang[ok], out[ok], period=2 * np.pi)
    return ndi.gaussian_filter1d(out, 1.0, mode='wrap')


class Body:
    """Of the medulla and the cord: where the middle is, and how far out the surface, before and after."""
    def __init__(self, halves, cord):
        self.ang = np.arange(N) * 2 * np.pi / N - np.pi
        self.y = np.arange(ANEW + 1.0, END - 3, -0.5)
        stem = np.concatenate([halves[0][0], halves[1][0]]), np.concatenate([halves[0][1], halves[1][1] + len(halves[0][0])])
        first = section(*stem, ANEW)
        z0, x0 = (first[:, 2].min() + first[:, 2].max()) / 2, (first[:, 0].min() + first[:, 0].max()) / 2
        self._z = PchipInterpolator(-np.array([-30, ANEW, -47, -54, *SAC[1:, 0]]), [z0, z0, z0 - 0.7, -23.2, -23.6, *(SAC[2:, 3] + 0.3)])
        self._x = PchipInterpolator([30, -ANEW, 60, 175], [x0, x0, MID, MID])
        was, now = [], []
        a = self.ang
        w, d = PchipInterpolator(-CORD_SIZE[:, 0], CORD_SIZE[:, 1] / 2), PchipInterpolator(-CORD_SIZE[:, 0], CORD_SIZE[:, 2] / 2)
        turn = lambda to: np.abs((a - to + np.pi) % (2 * np.pi) - np.pi)          # noqa: E731
        # Furrows down the front and the back, and shallow ones where the dorsal rootlets go in.
        furrow = 0.75 * np.exp(-(turn(np.pi / 2) / 0.09) ** 2) + 0.4 * np.exp(-(turn(-np.pi / 2) / 0.08) ** 2)
        for y in self.y:
            c = self.middle(np.array([y]))[0]
            m = outline(section(*stem, max(y, STUMP)), self.middle(np.array([max(y, STUMP)]))[0], a)
            o = outline(section(*cord, min(y, -48.5)), self.middle(np.array([min(y, -48.5)]))[0], a) if y > -149 else o
            old = np.maximum(m, o) if y > STUMP - 0.5 else o
            t = max(-y, 60.0)
            hw, hd = float(w(t)), float(d(t))
            e = 2.2                                                                # a little fuller than an ellipse
            new = (np.abs(np.cos(a) / hw) ** e + np.abs(np.sin(a) / hd) ** e) ** (-1 / e) - furrow
            s = smooth((ANEW - y) / (ANEW - SETTLED))
            was.append(old)
            now.append((1 - s) * m + s * new)
        self.was, self.now = np.array(was), ndi.gaussian_filter1d(np.array(now), 1.0, axis=0, mode='nearest')
        keep = self.y >= ANEW
        self.now[keep] = self.was[keep] = np.array(now)[keep]

    def middle(self, y):
        t = np.clip(-np.asarray(y, float), 30, 168)
        return np.stack([self._x(t), self._z(t)], -1)

    def out(self, table, ang, y):
        i = (np.asarray(ang) - self.ang[0]) / (2 * np.pi / N)
        j = np.clip((self.y[0] - np.asarray(y)) / 0.5, 0, len(self.y) - 1)
        return ndi.map_coordinates(np.pad(table, ((0, 0), (4, 4)), mode='wrap'), [j, i % N + 4], order=1)

    def polar(self, p):
        c = self.middle(p[:, 1])
        d = p[:, [0, 2]] - c
        return c, np.arctan2(d[:, 1], d[:, 0]), np.hypot(*d.T)

    def at(self, ang, y, off=0.0):
        """Points on the new surface."""
        ang, y = np.broadcast_arrays(np.asarray(ang, float), np.asarray(y, float))
        c, r = self.middle(y), self.out(self.now, ang, y) + off
        return np.stack([c[..., 0] + r * np.cos(ang), y, c[..., 1] + r * np.sin(ang)], -1)

    def carry(self, v):
        """What lies on the old surface goes with it; what is 7 mm off it stays."""
        c, a, r = self.polar(v)
        off = r - self.out(self.was, a, v[:, 1])
        go = (self.out(self.now, a, v[:, 1]) - self.out(self.was, a, v[:, 1])) * (1 - smooth((off - 1.5) / 5.5))
        go = np.where(v[:, 1] < ANEW, go, 0)
        # Inside, in proportion.
        go = np.where(off < 0, go * np.clip(r / np.maximum(r - off, 1e-6), 0, 1), go)
        out = v.copy()
        out[:, 0] += go * np.cos(a)
        out[:, 2] += go * np.sin(a)
        return out


def solid(M, v, f):
    s = M.Manifold(M.Mesh(np.asarray(v, np.float32), np.asarray(f, np.uint32)))
    assert s.status() == M.Error.NoError and s.volume() > 0, (s.status(), s.volume())
    return s


def above(M, v, f, y):
    """What of a closed mesh lies above a level, without a lid."""
    v, f = BB.weld(v, f)
    m = solid(M, v, f).trim_by_plane((0, 1, 0), y).to_mesh()
    v, f = BB.weld(np.asarray(m.vert_properties, float)[:, :3], np.asarray(m.tri_verts).astype(np.int64))
    lid = (np.abs(v[f][:, :, 1] - y) < 1e-3).all(1)
    return v, f[~lid], f[lid]


def zipped(a, ta, b, tb):
    """Triangles between two rows of points, numbered a and b, that run the same way by ta and tb."""
    i = j = 0
    out = []
    while i < len(a) - 1 or j < len(b) - 1:
        if j == len(b) - 1 or (i < len(a) - 1 and ta[i + 1] <= tb[j + 1]):
            out.append((a[i], a[i + 1], b[j]))
            i += 1
        else:
            out.append((a[i], b[j + 1], b[j]))
            j += 1
    return out


def outward(v, f):
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return f if np.einsum('ij,ij', a, np.cross(b, c)) > 0 else f[:, ::-1]


def agreeing(v, f):
    """The triangles of a closed mesh, all turned the way its first one is."""
    _, own = np.unique(np.round(v / 1e-4).astype(np.int64), axis=0, return_inverse=True)
    w = own.reshape(-1)[f]
    sides = {}
    for i, t in enumerate(w):
        for k in range(3):
            sides.setdefault((min(t[k], t[k - 2]), max(t[k], t[k - 2])), []).append((i, t[k] < t[k - 2]))
    odd = [e for e, s in sides.items() if len(s) % 2]               # the dataset's own has edges at which four meet
    assert not odd, '%d edges are open' % len(odd)
    turn, todo = np.full(len(f), -1), [0]
    turn[0] = 0
    while todo:
        i = todo.pop()
        for k in range(3):
            a, b = w[i][k], w[i][k - 2]
            pair = sides[min(a, b), max(a, b)]
            for j, up in pair if len(pair) == 2 else ():
                if j != i and turn[j] < 0:
                    turn[j] = turn[i] ^ (up == (a < b))
                    todo.append(j)
    return np.where(turn[:, None] == 1, f[:, ::-1], f)


def half(M, body, v, f, side):
    """One half of the medulla: the dataset's above ANEW, and from there to CUT new. The face it shares with the other half has points
    of its own down there, and so has its lower end."""
    v, f, _ = above(M, v, f, ANEW)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    k = set(map(tuple, e))
    nxt = {b: a for a, b in k if (b, a) not in k}                      # the open edge, the way round that goes with the new part
    ring = [next(iter(nxt))]
    while nxt[ring[-1]] != ring[0]:
        ring.append(nxt[ring[-1]])
    assert len(ring) == len(nxt), 'the medulla is not one piece at %.0f' % ANEW
    ring = np.array(ring)
    p = v[ring]
    # Its corners are the ends of the face on the midline, in front and behind.
    x, many = np.unique(np.round(p[:, 0], 2), return_counts=True)
    inner = np.abs(p[:, 0] - x[many.argmax()]) < 0.02
    front, back = [np.flatnonzero(inner)[(s * p[inner, 2]).argmax()] for s in (1, -1)]
    run = lambda i, j: np.roll(ring, -i)[:(j - i) % len(ring) + 1]     # noqa: E731
    one, two = run(front, back), run(back, front)[::-1]
    arc, wall = (one, two) if np.abs(v[one][:, 0]).max() > np.abs(v[two][:, 0]).max() else (two, one)
    # Round the outside, from the front to the back, in mm of the way.
    ya = np.linspace(ANEW, CUT, 13)[1:]
    c, a, _ = body.polar(v[arc])
    turned = lambda a: (side * (np.pi / 2 - a) + 1e-9 + np.pi) % (2 * np.pi) - np.pi    # noqa: E731  0 in front, pi behind
    ta = turned(a)
    ta[0], ta[-1] = min(ta[0], ta[1] - 1e-3), max(ta[-1], ta[-2] + 1e-3)
    m = N // 2 + 1
    ends = np.array([ta[0], ta[-1]])
    pts, faces, last, tl = [v], [f], arc, np.maximum.accumulate(ta)
    at = len(v)
    rows = []
    for y in ya:
        s = smooth((ANEW - y) / (ANEW - CUT))
        t = np.linspace(ends[0] * (1 - s), ends[1] * (1 - s) + np.pi * s, m)
        q = body.at(np.pi / 2 - side * t, np.full(m, y))
        pts.append(q)
        now = np.arange(m) + at
        faces.append(np.array(zipped(last, tl, now, t)))
        rows.append(now)
        last, tl, at = now, t, at + m
    # the face on the midline: a strip from the front edge to the back
    edge = [np.stack([v[wall[0]], v[wall[-1]]])] + [np.concatenate(pts)[r[[0, -1]]] for r in rows]
    top = np.arange(len(wall)) + at
    pts.append(v[wall])
    at += len(wall)
    along = np.linspace(0, 1, 9)
    tw = (v[wall][0, 2] - v[wall][:, 2]) / (v[wall][0, 2] - v[wall][-1, 2])
    last, tl = top, np.maximum.accumulate(tw)
    mid = []
    for g in edge[1:]:
        pts.append(g[0] + along[:, None] * (g[1] - g[0]))
        now = np.arange(9) + at
        mid.append(np.array(zipped(last, tl, now, along))[:, ::-1])
        last, tl, at = now, along, at + 9
    faces += mid
    # the lower end
    g = np.concatenate([np.concatenate(pts)[rows[-1]], np.concatenate(pts)[last[1:-1][::-1]]])
    pts += [g, g.mean(0)[None]]
    k = np.arange(len(g))
    faces.append(np.stack([np.full(len(g), at + len(g)), np.roll(k, -1) + at, k + at], 1))
    pts = np.concatenate(pts)
    f = agreeing(pts, np.concatenate(faces))
    solid(M, *BB.weld(pts, f))
    skin = np.zeros(len(pts), bool)
    skin[rows[0][0]:rows[-1][-1] + 1] = True                            # the new points with pia on them
    return pts, f, skin


def column(body, y, ang, off=0.0):
    """Rings of the cord's surface, as points and the triangles between them, facing out."""
    ring = np.stack([body.at(ang, np.full(len(ang), t), off) for t in y])
    m, k = len(ang), np.arange(len(ang))
    a, b = np.arange(len(y) - 1)[:, None] * m + k, np.arange(len(y) - 1)[:, None] * m + (k + 1) % m
    f = np.concatenate([np.stack([a, b, b + m], -1).reshape(-1, 3), np.stack([a, b + m, a + m], -1).reshape(-1, 3)])
    v = ring.reshape(-1, 3)
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    c = body.middle(v[f[:, 0], 1])
    if (n[:, 0] * (v[f[:, 0], 0] - c[:, 0]) + n[:, 2] * (v[f[:, 0], 2] - c[:, 1])).sum() < 0:
        f = f[:, ::-1]
    return v, f, ring


def lidded(v, f, ends):
    """A tube closed at its ends with flat faces that have points of their own."""
    v, f = [v], [f]
    at = len(v[0])
    for ring, way in ends:
        k = np.arange(len(ring))
        t = np.stack([np.full(len(ring), at + len(ring)), k + at, np.roll(k, -1) + at], 1)
        p = np.concatenate([ring, ring.mean(0)[None]])
        n = np.cross(p[t[0, 1] - at] - p[-1], p[t[0, 2] - at] - p[-1])
        v.append(p)
        f.append(t if n @ way > 0 else t[:, ::-1])
        at += len(p)
    return np.concatenate(v), np.concatenate(f)


# ---------------------------------------------------------------- the dura

def rim(vault, ang):
    """The edge of the cranial dura round the foramen magnum: for each direction about (MID, -26) its lowest point, and
    between its two faces the line that leads up from there."""
    v, f = vault
    c = np.array([MID, -26.0])
    d = v[:, [0, 2]] - c
    near = (np.hypot(*d.T) < 26) & (v[:, 1] < -30)
    f = f[near[f].any(1)]
    lead = []
    for a in ang:
        n = np.array([-np.sin(a), np.cos(a)])              # the half plane in this direction
        s = (v[:, [0, 2]] - c) @ n
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        e = e[(s[e[:, 0]] > 0) != (s[e[:, 1]] > 0)]
        w = s[e[:, 0]] / (s[e[:, 0]] - s[e[:, 1]])
        p = v[e[:, 0]] + w[:, None] * (v[e[:, 1]] - v[e[:, 0]])
        r = (p[:, [0, 2]] - c) @ np.array([np.cos(a), np.sin(a)])
        q = np.stack([r, p[:, 1]], 1)[(r > 5) & (r < 24)]
        tip = q[q[:, 1].argmin()] if a > 0 and np.sin(a) > -0.3 else q[(q[:, 1] + 0.45 * q[:, 0]).argmin()]
        # From the tip on, the mean of what lies in the next few mm: that is between the two faces.
        way = [tip]
        for lo in (0.8, 1.6, 2.4):
            g = np.linalg.norm(q - tip, axis=1)
            near_ = (g > lo - 0.6) & (g < lo + 0.6)
            way.append(q[near_].mean(0) if near_.sum() > 1 else way[-1])
        lead.append(way)
    lead = ndi.gaussian_filter1d(np.array(lead), 1.6, axis=0, mode='wrap')
    return c, lead                                         # [direction, step, (mm out, viewer Y)]


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def settled_line(p, gap, tries=60):
    """Move the inner points of a sleeve's line to where there is the most room, a little at a time."""
    p = p.copy()
    for _ in range(tries):
        q = p[1:]
        g = np.stack([gap.at(q + 0.5 * u) - gap.at(q - 0.5 * u) for u in np.eye(3)], 1)
        g[:, 0] = 0
        p[1:] += 0.12 * g * (gap.at(q) < 2.9)[:, None]
    return p


def bump(u):
    """The ganglion, 1 at its middle: `u` is mm along from where the sleeve ends."""
    return np.exp(-((u + 3.3) / 1.9) ** 2)


def tube(p, r, sides=8, cap=0.4):
    """A round tube, its ends drawn out by `cap` of its radius."""
    x = courses.frames(courses.tangents(p))
    a = np.arange(sides) * 2 * np.pi / sides
    r = np.broadcast_to(r, len(p))
    ring = p[:, None] + r[:, None, None] * (np.cos(a)[None, :, None] * x[:, None, 0] + np.sin(a)[None, :, None] * x[:, None, 1])
    k, m = np.arange(sides), len(p)
    i, j = np.arange(m - 1)[:, None] * sides + k, np.arange(m - 1)[:, None] * sides + (k + 1) % sides
    v = np.concatenate([ring.reshape(-1, 3), p[:1] - cap * r[0] * x[0, 2], p[-1:] + cap * r[-1] * x[-1, 2]])
    e = (m - 1) * sides
    f = np.concatenate([np.stack([i, j, j + sides], -1).reshape(-1, 3), np.stack([i, j + sides, i + sides], -1).reshape(-1, 3),
                        np.stack([np.full(sides, m * sides), (k + 1) % sides, k], 1), np.stack([np.full(sides, m * sides + 1), e + k, e + (k + 1) % sides], 1)])
    return v, f


def main(data):
    import manifold3d as M
    import pyfqmr
    t0 = time.time()
    meta, buf = BB.read_atlas(data)
    if not meta.get('carotid'):
        sys.exit('Run tools/build_carotid.py first.')
    if meta.get('cord'):
        sys.exit('The cord has its dura and roots already.')
    P = {m['id']: m for m in meta['parts']}
    tints = {m['id']: np.frombuffer(buf[m['tint']:m['tint'] + m['vCount']], np.uint8) for m in meta['parts'] if 'tint' in m}
    mesh = lambda i, side=0: BB.atlas_mesh(P[i], buf, side)      # noqa: E731
    replace = {}

    # ---- the medulla and the cord
    old = [BB.weld(*mesh(i)) for i in HALVES]
    body = Body(old, BB.weld(*mesh(CORD)))
    for (i, side), (v, f) in zip(HALVES.items(), old):
        v, f, skin = half(M, body, v, f, side)
        replace[i], was = (v, f), mesh(i)[0]
        t = tints[i][cKDTree(was).query(replace[i][0])[1]].copy()
        t[skin] = 255
        tints[i] = t
        print('  %s: %d points' % (P[i]['name'], len(t)))
    y = np.concatenate([np.arange(CUT, SETTLED, -0.5), np.arange(SETTLED, END, -1.0), [END]])
    v, f, ring = column(body, y, body.ang)
    pia = BP.shell(v[:len(ring) * N], f, BP.OFF, BP.OFF + BP.THICK, True)
    replace[CORD] = lidded(v, f, [(ring[0], np.array([0, 1, 0])), (ring[-1], np.array([0, -1, 0]))])
    solid(M, *BB.weld(*replace[CORD]))
    tints[CORD] = np.where(np.arange(len(replace[CORD][0])) < len(v), 255, 0).astype(np.uint8)
    print('  %s: %d points' % (P[CORD]['name'], len(replace[CORD][0])))

    # ---- what lay on them
    carried = []
    for m in meta['parts']:
        if m['kind'] not in ('artery', 'vein', 'nerve') or m['id'] in replace:
            continue
        v, f = BB.atlas_mesh(m, buf)
        if v[:, 1].min() > ANEW:
            continue
        w = body.carry(v)
        if np.abs(w - v).max() > 0.02:
            replace[m['id']] = w, f
            carried.append((m['name'], round(float(np.linalg.norm(w - v, axis=1).max()), 1)))
    print('  carried with the surface, mm at most:', ', '.join('%s %.1f' % c for c in carried))
    v, f = mesh(STEM_PIA)
    w = body.carry(v)
    keep = (w[f][:, :, 1] > CUT).any(1)                             # the rest is the cord's now
    low = (w[:, 1] < CUT) & np.isin(np.arange(len(w)), f[keep])
    w[low, 1] = CUT
    used, g = np.unique(f[keep], return_inverse=True)
    replace[STEM_PIA], tints[STEM_PIA] = (w[used], g.reshape(-1, 3)), tints[STEM_PIA][used]
    cord_pia = dict(id='PIA-the-spinal-cord', kind='pia', group=BP.GROUP, vOff=0, vCount=0, iOff=0, iCount=0, name='Pia mater of the spinal cord', tissue='pia')
    meta['parts'].append(cord_pia)
    replace[cord_pia['id']], tints[cord_pia['id']] = pia[:2], pia[2]

    # ---- the room there is
    g = BB.Grid((-24, BOTTOM - 4, -50), (23, -34, -4), H)
    bone = BL.filled([mesh(i) for i in SPINE], g)
    artery = BL.filled([mesh(VERTEBRAL, s) for s in (0, 1)], g)
    far = lambda m: ndi.gaussian_filter((ndi.distance_transform_edt(~m) - ndi.distance_transform_edt(m)).astype(np.float32) * H, 0.7)     # noqa: E731
    to_bone, to_artery = far(bone), far(artery)
    gap = BL.Field(np.minimum(to_bone, to_artery), g)
    choice = BL.Field(np.minimum(to_bone + 0.8, to_artery), g)                    # bone can be made to give way

    # ---- the sac
    ax = [g.lo[d] + (np.arange(g.shape[d]) + 0.5) * H for d in range(3)]
    X, Z = np.meshgrid(ax[0], ax[2], indexing='ij')
    ang = np.arange(N) * 2 * np.pi / N - np.pi
    c, lead = rim(BB.weld(*mesh(VAULT)), ang)
    sac = [PchipInterpolator(-SAC[:, 0], SAC[:, k]) for k in (1, 2, 3)]

    def wall(y):
        """How far out the middle of the dura is at a level, in each direction."""
        out = np.zeros(N)
        hw, hd, _ = [float(s(max(-y, -SAC[0, 0]))) for s in sac]
        ell = 1 / np.hypot(np.cos(ang) / hw, np.sin(ang) / hd) - THICK / 2
        for i in range(N):
            tip, up = lead[i, 0], lead[i, 3]
            slope = (up[0] - tip[0]) / max(up[1] - tip[1], 0.3)
            if y >= tip[1]:
                q = lead[i][np.argsort(lead[i][:, 1])]
                out[i] = np.interp(y, q[:, 1], q[:, 0]) + max(0, y - q[-1, 1]) * slope
            else:
                s = np.clip((tip[1] - y) / (tip[1] + 58.0), 0, 1)
                out[i] = (1 - smooth(s)) * (tip[0] + min(slope, 1.2) * (y - tip[1]) * (1 - s) ** 2) + smooth(s) * ell[i]
        return out

    heart = PchipInterpolator([30, 47, *-SAC[:, 0]], [c[1], c[1], *SAC[:, 3]])         # the z of its middle

    def bearing(y):
        """Of each point of a level: how far from the middle, and in which direction, in steps of `ang`."""
        z = Z - heart(-y)
        return np.hypot(X - c[0], z), (np.arctan2(z, X - c[0]) - ang[0]) / (2 * np.pi / N) % N + 4

    table = ndi.gaussian_filter1d(np.array([wall(y) for y in ax[1]]), 1.2, axis=0, mode='nearest')
    phi = np.empty(g.shape, np.float32)
    for j in range(g.shape[1]):
        r, where = bearing(ax[1][j])
        phi[:, j] = r - ndi.map_coordinates(np.pad(table[j], 4, mode='wrap'), [where], order=1)
    steep = np.sqrt(sum(d * d for d in np.gradient(phi, H)))
    phi /= np.clip(steep, 1, 4)
    top = ndi.map_coordinates(np.pad(lead[:, 2, 1], 4, mode='wrap'), [bearing(-40.0)[1]], order=1)       # the height up to which it runs in the edge

    # ---- the sleeves
    lines = {}
    sleeves = np.full(g.shape, 50.0, np.float32)
    grid = np.stack(np.meshgrid(*ax, indexing='ij'), -1).astype(np.float32)
    for n, (_, _, _, _, way) in LEVEL.items():
        for side in (1, -1):
            p = np.array(way, float) * [side, 1, 1] + [MID, 0, 0]
            p = settled_line(p, choice)
            inner = p[0] - 3.2 * BL.unit((p[1] - p[0])[None])[0] * [1, 0.4, 0.4]
            q = np.concatenate([inner[None], p])
            s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
            u = np.arange(0, s[-1] + 0.01, 0.25)
            line = CubicSpline(s, q)(u)
            room = ndi.gaussian_filter1d(np.minimum(gap.at(line) - FREE, SLEEVE[n] + (0.6 * bump(u - s[-1] + 0.5) if n > 1 else 0)), 3)
            room = np.maximum(room, min(LEAST, SLEEVE[n]))
            room[u < s[1]] = SLEEVE[n]
            lines[n, side] = line, room
            box = tuple(slice(max(0, int((line[:, d].min() - 6 - g.lo[d]) / H)), int((line[:, d].max() + 6 - g.lo[d]) / H)) for d in range(3))
            G = grid[box].reshape(-1, 3)
            d, i = cKDTree(line).query(G)
            # Taller than it is thick, as the foramen is, where there is room.
            tall = np.abs(G[:, 1] - line[i, 1]) / np.maximum(d, 1e-3)
            spare = np.clip((gap.at(line) - FREE) / room - 1, 0, 0.18)
            own = d - room[i] * (1 + spare[i] * tall ** 2)
            pulled = np.flatnonzero(u >= s[1])
            to_bone[box] = np.maximum(to_bone[box], np.where((n > 2) & (i >= pulled[0]), room[i] + FREE - d, -9).reshape(to_bone[box].shape))
            sleeves[box] = np.minimum(sleeves[box], own.reshape(sleeves[box].shape))
    whole = smin(phi, sleeves, 2.2)
    whole = -smin(-whole, to_bone - FREE, 0.5)                                     # and nowhere in bone
    whole = ndi.gaussian_filter(whole, 0.8)
    over = grid[..., 1] - top[:, None]

    def body_of(field, faces):
        """The space a field is less than 0 in, closed, in few triangles."""
        v, f = BL.surface(np.pad(field, 1, constant_values=5.0), type('G', (), dict(lo=g.lo - H, h=H)))
        s = pyfqmr.Simplify()
        s.setMesh(v, f)
        s.simplify_mesh(target_count=faces, aggressiveness=4, preserve_border=True, verbose=False)
        v, f, _ = s.getMesh()
        v, f = BB.weld(v.astype(float), f.astype(np.int64))
        return solid(M, v, outward(v, f))

    # Its two faces are made one by one: between voxels of this size they would run into each other.
    shell = body_of(whole, FACES // 2) - body_of(whole + THICK, FACES // 2) - body_of(-over, 6000)
    shell = shell.trim_by_plane((0, 1, 0), BOTTOM)
    for line, room in lines.values():
        t = BL.unit((line[-1] - line[-4])[None])[0]
        shell = shell - solid(M, *BB.weld(*tube(line[-3] + t * np.linspace(0, 8, 9)[:, None], 6.0 if room[-1] > 2 else 4.0, 24, 0)))
    pieces = sorted(shell.decompose(), key=lambda s: -s.volume())
    print('  dura: %.0f mm3 in one piece, and %d crumbs of %.1f mm3, left out' % (pieces[0].volume(), len(pieces) - 1, sum(s.volume() for s in pieces[1:])))
    m = pieces[0].simplify(0.01).to_mesh()
    v, f = BB.weld(np.asarray(m.vert_properties, float)[:, :3], np.asarray(m.tri_verts).astype(np.int64))
    # The narrow edge at each cut gets points of its own, so that the light turns there.
    n = BL.unit(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
    q = v[f].mean(1)
    side_ = BL.Field(whole, g).slope(q)
    lip = np.abs((n * side_).sum(1)) < 0.45
    used, at = np.unique(f[lip], return_inverse=True)
    f[lip] = at.reshape(-1, 3) + len(v)
    v = np.concatenate([v, v[used]])
    used, f = np.unique(f, return_inverse=True)
    v, f = v[used], f.reshape(-1, 3)
    print('  dura: %d points, %d triangles' % (len(v), len(f)))
    assert len(v) < 65536
    new = [dict(id='CERVICAL-DURA', kind='dura', group=DURA, name='Dura mater of the cervical spine', tissue='dura')]
    replace['CERVICAL-DURA'] = v, f

    # ---- the foramina, where they were too narrow
    tools = []
    for (n, side), (line, room) in lines.items():
        if n > 2:
            on = np.linalg.norm(line - line[0], axis=1) > 2.4
            more = np.concatenate([line[on], line[-1:] + (line[-1:] - line[-2:-1]) * [[8.0]]])
            tools.append((n, solid(M, *BB.weld(*tube(more, np.append(room[on], room[-1]) + 0.25, 24)))))
    for k, i in enumerate(SPINE[2:]):                                               # the axis is k = 0
        v, f = mesh(i)
        v, f, lost, crumbs, wall_ = BC.bored(M, v, f, [x for n, x in tools if n in (k + 2, k + 3)])
        if lost > 0.5:
            print('  %s: %.0f mm3 taken where the foramina were too narrow%s' % (P[i]['name'], lost, '; loose pieces ' + str(np.round(crumbs, 1)) if crumbs else ''))
            replace[i] = v, f

    # ---- the roots
    inside = BL.Field(whole + THICK, g)                                            # less than 0 within the dura
    tight = []
    for (n, side), (line, room) in lines.items():
        mid, length, dorsal, ventral, _ = LEVEL[n]
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        out = BL.unit((line[-1] - line[-4])[None])[0]
        back = BL.unit(np.array([[0, 0, -1.0]]) - out * -out[2])[0]                # across the sleeve, backwards
        stop = s[-3] - 0.35                                                        # both end where the dura ends
        for kind, count, girth, thread in (('dorsal', dorsal, TRUNK[n][0], THREAD[0]), ('ventral', ventral, TRUNK[n][1], THREAD[1])):
            if not count:
                continue
            way = 1 if kind == 'dorsal' else -1
            u = np.linspace(2.0, stop, 40)
            p = np.stack([np.interp(u, s, line[:, d]) for d in range(3)], 1)
            lumen = np.interp(u, s, room) - THICK
            swell = bump(u - s[-3]) if kind == 'dorsal' else 0 * u        # the ganglion
            slack = np.maximum(lumen - 0.05, 0.3)
            pair = sum(TRUNK[n]) if dorsal else TRUNK[n][1]
            fit = np.minimum(1, slack / (pair + 0.02))                             # side by side they have to fit
            r = girth * fit
            grown = np.clip(slack - TRUNK[n][1] * fit, r, GANGLION) if kind == 'dorsal' else r
            r = r + swell * (grown - r)
            other = TRUNK[n][1 if kind == 'dorsal' else 0] * fit
            if kind == 'ventral' and dorsal:                                       # it keeps clear of the ganglion
                other = other + bump(u - s[-3]) * (np.clip(slack - TRUNK[n][1] * fit, other, GANGLION) - other)
            shift = way * (other if dorsal else 0 * u)
            p = p + shift[:, None] * back
            tight.append((float((inside.at(p) + r).max()), n, side, kind))
            pieces = [tube(p, np.where(u < 3.2, r * (0.7 + 0.3 * smooth((u - 2) / 1.2)), r), 12)]
            # The rootlets: from the cord, about it, to the mouth of the sleeve.
            gate = p[4]
            _, a1, _ = body.polar(gate[None])
            for k in range(count):
                q = (k + 0.5) / count - 0.5
                y0 = mid - q * length
                a0 = -np.pi / 2 + side * 0.92 if kind == 'dorsal' else np.pi / 2 - side * 0.62
                w = np.linspace(0, 1, 13)
                turn = (a1[0] - a0 + np.pi) % (2 * np.pi) - np.pi
                an = a0 + turn * smooth(w) ** 0.9
                yy = y0 + (gate[1] - q * 1.2 - y0) * (0.35 * w + 0.65 * w * w)
                on = body.at(an, yy, 0.0)
                cc = body.middle(yy)
                goal = np.hypot(gate[0] - cc[-1, 0], gate[2] - cc[-1, 1])
                rr = np.hypot(on[:, 0] - cc[:, 0], on[:, 2] - cc[:, 1])
                rr = np.maximum(rr + thread + 0.1, rr + (goal - rr[-1]) * w ** 1.3)
                rr[0] -= thread + 0.5
                line_ = np.stack([cc[:, 0] + rr * np.cos(an), yy, cc[:, 1] + rr * np.sin(an)], 1)
                line_ = np.concatenate([line_[:-1], (p[4] - q * 0.8 * TRUNK[n][0 if kind == 'dorsal' else 1] * np.array([0, 1, 0]))[None], p[9][None]])
                ss = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line_, axis=0), axis=1))])
                line_ = CubicSpline(ss, line_)(np.linspace(0, ss[-1], 26))
                for _ in range(25):                                                # within the sac, and off the cord
                    in_ = np.arange(26) > 2
                    line_ -= (in_ * np.clip(inside.at(line_) + thread + 0.12, 0, 0.3))[:, None] * inside.slope(line_)
                    cc, an, rr = body.polar(line_)
                    lack = in_ * np.clip(body.out(body.now, an, line_[:, 1]) + thread + 0.02 - rr, 0, 0.3)
                    line_[:, 0] += lack * np.cos(an)
                    line_[:, 2] += lack * np.sin(an)
                    line_[1:-1] = 0.5 * line_[1:-1] + 0.25 * (line_[2:] + line_[:-2])
                tight.append((float((inside.at(line_) + thread).max()), n, side, kind))
                pieces.append(tube(line_, thread, 7))
            at = np.cumsum([0] + [len(x[0]) for x in pieces])
            v, f = np.concatenate([x[0] for x in pieces]), np.concatenate([x[1] + o for x, o in zip(pieces, at)])
            i = 'C%d-%s-%s' % (n, kind.upper(), 'L' if side > 0 else 'R')
            new.append(dict(id=i, kind='nerve', group=ROOTS, name='%s C%d %s root' % ('Left' if side > 0 else 'Right', n, kind), tissue='nerve', major=True))
            replace[i] = v, f
    print('  roots: %d parts, %d points; %.2f mm into the dura at most, C%d' % (len(new) - 1, sum(len(replace[m['id']][0]) for m in new[1:]), *max(tight)[:2]))

    meta['parts'] += [dict(m, vOff=0, vCount=0, iOff=0, iCount=0) for m in new]
    for name, after in ((DURA, 'Dura mater'), (ROOTS, 'Spinal cord')):
        meta['groups'].insert(meta['groups'].index(after) + 1, name)
        meta['defaultOff'].append(name)
    meta['defaultOff'].sort()
    meta['cord'] = 1
    for i in replace:
        if i in tints:
            assert len(tints[i]) == len(replace[i][0]), i
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        end = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = end
                end += h.write(tints[m['id']].tobytes())
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('cord: atlas %.1f MB (%.0fs)' % (end / 1e6, time.time() - t0))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
