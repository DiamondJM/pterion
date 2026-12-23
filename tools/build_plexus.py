#!/usr/bin/env python3
"""End the choroid plexus of each temporal horn 5 cm behind the temporal pole.

Usage:  python3 tools/build_plexus.py [atlas folder]     (after tools/build_surface.py; once per atlas)

The dataset's plexus runs on almost to the tip of the horn, some 3 cm from the pole. In life the front of the horn has
none. A temporal lobectomy also stops at about 5 cm, so what was left there stuck out into the cavity. The body of the
plexus, above and nearer the midline, stays whole. The space it leaves is ventricle already (see VENTRICULAR in
tools/build_brain.py).

Needs numpy and manifold3d.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402

POLE = 42.0      # mm, viewer Z: the front of the temporal pole, as in tools/build_compete.py
BACK = 50.0      # mm behind it: where the plexus ends
ROOF = 22.0      # mm, viewer Y: over the plexus of the temporal horn, and under that of the body
MIDDLE = 20.0    # mm from the midline: the horn is further out than this
NAMES = {'FJ1755': 1, 'FJ1803': -1}   # left, right


def main(data):
    import manifold3d as M
    meta, buf = BB.read_atlas(data)
    if meta.get('plexus'):
        sys.exit('The choroid plexus has been cut back already.')
    P = {m['id']: m for m in meta['parts']}
    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    replace = {}
    for i, side in NAMES.items():
        v, f = BB.weld(*BB.atlas_mesh(P[i], buf))
        whole = M.Manifold(M.Mesh(v.astype(np.float32), f.astype(np.uint32)))
        assert whole.status() == M.Error.NoError, whole.status()
        box = M.Manifold.cube((60, 100, 100)).translate((MIDDLE if side > 0 else -MIDDLE - 60, ROOF - 100, POLE - BACK))
        kept = whole - box
        assert len([q for q in kept.decompose() if q.volume() > 1]) == 1, 'it should stay in one piece'
        m = kept.to_mesh()
        replace[i] = BB.weld(np.asarray(m.vert_properties)[:, :3].astype(float), np.asarray(m.tri_verts).astype(np.int64))
        print('  %s: %.2f of %.2f cm3 left' % (P[i]['name'], kept.volume() / 1000, whole.volume() / 1000))
    meta['plexus'] = 1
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
