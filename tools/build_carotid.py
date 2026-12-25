#!/usr/bin/env python3
"""Bore the carotid canals and lead the internal carotid arteries through them.

Usage:  python3 tools/build_carotid.py [atlas folder]     (after tools/build_optic.py; once per atlas)

The dataset's internal carotid went up medial to the petrous bone and into the skull through the gap between that bone and
the clivus, as if by the foramen lacerum. Of the carotid canal there was only a pit in the underside of each petrous bone,
at the right place, which ended blind. In life the artery enters there, in front of the jugular foramen, climbs, turns
forward and medially in front of and below the cochlea, and leaves at the apex of the petrous bone. It passes over the
foramen lacerum, not through it, and goes on into the cavernous sinus.

COURSE is the middle of the canal on thin CT. Six heads were laid on this skull and bent to fit it: skulls A0031 to A0035 of
MUG500+ (0.75 mm; doi 10.6084/m9.figshare.9616319) and a head CT of 0.625 mm slices ("CT Dataset of a Human Head",
doi 10.5281/zenodo.3374839), both CC BY 4.0. On ten of their twelve sides the canal could be followed from its opening to the
apex; in the other two its wall is lost among air cells. The course is the mean of the ten, right and left together, which
lie some 2 mm about it; at its lower end it is led into this skull's own pit, 2 mm further back. No data of theirs is in here.

The canal is 5.2 mm wide (the ten: 4.1 to 5.7, median 4.8; the artery in it 5.8 in men and 5.3 in women on 100 CTs,
Gibelli et al., World Neurosurg 2019;121:e419, doi 10.1016/j.wneu.2018.09.125). The dataset's artery is thin, 3 mm all the
way. In the canal it is made 4 mm, and it narrows to what it was on both sides of it.

The artery is then drawn anew from end to end as one round tube: along COURSE between NECK and JOIN, and above and below along the
middle of the dataset's own, evened out. Welding a new stretch into the old, faceted artery left a step at each end of it.
It is still two parts, of the neck and of the head. They meet at the opening of the canal in one ring, which both have.

Needs numpy, scipy and manifold3d.
"""
import json
import os
import sys

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import courses  # noqa: E402

HEAD, CERVICAL = 'FJ4993-head', 'FJ4993-neck'      # of the right side; the left is their mirror image
BONES = {'FJ6478': (1,), 'FJ6391': (-1,), 'FJ6485': (1, -1), 'FJ6411': (1, -1)}     # temporal, sphenoid, occipital: sides to bore
# mm, viewer space, right side: from the neck up
COURSE = np.array([(-28.5, -62, 4.2), (-28.9, -56, 4.5), (-29.4, -51, 4.2), (-29.5, -46, 3.6), (-29.7, -40, 2.4), (-30.0, -35.5, 1.1), (-30.2, -32, 0.6), (-30.6, -29, 2.0), (-30.1, -26.4, 3.5),
                   (-28.6, -24.5, 4.8), (-25.9, -23.5, 6.4), (-22.5, -23.2, 8.0), (-19.0, -22.6, 9.3), (-16.2, -21.2, 10.2), (-14.3, -19.3, 10.9)])
JOIN, NECK = -17.0, -72.0            # viewer Y: from here up, and from here down, the artery keeps the dataset's course
OPENING = -32.5                      # viewer Y of the external opening, where the neck's part of the artery ends
APEX = -17.5                         # viewer X at which the canal is left
CANAL, ARTERY = 2.6, 2.0             # mm: radii
ROOM = 0.3                           # mm round the artery where it is out of the canal
FINE = 0.05                          # mm between the points at which its course is worked out
STEP, SIDES = 0.5, 16                # mm between the rings of the tube, and points to a ring
EVEN, GIRTH = 1.0, 5.0               # mm: how far its course, and its radius, are evened out


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def length(p):
    return np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])


def upward(part, v, f):
    """The middle of one of the artery's two parts and its radius, from below. Neither has a branch: those are parts of their own."""
    t = courses.Tube(part, part['name'], v, f)
    c, r = t.c[t.chains[0]], t.r[t.chains[0]]
    way = 1 if (c[0, 1] < c[-1, 1]) else -1
    c, r = c[::way], r[::way]
    s = length(c)
    sound = (s > r.max()) & (s < s[-1] - r.max())        # the radius is no measure at its closed ends
    return c, np.interp(s, s[sound], r[sound])


def evened(x, wide):
    """A line's points, or its radii, evened out over so many mm, its ends where they were."""
    n = int(3 * wide / FINE)
    k = np.exp(-0.5 * (np.arange(-n, n + 1) * FINE / wide) ** 2)
    return np.convolve(np.pad(x, n, mode='reflect', reflect_type='odd'), k / k.sum(), 'valid')


