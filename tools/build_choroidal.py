#!/usr/bin/env python3
"""Lead the anterior choroidal artery and the inferior choroid vein through the choroidal fissure.

Usage:  python3 tools/build_choroidal.py [atlas folder]     (after tools/build_plexus.py; once per atlas)

The dataset's artery left the optic tract after 2 cm, went through the amygdala, and ran in the temporal horn from its tip.
In life it stays in the cistern: from the carotid it goes back under the optic tract, between that and the uncus, round
the peduncle, and enters the horn through the choroidal fissure, over the fimbria (Rhoton 1979; Tanriover 2014). There
the plexus begins. LINE was drawn from 7-tesla angiograms at 0.3 mm (OpenNeuro ds000113, StudyForrest, public domain;
sub-01, sub-03 and sub-05), laid on the model with their T1 scans. On all six sides the artery is on the underside of the
tract, and it reaches the fissure 4.5 to 5 cm behind where the model has its temporal pole. No data of theirs is in here.

The inferior choroid vein ran on from the plexus through the tip of the horn, and ended there. It leaves by the same
fissure, just behind the artery, for the basal vein beside the peduncle, as the vein scans of the same three people show.

From the carotid to the tract, and along the plexus, the artery is where it was. Its branches to the tract hung on the
old course, so they are drawn anew. The brain is opened round both where they are squeezed between two parts.

Needs numpy, scipy and manifold3d.
"""
import json
import os
import sys

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_under as BU  # noqa: E402
import courses  # noqa: E402

TRUNK, TWIG, VEIN, BASAL = 'FJ5022', 'FJ5053', 'FJ5093', 'FJ5046'     # of the right side; the left is their mirror image
# mm, viewer space: the new course, from under the tract to the plexus
LINE = np.array([(-18.7, 9.25, 11), (-20.2, 9.3, 9), (-21.5, 9.05, 7), (-22.4, 8.8, 5), (-23.2, 8.6, 3), (-24.2, 8.35, 1),
                 (-25.4, 8.7, -0.8), (-26.1, 9.8, -2.3), (-25.9, 11.6, -3.7), (-25.5, 13.8, -4.9), (-25.8, 15.9, -5.9), (-27.3, 16.5, -6.9),
                 (-29.3, 15.9, -8.2), (-31.2, 15.4, -10.2)])
KEEP = 12.6, -13.5                   # viewer Z: the old course is kept in front of the first, and from the second on
TWIGS = [[(0, 11.6), (-19.4, 9.75, 11.2), (-19.7, 10.4, 10.4)], [(0, 5.6), (-23.6, 9.05, 4.9), (-24.4, 9.9, 4.2)]]   # each from the trunk at that Z
# The vein, from the basal vein (its middle at this Z) through the fissure to the plexus, and its old course from BACK on
VEIN_LINE = np.array([(-21.6, 16.1, -7.6), (-23.8, 17.3, -8.4), (-25.9, 18.0, -9.1), (-28.2, 17.9, -9.5), (-30.6, 17.2, -9.7), (-33.0, 16.2, -10.0), (-35.0, 15.3, -11.0)])
JOINS, BACK, NARROW = -7.0, -13.0, 0.42     # mm; NARROW is its radius in the fissure
STEP = 0.4       # mm between the rings of the tube
ROOM = 0.12      # mm left round it in the brain
BRAIN = ['hippocampus proper', 'fornix of forebrain', 'amygdala', 'parahippocampal gyrus', 'cerebral white matter', 'lateral geniculate body',
         'caudate nucleus', 'thalamus', 'internal capsule', 'globus pallidus', 'putamen']


def evenly(p, step=STEP):
    """A smooth line through the places, with rings at even distances."""
    p = p[np.concatenate([[True], np.linalg.norm(np.diff(p, axis=0), axis=1) > 0.01])]
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    fine = PchipInterpolator(s, p)(np.arange(0, s[-1], 0.05))
    for _ in range(60):
        fine[1:-1] += 0.5 * (0.5 * (fine[:-2] + fine[2:]) - fine[1:-1])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(fine, axis=0), axis=1))])
    at = np.linspace(0, s[-1], int(round(s[-1] / step)) + 1)
    return np.stack([np.interp(at, s, fine[:, d]) for d in range(3)], 1)


def course(tube):
    """The artery's middle and its radius, from the carotid on."""
    c, r = tube.c[tube.chains[0]], tube.r[tube.chains[0]]
    if c[0, 2] < c[-1, 2] and np.linalg.norm(c[0] - LINE[0]) > np.linalg.norm(c[-1] - LINE[0]):
        c, r = c[::-1], r[::-1]
    a = np.flatnonzero(c[:, 2] < KEEP[0])[0]
    b = a + np.flatnonzero((c[a:, 2] < KEEP[1]) & (c[a:, 0] < -25))[0]
    old = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
    p = evenly(np.concatenate([c[:a:2], LINE, c[b::2], c[-1:]]))
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    ends = s[cKDTree(p).query(c[[a, b]])[1]]
    usual = float(np.median(r[max(a - 40, 2):a]))
    # Its own calibre where it is kept; in between, from the one to the other.
    wide = np.interp(s, [0, *ends, s[-1]], [old[0], old[a], old[b], old[-1]])
    q = np.interp(wide, old, np.minimum(r, usual))
    mid = (s > ends[0]) & (s < ends[1])
    q[mid] = np.interp(s[mid], ends, np.interp(ends, s, q))
    q[:4] = usual
    into = s[np.flatnonzero((s > ends[0]) & (p[:, 0] < -28.5))[0]]
    print('  %.0f mm from the carotid to the ventricle, entered %.0f mm behind the temporal pole' % (into, 42 - np.interp(into, s, p[:, 2])))
    return p, q


