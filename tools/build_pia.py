#!/usr/bin/env python3
"""Lay the pia mater on the brain.

Usage:  python3 tools/build_pia.py data      (last, after tools/build_layers.py)

Needs numpy and pyfqmr. Adds the pia to data/atlas.bin and data/atlas.json, or puts it there anew.

The dataset has no pia. It holds to the brain everywhere and goes down into every sulcus, so it can be worked out
from the finished brain. A face of the brain has pia on it if

-   there is open space on its other side: the convexity, open sulci, fissures and cisterns, and the velum
    interpositum over the third ventricle; or
-   another gyrus is: a sulcus this model has closed, where the pia of both lies face to face.

What borders a ventricle has ependyma, not pia. Pockets of space closed inside the brain are left out. The sheet is
thinned, then given a thickness, THICK, so that it has two sides for the tools to meet. On an open face it lies on
the brain, in a fold it lies half on either side. `tint`, a byte to each point, is 255 on a face that looks at brain
and 0 on one that looks out at the cisterns.

It is not a layer to look at. The viewer draws only the faces that look at brain, pale red, where that brain has been
taken. From outside the pia is the surface of the cortex itself: `tint` on each part of the brain is 255 at a point
with pia on it and open space outside, 128 where the pia is in a fold, and 0 where there is none.
"""
import json
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402

THICK = 0.3          # mm
OFF = 0.05           # mm between it and the brain
KEEP = 0.4           # share of the triangles kept
LEAST = 60.0         # mm2: a sheet smaller than this lines a pocket
LOBES = ('Frontal lobe', 'Parietal lobe', 'Temporal lobe', 'Occipital lobe', 'Limbic lobe and insula')
GROUP = 'Pia mater'


def region(name, group):
    if group in LOBES:
        side = name.split()[0].lower()
        return '%s %s' % (side, {'Limbic lobe and insula': 'limbic lobe and insula'}.get(group, group.lower()))
    if group == 'Cerebellum':
        return '%s cerebellar hemisphere' % name.split()[0].lower()
    return 'the brainstem' if group == 'Brainstem' else 'the corpus callosum and diencephalon'


def keys(v):
    q = np.round(v / 2e-3).astype(np.int64) + 2 ** 20
    return (q[:, 0] * 2 ** 21 + q[:, 1]) * 2 ** 21 + q[:, 2]


def sheets(v, f):
    """Which connected sheet each triangle is in."""
    own = np.arange(len(v))
    while True:
        low = own[f].min(1)
        new = own.copy()
        for c in range(3):
            np.minimum.at(new, f[:, c], low)
        new = new[new]
        if (new == own).all():
            return own[f[:, 0]]
        own = new


def shell(v, f, lo, hi, outside):
    """A sheet given a thickness: both faces, and a wall round every free edge; and which points look at brain."""
    n = np.zeros_like(v)
    t = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for c in range(3):
        np.add.at(n, f[:, c], t)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    k = np.sort(e, 1)
    _, inv, cnt = np.unique(k[:, 0] * len(v) + k[:, 1], return_inverse=True, return_counts=True)
    rim = e[cnt[inv] == 1]
    a, b, m = rim[:, 0], rim[:, 1], len(v)
    wall = np.concatenate([np.stack([b, a, a + m], 1), np.stack([b, a + m, b + m], 1)])
    # the outer face is the second copy; the walls are wound so that the shell faces outward everywhere
    return np.concatenate([v + n * lo, v + n * hi]), np.concatenate([f[:, ::-1], f + m, wall[:, ::-1]]), \
        np.repeat(np.array([255, 0 if outside else 255], np.uint8), m)