def line(low, high):
    """The whole artery and its radii, from the neck up."""
    (a, ra), (b, rb) = low, high
    i, j = np.flatnonzero(a[:, 1] > NECK)[0], np.flatnonzero(b[:, 1] > JOIN)[0]
    p = np.concatenate([a[:i], COURSE, b[j:]])
    u = length(p)
    grid = np.arange(0, u[-1], FINE)
    fine = np.stack([evened(x, EVEN) for x in CubicSpline(u, p)(grid).T], 1)
    r = evened(np.interp(grid, np.concatenate([u[:i], u[i + len(COURSE):]]), np.concatenate([ra[:i], rb[j:]])), GIRTH)
    s = length(fine)
    u = np.linspace(0, s[-1], int(round(s[-1] / STEP)) + 1)
    door = u[np.searchsorted(u, s[np.flatnonzero(fine[:, 1] > OPENING)[0]])]
    u = np.sort(np.append(u, [door - 0.1, door + 0.1]))              # close to the ring that the two parts share, so that both turn the light alike there
    p, r = np.stack([np.interp(u, s, fine[:, d]) for d in range(3)], 1), np.interp(u, s, r)
    wide = smooth((p[:, 1] + 62) / 24)                                # by the opening it is as wide as in the canal,
    out = np.flatnonzero(p[:, 0] > APEX - 2)[0]                       # and from the apex on it narrows
    end = np.linalg.norm(p - b[j], axis=1).argmin()
    wide[out:] = 1 - smooth((u[out:] - u[out]) / (u[end] - u[out]))
    r = r + wide * (ARTERY - r)
    tip = np.minimum(u, u[-1] - u)                                    # round at its ends
    return p, np.where(tip < r, np.sqrt(np.maximum(r * r - (r - tip) ** 2, 0.04)), r)


def solid(M, v, f):
    s = M.Manifold(M.Mesh(np.asarray(v, np.float32), np.asarray(f, np.uint32)))
    assert s.status() == M.Error.NoError and s.volume() > 0, s.status()
    return s


def rings(p, r):
    """The points of a round tube along a line, SIDES to a ring."""
    way = np.gradient(p, length(p), axis=0)
    x = courses.frames(way / np.linalg.norm(way, axis=1, keepdims=True))
    a = np.arange(SIDES) * 2 * np.pi / SIDES
    return p[:, None] + r[:, None, None] * (np.cos(a)[None, :, None] * x[:, None, 0] + np.sin(a)[None, :, None] * x[:, None, 1])


def tube(ring, own=True):
    """A closed tube through these rings. Its flat ends have points of their own, unless told not to, so that the light on
    its side runs on into a tube that goes on from the same ring. For that too the squares next to its ends are cut in four about
    their middles: cut in two, they turn the light at the last ring to one side."""
    n, k = len(ring), np.arange(SIDES)
    a, b = np.arange(1, n - 2)[:, None] * SIDES + k, np.arange(1, n - 2)[:, None] * SIDES + (k + 1) % SIDES
    f = [np.stack([a, b, b + SIDES], -1).reshape(-1, 3), np.stack([a, b + SIDES, a + SIDES], -1).reshape(-1, 3)]
    v = [ring.reshape(-1, 3)]
    at = n * SIDES
    for i in (0, n - 2):
        a, b, m = i * SIDES + k, i * SIDES + np.roll(k, -1), at + k
        f += [np.stack(q, 1) for q in ((a, b, m), (b, b + SIDES, m), (b + SIDES, a + SIDES, m), (a + SIDES, a, m))]
        v.append(np.stack([v[0][j] for j in (a, b, a + SIDES, b + SIDES)]).mean(0))
        at += SIDES
    for i, way in ((0, 1), (n - 1, -1)):
        rim = i * SIDES + k
        if own:
            v.append(ring[i])
            rim = at + k
            at += SIDES
        v.append(ring[i].mean(0)[None])
        f.append(np.stack([np.full(SIDES, at), np.roll(rim, -1), rim], 1) if way > 0 else np.stack([np.full(SIDES, at), rim, np.roll(rim, -1)], 1))
        at += 1
    return np.concatenate(v), np.concatenate(f)