def vein(tube, basal):
    """The vein's middle and its radius, from the basal vein on."""
    c, r = tube.c[tube.chains[0]], tube.r[tube.chains[0]]
    if c[0, 2] < c[-1, 2]:
        c, r = c[::-1], r[::-1]
    b = basal.c[basal.chains[0]]
    k = np.flatnonzero(c[:, 2] < BACK)[0]
    p = evenly(np.concatenate([b[[np.abs(b[:, 2] - JOINS).argmin()]], VEIN_LINE, c[k::2], c[-1:]]))
    usual = float(np.median(r[k:]))
    q = np.where(p[:, 2] < BACK, usual, NARROW)
    print('  the vein: %.0f mm new, radius %.2f mm on the plexus' % (0.4 * (p[:, 2] >= BACK).sum(), usual))
    return p, np.interp(np.arange(len(p)), np.arange(len(p)), np.convolve(np.pad(q, 6, mode='edge'), np.ones(13) / 13, 'valid'))


def main(data):
    import manifold3d as M
    meta, buf = BB.read_atlas(data)
    if not meta.get('plexus'):
        sys.exit('Run tools/build_plexus.py first.')
    if meta.get('choroidal'):
        sys.exit('The anterior choroidal artery has been led anew already.')
    P = {m['id']: m for m in meta['parts']}
    solid = lambda v, f: M.Manifold(M.Mesh(v.astype(np.float32), f.astype(np.uint32)))   # noqa: E731
    mesh = lambda m: BB.weld(*BB.atlas_mesh(m, buf))                                     # noqa: E731
    p, r = course(courses.Tube(P[TRUNK], P[TRUNK]['name'], *mesh(P[TRUNK])))
    replace = {TRUNK: BU.swept(p, r)}
    v, f, n = [], [], 0
    for (_, z), *rest in TWIGS:
        front = np.arange(np.flatnonzero(p[:, 2] < -5)[0])
        line = evenly(np.array([p[front[np.abs(p[front, 2] - z).argmin()]], *rest]), 0.25)
        a, b = BU.swept(line, np.linspace(0.2, 0.12, len(line)))
        v, f, n = v + [a], f + [b + n], n + len(a)
    replace[TWIG] = np.concatenate(v), np.concatenate(f)
    pv, rv = vein(courses.Tube(P[VEIN], P[VEIN]['name'], *mesh(P[VEIN])), courses.Tube(P[BASAL], P[BASAL]['name'], *mesh(P[BASAL])))
    replace[VEIN] = BU.swept(pv, rv)

    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    new = (p[:, 2] < KEEP[0]) & (p[:, 2] > KEEP[1]) & (np.arange(len(p)) < np.flatnonzero(p[:, 2] < KEEP[1])[0])
    for side in ('right', 'left'):
        flip = np.array([1 if side == 'right' else -1, 1, 1])
        line, bore = np.concatenate([p[new], pv[pv[:, 2] > BACK]]) * flip, M.Manifold()
        for a, b in ((p[new], r[new]), (pv[pv[:, 2] > BACK], rv[pv[:, 2] > BACK])):
            tube = solid(*BU.swept(a * flip, b + ROOM))
            assert tube.status() == M.Error.NoError and tube.volume() > 1
            bore += tube
        for m in meta['parts']:
            if m['kind'] != 'brain' or not any(k in m['name'] for k in BRAIN) or side not in m['name'].lower():
                continue
            v, f = mesh(m)
            whole = solid(v, f)
            if whole.status() != M.Error.NoError or whole.volume() <= 0:
                if cKDTree(v).query(line)[0].min() < 0.6:
                    print('  %s is not a closed surface, and stays as it is' % m['name'])
                continue
            taken = (whole ^ bore).volume()
            if taken < 0.02:
                continue
            # crumbs beside the groove go; pieces that lay apart before stay
            pieces, near = (whole - bore).decompose(), cKDTree(line)
            most = max(q.volume() for q in pieces)
            far = lambda q: near.query(np.asarray(q.to_mesh().vert_properties)[:, :3])[0].min() > 2     # noqa: E731
            kept = M.Manifold.batch_boolean([q for q in pieces if q.volume() == most or far(q)], M.OpType.Add)
            k = kept.to_mesh()
            a, b = BB.weld(np.asarray(k.vert_properties)[:, :3].astype(float), np.asarray(k.tri_verts).astype(np.int64))
            replace[m['id']] = a, b
            if m['id'] in tints:
                tints[m['id']] = np.frombuffer(tints[m['id']], np.uint8)[cKDTree(BB.atlas_mesh(m, buf)[0]).query(a)[1]].tobytes()
            print('  %s: %.1f of %.0f mm3 taken for it' % (m['name'], whole.volume() - kept.volume(), whole.volume()))
    meta['choroidal'] = 1
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                assert len(tints[m['id']]) == m['vCount'], m['name']
                m['tint'] = at
                at += h.write(tints[m['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
