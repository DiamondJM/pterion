#!/usr/bin/env python3
"""Split each caudate nucleus into its head (with the body) and its tail, so that the two have names of their own.

Usage:  python3 tools/build_caudate.py [atlas folder]     (after tools/build_sinuses.py; once per atlas)

The dataset has each caudate as one part, though its tail ends beside the amygdala, some 5 cm along the ventricle from the
head. Head and body run back along the lateral ventricle to the atrium. There the nucleus turns down and forward, and from
the turn on, in the roof of the temporal horn, it is the tail. The cut is made at the turn, where the nucleus reaches
furthest back: level, at the height CUT. The shape as a whole stays what it was, and the two parts meet at the cut face.

Needs numpy and manifold3d.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402

CUT = 31.0       # mm, viewer Y: the height of the turn (the middle of the hindmost slices lies at 31 to 32)
AHEAD = 20.0     # mm, viewer Z: in front of this what lies below CUT is the head's own underside,
MIDDLE = 19.8    # mm from the midline: and so is what lies nearer the midline than this
NAMES = {'FJ1754': 'left', 'FJ1802': 'right'}


def halves(v, f, side):
    import manifold3d as M
    whole = M.Manifold(M.Mesh(v.astype(np.float32), f.astype(np.uint32)))
    assert whole.status() == M.Error.NoError, whole.status()
    box = M.Manifold.cube((60, 100, 100)).translate((MIDDLE if side == 'left' else -MIDDLE - 60, CUT - 100, AHEAD - 100))
    out = []
    for piece in (whole - box, whole ^ box):
        m = piece.to_mesh()
        p, t = BB.weld(np.asarray(m.vert_properties)[:, :3].astype(float), np.asarray(m.tri_verts).astype(np.int64))
        out.append((p, t, piece))
    return whole, out


def main(data):
    from scipy.spatial import cKDTree
    meta, buf = BB.read_atlas(data)
    P = {m['id']: m for m in meta['parts']}
    if any(i + '-T' in P for i in NAMES):
        sys.exit('The caudate nuclei are split already.')
    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    replace = {}
    for i, side in NAMES.items():
        m = P[i]
        v, f = BB.atlas_mesh(m, buf)
        whole, ((hv, hf, head), (tv, tf, tail)) = halves(*BB.weld(v, f), side)
        assert len([q for q in tail.decompose() if q.volume() > 1]) == 1 and len([q for q in head.decompose() if q.volume() > 1]) == 1
        assert abs(head.volume() + tail.volume() - whole.volume()) < 1
        near, skin = cKDTree(v), np.frombuffer(tints[i], np.uint8)
        t = dict(m, id=i + '-T', name='Tail of %s caudate nucleus' % side)
        m['name'] = 'Head and body of %s caudate nucleus' % side
        meta['parts'].insert(meta['parts'].index(m) + 1, t)
        for part, p, t_ in ((m, hv, hf), (t, tv, tf)):
            replace[part['id']] = p, t_
            d, at = near.query(p)
            tints[part['id']] = np.where(d < 1.5, skin[at], 0).astype(np.uint8).tobytes()
        print('  %s: head and body %.1f cm3, tail %.1f cm3' % (side, head.volume() / 1000, tail.volume() / 1000))
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = at
                at += h.write(tints[m['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
