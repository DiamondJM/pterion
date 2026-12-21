#!/usr/bin/env python3
"""Keep the vessels on the surface of the brain under the dura, and the vessels of the dura on it.

Usage:  python3 tools/build_vessels.py data      (after tools/build_brain.py)

Needs numpy. Rewrites the vessels it moves in data/atlas.bin and data/atlas.json in place and leaves
every other part as it is. Each vessel is moved once: it is marked `fitted`, and a second run passes it over.

The vessels and the dura come from different models in the dataset. The cortical arteries and veins
come through the dura in many places, by up to a few millimetres, so that pieces of them would lie
on the outside of dura that has not been opened. Every such vessel is moved in until its wall is GAP
clear of the dura's inner face. A tube moves as a whole there, and the move fades out along it, so
that it keeps its shape and its joins to its neighbours.

The meningeal arteries wandered in and out of the dura in the same way. They run between the dura and the
bone: each is laid along the dura's outer face with only its underside in it, so that all of it shows once
the bone is off. The sphenoparietal sinus, which is as thin, is laid there too. A part that is on its way
through the skull base or the orbit, away from the dura, stays as it is. The arteries of the tentorium run
in the tentorium and are left alone.

The other venous sinuses stay where they are, and so do the trunks at the base of the brain. A vein keeps
its place where it enters a sinus, and a branch where it leaves such a trunk. The dura is not the same on
the two sides, though the vessels are mirror images: one that has to move differently on the left becomes a
part of its own there.

Viewer space: X = patient left, Y = superior, Z = anterior, mm.
"""
import heapq
import json
import os
import re
import sys

import numpy as np

SAC = 'FJ3890'        # dura mater of the cranial vault
GROUPS = {'Anterior cerebral artery', 'Middle cerebral artery', 'Posterior cerebral artery',
          'Vertebrobasilar system', 'Cortical veins'}
HELD = re.compile(r'basilar artery|(carotid|vertebral) artery, intracranial|\((A1|P1|P2|M1)\)|communicating artery', re.I)
MOVES = re.compile(r'inferior cerebellar artery', re.I)   # large vessels that run on the surface
# The vessels of the dura, and what they come from: an artery that starts at the carotid keeps its root there.
DURAL = re.compile(r'meningeal|superior tympanic artery|clivus branch|sphenoparietal sinus', re.I)
ORIGIN = re.compile(r'internal carotid artery, intracranial|cavernous sinus', re.I)
SINK = 0.12           # mm of a dural artery that is in the dura's outer face
DEEP = (5.0, 9.0)     # mm under the outer face, or
FLOAT = (2.0, 5.0)    # mm above it, between which a vessel ceases to be taken as belonging on it
GAP = 0.25            # mm between a vessel's wall and the dura
REACH = 9.0           # mm: how far outside the dura a vessel is still taken to belong under it
TUBE = 2.2            # mm: what lies this close moves as far, so that a tube stays round
FADE = 4.0            # mm over which a move fades out
SINUS = 5.0           # mm from a sinus over which a vein is let through to it


def mesh(m, buf):
    v = np.frombuffer(buf, '<f4', m['vCount'] * 3, m['vOff']).reshape(-1, 3)
    f = np.frombuffer(buf, '<u2', m['iCount'], m['iOff']).reshape(-1, 3)
    return v.astype(np.float32), f.astype(np.int64)


def normals(v, f):
    n = np.zeros_like(v)
    t = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for c in range(3):
        np.add.at(n, f[:, c], t)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


def dist2(a, b):
    # (numpy's warnings about this product on a Mac are false alarms of its Accelerate library)
    return np.maximum((a * a).sum(1)[:, None] + (b * b).sum(1)[None] - 2 * a @ b.T, 0)