def main(data):
    t0 = time.time()
    meta, buf = BB.read_atlas(data)
    meta['parts'] = [m for m in meta['parts'] if m['kind'] != 'pia']
    parts = [m for m in meta['parts'] if m['kind'] in ('brain', 'ventricle') and BB.classify(m['name'], m['kind'])]
    V, F, K, own, at = [], [], [], [], 0
    for i, m in enumerate(parts):
        v, f = BB.atlas_mesh(m, buf)
        V.append(v)
        F.append(f + at)
        K.append(np.sort(keys(v)[f], 1))
        own.append(np.full(len(f), i))
        at += len(v)
    V, F, K, own = (np.concatenate(x) for x in (V, F, K, own))
    # The same face belongs to the parts on both sides of it.
    order = np.lexsort(K.T[::-1])
    same = (K[order][1:] == K[order][:-1]).all(1)
    other = np.full(len(F), -1)
    other[order[1:][same]] = own[order[:-1][same]]
    other[order[:-1][same]] = own[order[1:][same]]
    gyrus = np.array([m['kind'] == 'brain' and m['group'] in LOBES and BB.classify(m['name'], m['kind']) == 'C' for m in parts])
    brain = np.array([m['kind'] == 'brain' for m in parts])
    open_ = (other < 0) & brain[own]
    fold = (other > own) & gyrus[own] & gyrus[other]
    where = np.array([region(m['name'], m['group']) if m['kind'] == 'brain' else '' for m in parts])
    out, inner, area = {}, {}, 0.0
    clad = np.zeros(len(F), np.uint8)  # faces of the brain with pia on them: 2 in the open, 1 in a fold
    for name in sorted(set(where) - {''}):
        got = []
        for pick, lo, hi in ((open_, OFF, OFF + THICK), (fold, -THICK / 2, THICK / 2)):
            face = np.flatnonzero(pick & (where[own] == name))
            f = F[face]
            if not len(f):
                continue
            _, first, inv = np.unique(keys(V[f.ravel()]), return_index=True, return_inverse=True)
            v, f = V[f.ravel()][first], inv.reshape(-1, 3)
            sound = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
            f, face = f[sound], face[sound]
            s = sheets(v, f)
            size = np.bincount(s, np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2, len(v))
            f, face = f[size[s] > LEAST], face[size[s] > LEAST]
            clad[face] = 2 if pick is open_ else 1
            if not len(f):
                continue
            area += size[size > LEAST].sum() * (1 if pick is open_ else 2)
            v, f = BB.thin(v, f, KEEP)
            got.append(shell(v, f, lo, hi, pick is open_))
        if got:
            n = np.cumsum([0] + [len(g[0]) for g in got])
            out[name] = np.concatenate([g[0] for g in got]), np.concatenate([g[1] + k for g, k in zip(got, n)])
            inner[name] = np.concatenate([g[2] for g in got])
            assert len(out[name][0]) < 65536, name
    twin = (clad == 1) & (other >= 0)  # the same face as the gyrus across the fold has it
    folded = np.unique(np.concatenate([keys(V[F[twin].ravel()]), np.zeros(0, np.int64)]))
    some, every = np.zeros(len(V), bool), np.ones(len(V), bool)
    some[F[clad > 0].ravel()] = True
    every[F[clad < 2].ravel()] = False
    some |= np.isin(keys(V), folded) & np.repeat(gyrus, [m['vCount'] for m in parts])
    skin = np.where(some & every, 255, np.where(some, 128, 0)).astype(np.uint8)
    replace = {}
    for name, mesh in out.items():
        i = 'PIA-' + re.sub('[^a-z]+', '-', name)
        meta['parts'].append(dict(id=i, kind='pia', group=GROUP, vOff=0, vCount=0, iOff=0, iCount=0, name='Pia mater of ' + name, tissue='pia'))
        replace[i] = mesh
    if GROUP not in meta['groups']:
        meta['groups'].insert(meta['groups'].index('Dura mater') + 1, GROUP)
    # write_atlas moves the parts' bytes about: the band over the sinuses (`tint`) has to go with them
    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    tints.update(('PIA-' + re.sub('[^a-z]+', '-', name), t.tobytes()) for name, t in inner.items())
    at = 0
    for m in parts:
        if m['kind'] == 'brain':
            tints[m['id']] = skin[at:at + m['vCount']].tobytes()
        at += m['vCount']
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = at
                at += h.write(tints[m['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('pia: %d parts, %.0f cm2, %d points, %d triangles; atlas %.1f MB (%.0fs)' % (
        len(out), area / 100, sum(len(v) for v, _ in out.values()), sum(len(f) for _, f in out.values()), at / 1e6, time.time() - t0))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