def bored(M, v, f, tools):
    """The bone less the tools. What is not cut keeps its points as they are, doubled ones along an edge too, and the new
    wall gets points of its own, so that the light turns at its rim."""
    w, t = BB.weld(v, f)
    corner = cKDTree(w).query(v)[1][f]                 # the same triangles over the welded points
    keep = np.flatnonzero((corner[:, 0] != corner[:, 1]) & (corner[:, 1] != corner[:, 2]) & (corner[:, 0] != corner[:, 2]))
    mine = M.Manifold.reserve_ids(1)
    bone = M.Manifold(M.Mesh(w.astype(np.float32), corner[keep].astype(np.uint32), face_id=np.arange(len(keep), dtype=np.uint32),
                             run_original_id=np.array([mine], np.uint32), run_index=np.array([0, 3 * len(keep)], np.uint32)))
    assert bone.status() == M.Error.NoError, bone.status()
    left = bone
    for tool in tools:
        left = left - tool
    crumbs = sorted(left.decompose(), key=lambda s: -s.volume())
    out = left.to_mesh()
    p, q = np.asarray(out.vert_properties)[:, :3].astype(float), np.asarray(out.tri_verts).astype(np.int64)
    own = np.zeros(len(q), bool)
    runs = list(out.run_index)
    for k, i in enumerate(out.run_original_id):
        own[runs[k] // 3:runs[k + 1] // 3] = i == mine
    was = np.asarray(out.face_id)
    index = np.full(q.shape, -1)
    tri = np.flatnonzero(own)
    src = f[keep[was[tri]]]
    for k in range(3):
        d = np.linalg.norm(v[src] - p[q[tri, k]][:, None], axis=2)
        hit = d.min(1) < 2e-4
        index[tri[hit], k] = src[np.arange(len(tri)), d.argmin(1)][hit]
    new = index < 0
    key = q * 2 + ~own[:, None]
    ids, at = np.unique(key[new], return_inverse=True)
    index[new] = len(v) + at
    every = np.concatenate([v, p[ids // 2]])
    used, index = np.unique(index, return_inverse=True)
    index = index.reshape(-1, 3)
    return every[used], index, bone.volume() - left.volume(), [s.volume() for s in crumbs[1:]], int((~own).sum())


def main(data):
    import manifold3d as M
    meta, buf = BB.read_atlas(data)
    if not meta.get('optic'):
        sys.exit('Run tools/build_optic.py first.')
    if meta.get('carotid'):
        sys.exit('The carotid canals are bored already.')
    P = {m['id']: m for m in meta['parts']}
    mesh = {i: BB.weld(*BB.atlas_mesh(P[i], buf)) for i in (HEAD, CERVICAL)}
    low, high = upward(P[CERVICAL], *mesh[CERVICAL]), upward(P[HEAD], *mesh[HEAD])
    p, r = line(low, high)
    s = length(p)
    door = np.diff(s).argmin()
    door += np.diff(s)[door + 1] < 0.2                                # the ring between the two close ones
    inside = (p[:, 0] < APEX) & (np.arange(len(p)) >= door)
    print('  the canal: %.0f mm from its opening to the apex' % np.ptp(s[inside]))

    # ---- the artery
    ring = rings(p, r)
    replace = {CERVICAL: tube(ring[:door + 1]), HEAD: tube(ring[door:])}
    for i in (CERVICAL, HEAD):
        solid(M, *BB.weld(*replace[i]))
        print('  %s: %d points' % (P[i]['name'], len(replace[i][0])))

    # ---- its canal: round the course as far as the apex, then only as much room as the artery needs
    a = np.flatnonzero(p[:, 1] > -33.5)[0]
    b = np.linalg.norm(p - high[0][np.flatnonzero(high[0][:, 1] > JOIN)[0]], axis=1).argmin()
    out = smooth((p[:, 0] - APEX) / 2.5)
    hole = tube(rings(p[a:b], ((1 - out) * CANAL + out * (r + ROOM))[a:b]), own=False)
    tool = {1: solid(M, *hole), -1: solid(M, hole[0] * [-1, 1, 1], hole[1][:, ::-1])}
    for i, sides in BONES.items():
        v, f = BB.atlas_mesh(P[i], buf)
        v, f, lost, crumbs, wall = bored(M, v, f, [tool[x] for x in sides])
        print('  %s: %.0f mm3 bored, %d triangles of wall, %d points%s' % (
            P[i]['name'], lost, wall, len(v), '; loose pieces ' + str(np.round(crumbs, 1)) if crumbs else ''))
        if wall:
            assert len(v) < 65536
            replace[i] = v, f

    meta['carotid'] = 1
    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    assert not set(tints) & set(replace)
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        end = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = end
                end += h.write(tints[m['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('carotid canals: atlas %.1f MB' % (end / 1e6))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