def inner_face(v, f, brain):
    """Points of the dura's inner face, and the way into the head at each: where brain lies in front of the
    face and not behind it, 2 to 12 mm off."""
    n = normals(v, f)
    lo = np.minimum(brain.min(0), v.min(0)) - 20
    occ = np.zeros(((np.maximum(brain.max(0), v.max(0)) + 20 - lo) // 2 + 2).astype(int), bool)
    c = ((brain - lo) // 2).astype(int)
    for d in np.ndindex(3, 3, 3):
        occ[tuple((c + np.array(d) - 1).T)] = True
    seen = lambda p: occ[tuple(((p - lo) // 2).astype(int).T)]
    steps = np.arange(2, 12.1, 1.25)
    front = sum(seen(v + d * n).astype(int) for d in steps)
    back = sum(seen(v - d * n).astype(int) for d in steps)
    ok = (front >= 3) & (front > back + 1)
    tri = f[ok[f].all(1)]
    # Between the points too: a triangle here is 2 to 3 mm across.
    return (np.concatenate([v[ok]] + [v[tri].mean(1)] + [(v[tri[:, a]] + v[tri[:, b]]) / 2 for a, b in ((0, 1), (1, 2), (2, 0))]),
            np.concatenate([n[ok]] + [n[tri].mean(1)] + [(n[tri[:, a]] + n[tri[:, b]]) / 2 for a, b in ((0, 1), (1, 2), (2, 0))]))


def under(v, face, into):
    """How far inside the dura's inner face each point lies (negative: outside), and the way in."""
    depth, way = np.full(len(v), 99, np.float32), np.zeros_like(v)
    for s in range(0, len(v), 1000):
        q = v[s:s + 1000]
        d2 = dist2(q, face)
        k = np.argpartition(d2, 6, 1)[:, :6]
        near = np.take_along_axis(d2, k, 1)
        w = 1 / (near + 0.2)
        n = (into[k] * w[..., None]).sum(1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        off = ((q[:, None] - face[k]) * n[:, None]).sum(2)
        d = (off * w).sum(1) / w.sum(1)
        ok = near.min(1) < REACH ** 2
        depth[s:s + 1000][ok] = d[ok]
        way[s:s + 1000] = n
    return depth, way


def facing(q, tri):
    """How far each point lies on the inner side of the nearest of these triangles (negative: on the outer
    side), measured to the triangle itself. The triangles are wound to face the brain."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    ab, ac = b - a, c - a
    n = np.cross(ab, ac)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    mid, out = tri.mean(1), np.empty(len(q))
    dot = lambda x, y: (x * y).sum(-1)
    for s in range(0, len(q), 500):
        p = q[s:s + 500]
        k = np.argpartition(dist2(p, mid), 24, 1)[:, :24]
        P, A = p[:, None], a[k]
        # Nearest on the face if the point is over it, else on one of the edges.
        ap, u, w = P - A, ab[k], ac[k]
        uu, uw, ww, pu, pw = dot(u, u), dot(u, w), dot(w, w), dot(ap, u), dot(ap, w)
        det = np.maximum(uu * ww - uw * uw, 1e-12)
        x, y = (ww * pu - uw * pw) / det, (uu * pw - uw * pu) / det
        near_ = np.where(((x >= 0) & (y >= 0) & (x + y <= 1))[..., None], A + x[..., None] * u + y[..., None] * w, np.inf)
        best = np.linalg.norm(P - near_, axis=2)
        best = np.where(np.isnan(best), np.inf, best)
        for o, e in ((A, u), (A, w), (b[k], c[k] - b[k])):
            t = np.clip(dot(P - o, e) / np.maximum(dot(e, e), 1e-12), 0, 1)
            best = np.minimum(best, np.linalg.norm(P - o - t[..., None] * e, axis=2))
        # Of triangles that are as near (at a shared edge), the one that faces the point most squarely.
        side = dot(P - A, n[k])
        i = np.where(best <= best.min(1, keepdims=True) + 1e-4, np.abs(side), -1).argmax(1)
        j = np.arange(len(p))
        out[s:s + 500] = best[j, i] * np.sign(side[j, i])
    return out


def tuck(v, face, into, sinus):
    """The points of all the vessels of one side, moved in where they have to be."""
    out = v.copy()
    let = np.concatenate([np.sqrt(dist2(v[s:s + 2000], sinus).min(1)) for s in range(0, len(v), 2000)])
    let = np.clip((let - 1) / SINUS, 0, 1)
    for _ in range(4):
        depth, way = under(out, face, into)
        need = np.where(depth < GAP, GAP - depth, 0) * (let > 0)
        bad = need > 0.02
        if not bad.any():
            break
        src, amount, dirs = out[bad], need[bad], way[bad]
        for s in range(0, len(v), 1000):
            d = np.sqrt(dist2(out[s:s + 1000], src))
            fade = np.clip(1 - (d - TUBE) / FADE, 0, 1)
            pull = amount * fade * fade * (3 - 2 * fade)
            k = pull.argmax(1)
            step = pull[np.arange(len(k)), k]
            w = pull ** 4 + 1e-12
            to = (w @ dirs) / w.sum(1, keepdims=True)
            to /= np.maximum(np.linalg.norm(to, axis=1, keepdims=True), 1e-9)
            v_ = out[s:s + 1000] + to * (step * let[s:s + 1000])[:, None]
            out[s:s + 1000] = v_
    return out


def rings(v, f):
    """The tube in slices about a millimetre long, counted along it: which slice each point is in, from 0."""
    key, at = np.unique(np.round(v, 3), axis=0, return_inverse=True)
    at = at.reshape(-1)
    n = len(key)
    e = np.unique(np.sort(np.concatenate([at[f[:, [0, 1]]], at[f[:, [1, 2]]], at[f[:, [2, 0]]]]), 1), axis=0)
    e = e[e[:, 0] != e[:, 1]]
    beside = [[] for _ in range(n)]
    for (a, b), w in zip(e, np.linalg.norm(key[e[:, 0]] - key[e[:, 1]], axis=1)):
        beside[a].append((b, w))
        beside[b].append((a, w))

    def spread(start):
        d = np.full(n, np.inf)
        d[start] = 0
        heap = [(0.0, start)]
        while heap:
            x, a = heapq.heappop(heap)
            if x > d[a]:
                continue
            for b, w in beside[a]:
                if x + w < d[b]:
                    d[b] = x + w
                    heapq.heappush(heap, (x + w, b))
        return d

    along = np.full(n, np.inf)
    while np.isinf(along).any():     # from one end of each piece of the mesh
        d = spread(int(np.nonzero(np.isinf(along))[0][0]))
        end = int(np.where(np.isinf(d), -1, d).argmax())
        d = spread(end)
        along = np.where(np.isinf(d), along, d)
    band = (along // 1.1).astype(int)
    own, count = np.full(n, -1), 0
    for a in range(n):
        if own[a] >= 0:
            continue
        own[a], todo = count, [a]
        while todo:
            for b, _ in beside[todo.pop()]:
                if own[b] < 0 and band[b] == band[a]:
                    own[b] = count
                    todo.append(b)
        count += 1
    return own[at], count


def lay(v, tubes, face, into, tri, origin):
    """The points of the dural vessels of one side, laid on the dura's outer face: a slice of the tube at a
    time, each moved as one, so that it stays round. `tubes` are the triangles of each vessel, and how many
    points it has. face and into: points of the outer face, and the way into the head there; tri: its triangles."""
    own, total, at = np.empty(len(v), int), 0, 0
    for f, n in tubes:
        o, c = rings(v[at:at + n], f)
        own[at:at + n] = o + total
        total, at = total + c, at + n
    size = np.bincount(own, minlength=total)
    mean = lambda x: np.stack([np.bincount(own, x[:, k], total) for k in range(3)], 1) / size[:, None]
    middle = mean(v.astype(np.float64))
    apart = np.sqrt(np.maximum(((middle[:, None] - middle[None]) ** 2).sum(2), 0))
    smooth = np.exp(-(apart / 1.8) ** 2 / 2)
    # A point takes its move from the slices either side of where it is along the tube.
    lengthwise = np.zeros((total, 3))
    for i in range(total):
        k = np.argsort(apart[i])[:7]
        k = k[apart[i][k] < 4]
        if len(k) > 2:
            lengthwise[i] = np.linalg.svd(middle[k] - middle[k].mean(0), full_matrices=False)[2][0]
    t = lengthwise[own]
    along = middle[own] + t * ((v - middle[own]) * t).sum(1, keepdims=True)
    share = np.concatenate([np.exp(-dist2(along[s:s + 1000], middle) / (2 * 1.0 ** 2)) for s in range(0, len(v), 1000)])
    share /= share.sum(1, keepdims=True)

    let = np.clip((np.sqrt(dist2(middle, origin.astype(np.float64)).min(1)) - 1) / FADE, 0, 1)
    out, on = v.astype(np.float64), None
    for _ in range(10):
        depth, way = under(out.astype(np.float32), face, into)
        off = np.zeros(total, bool)
        off[own[depth > 90]] = True
        lowest = np.full(total, -99.0)
        np.maximum.at(lowest, own, facing(out, tri))
        shift = lowest - SINK                    # how far out the slice has to go
        if on is None:   # what belongs on the dura is settled by where it was to begin with
            on = np.clip(np.where(shift > 0, (DEEP[1] - shift) / (DEEP[1] - DEEP[0]), (FLOAT[1] + shift) / (FLOAT[1] - FLOAT[0])), 0, 1)
            on[off] = 0
        shift = np.where(off, 0, shift) * on * let
        dirs = smooth @ (mean(way) * ~off[:, None])
        dirs /= np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-9)
        go = (smooth @ shift) / smooth.sum(1)
        out -= share @ (dirs * go[:, None])
        if np.abs(go).max() < 0.03:
            break
    return out.astype(np.float32)


def main(data):
    np.seterr(all='ignore')
    meta = json.load(open(os.path.join(data, 'atlas.json')))
    buf = open(os.path.join(data, 'atlas.bin'), 'rb').read()
    parts = meta['parts']
    if any('tint' in m for m in parts):
        sys.exit('This atlas has been through build_layers.py already: start again from build_data.py.')
    brain = np.concatenate([mesh(m, buf)[0] for m in parts if m['kind'] == 'brain' and m['group'] != 'Spinal cord'])
    face, into = inner_face(*mesh(next(m for m in parts if m['id'] == SAC), buf), brain)
    flip = np.array([-1, 1, 1], np.float32)
    # What the vessels hang on: the sinuses, and the trunks at the base of the brain. They stay, and so do the vessels' roots on them.
    sinus = np.concatenate([mesh(m, buf)[0] * s for m in parts if m['group'] == 'Dural venous sinuses' or (m.get('major') and HELD.search(m['name']))
                            for s in ([1, flip] if m.get('mirrorName') else [1])])
    sac_v, sac_f = mesh(next(m for m in parts if m['id'] == SAC), buf)
    outer, inward = inner_face(sac_v, sac_f[:, [0, 2, 1]], brain)   # the other way round: brain behind the face
    among = {tuple(p) for p in np.round(outer, 4)}
    is_outer = np.array([tuple(p) in among for p in np.round(sac_v, 4)])
    skin = sac_v[sac_f[:, [0, 2, 1]][is_outer[sac_f].all(1)]].astype(np.float64)
    origin = np.concatenate([mesh(m, buf)[0] * s for m in parts if ORIGIN.search(m['name']) for s in ([1, flip] if m.get('mirrorName') else [1])])
    print('dura: %d points of the inner face, %d of the outer' % (len(face), len(outer)))

    chosen = [m for m in parts if m['group'] in GROUPS and (not m.get('major') or MOVES.search(m['name'])) and not m.get('fitted')]
    moved = {}     # id -> what the vertices become, for the part itself and for its mirror image
    for side in (1, -1):
        mine = [m for m in chosen if side > 0 or m.get('mirrorName')]
        for which, how in ((mine, lambda v, tubes: tuck(v, face, into, sinus)),
                           ([m for m in parts if m['kind'] in ('artery', 'vein') and DURAL.search(m['name']) and not m.get('fitted') and (side > 0 or m.get('mirrorName'))],
                            lambda v, tubes: lay(v, tubes, outer, inward, skin, origin))):
            before = [mesh(m, buf)[0] * (flip if side < 0 else 1) for m in which]
            if not before:
                continue
            after = how(np.concatenate(before), [(mesh(m, buf)[1], m['vCount']) for m in which])
            at = 0
            for m, v in zip(which, before):
                moved.setdefault(m['id'], {})[side] = (v, after[at:at + len(v)])
                at += len(v)

    out, blob, n, worst, split = [], bytearray(), 0, 0.0, 0

    def put(m, v, f):
        nonlocal blob
        while len(blob) % 4:
            blob.append(0)
        m['vOff'], m['vCount'] = len(blob), len(v)
        blob += np.asarray(v, '<f4').tobytes()
        m['iOff'], m['iCount'] = len(blob), f.size
        blob += np.asarray(f, '<u2').tobytes()
        out.append(m)

    for m in parts:
        v, f = mesh(m, buf)
        here = moved.get(m['id'], {})
        if here:
            m['fitted'] = 1
        off = {s: np.linalg.norm(b - a, axis=1).max() for s, (a, b) in here.items()}
        if not off or not any(d > 0.05 for d in off.values()):
            put(m, v, f)
            continue
        n += 1
        worst = max(worst, *off.values())
        right = here[1][1]
        if m.get('mirrorName'):
            left = here[-1][1]
            if np.linalg.norm(left * flip - right, axis=1).max() > 0.05:
                split += 1
                other = {k: x for k, x in m.items() if k != 'mirrorName'}
                other['id'], other['name'] = m['id'] + '-L', m.pop('mirrorName')
                put(m, right, f)
                put(other, left, f[:, [0, 2, 1]])
                continue
        put(m, right, f)
    meta['parts'] = out
    with open(os.path.join(data, 'atlas.bin'), 'wb') as f:
        f.write(blob)
    with open(os.path.join(data, 'atlas.json'), 'w') as f:
        json.dump(meta, f, separators=(',', ':'))
    print('%d vessels moved, by up to %.1f mm; %d of them differ on the left. %d parts, %.1f MB' % (n, worst, split, len(out), len(blob) / 1e6))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
