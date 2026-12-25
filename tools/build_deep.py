#!/usr/bin/env python3
"""Move the deep structures of the brain to where MRI of real people has them.

Usage:  python3 tools/build_deep.py data      (after tools/build_data.py, before tools/build_brain.py)

Needs numpy. In BodyParts3D the thalamus and the lateral ventricles lie 5 to 7 mm lower than they should
against the cortex, putamen and brainstem, the caudate is 1.7 times too large, and the hippocampus is half its
size. tools/scan_fit.py measured this on ten T1-weighted scans, and worked out one smooth movement of the
space the brain is in that puts it right. It is nothing at the skull, the dura, the circle of Willis, the nerves
at the base, the brainstem, the cerebellum and the outside of the brain, and it is the same on both sides, so
that a mirrored vessel stays the mirror image of its fellow.

Everything in that space is moved alike: the choroid plexus, the deep veins, the perforating arteries, the falx.
So what lay against what still does. This script moves the parts in data/; build_brain.py, which starts from the
source meshes, moves those through `moved` too. It runs once on a fresh atlas.

Viewer space: X = patient left, Y = superior, Z = anterior, mm.
"""
import json
import os
import sys

import numpy as np

FIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scan_fit.npz')
_fit = {}


def fit():
    if not _fit:
        with np.load(FIT) as f:
            _fit.update({k: f[k] for k in f.files})
    return _fit


def trilinear(a, lo, h, p, outside=0.0):
    """Value of a volume, whose first sample is at lo, at points p."""
    q = (np.asarray(p, np.float64) - lo) / h
    top = np.array(a.shape) - 1
    ok = np.all((q >= 0) & (q <= top), 1)
    out = np.full(len(q), outside, np.float64)
    q = q[ok]
    i = np.minimum(q.astype(int), top - 1)
    w = q - i
    s = np.zeros(len(q))
    for c in np.ndindex(2, 2, 2):
        k = np.prod([w[:, d] if c[d] else 1 - w[:, d] for d in range(3)], 0)
        s += k * a[i[:, 0] + c[0], i[:, 1] + c[1], i[:, 2] + c[2]]
    out[ok] = s
    return out


def moved(p):
    """Points of the source's space where the scans have them."""
    f = fit()
    p = np.asarray(p, np.float64)
    return p + np.stack([trilinear(f['warp'][d], f['warp_lo'], float(f['warp_h']), p) / 100 for d in range(3)], 1)


def fixed(m):
    return m['kind'] == 'bone' or m.get('tissue') == 'labyrinth' or (m['kind'] == 'dura' and 'Falx' not in m['name'])


def main(data):
    path = os.path.join(data, 'atlas.json')
    with open(path) as h:
        meta = json.load(h)
    if meta.get('deep'):
        sys.exit('The deep structures of this atlas have been moved already; build it again from build_data.py.')
    with open(os.path.join(data, 'atlas.bin'), 'rb') as h:
        buf = bytearray(h.read())
    n, most = 0, 0.0
    for m in meta['parts']:
        if fixed(m):
            continue
        v = np.frombuffer(bytes(buf[m['vOff']:m['vOff'] + 12 * m['vCount']]), '<f4').reshape(-1, 3)
        w = moved(v)
        far = np.linalg.norm(w - v, axis=1).max()
        if far > 0.01:
            n, most = n + 1, max(most, far)
            buf[m['vOff']:m['vOff'] + 12 * m['vCount']] = w.astype('<f4').tobytes()
    meta['deep'] = 1
    with open(os.path.join(data, 'atlas.bin'), 'wb') as h:
        h.write(buf)
    with open(path, 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('%d parts moved, by up to %.1f mm' % (n, most))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
