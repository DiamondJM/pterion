#!/usr/bin/env python3
"""Lay pia where two parts of the brain touch across a fissure.

Usage:  python3 tools/build_seams.py [atlas folder]     (last of the steps that move the brain; once per atlas)

Needs numpy and scipy. build_pia.py lays pia on what looks out at open space, and between two gyri. In a few places this
model has a fissure or cistern closed over something else, and there it left a hole in the pia, through which a tool went
from one into the other without having met any:

-   the lobes against the brainstem and the cerebellum: the parahippocampal gyrus against the pons, above all;
-   white matter that lies bare in the Sylvian fissure, its cortex missing, against the gyrus of the other bank.

Whose white matter it is shows by going through it to where it is thick, and from there to the nearest gyrus.
The sheets are added to the pia that is there, THICK as it is, and lie half on either side; `tint` of the brain's own points
on them is 128, as in a fold (see build_pia.py). Nothing else is changed. To do it over a second time would lay them twice, so it refuses.
"""
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_pia as BP  # noqa: E402

H = 0.8             # mm: voxels the white matter is looked at in
CORE = 3.0          # mm: white matter this far from anything else is the core of its lobe
NEAR = 4.0          # mm: bare white matter has a gyrus of the other bank this near
LEAST = 3.0         # mm2: smaller sheets are left out
OVER, UNDER = 1, 2  # the banks of the Sylvian fissure


def side(m):
    return m['name'].split()[0].lower()


def bank(m):
    if m['group'] == 'Frontal lobe' or re.search('postcentral gyrus', m['name'], re.I):
        return OVER
    return UNDER if m['group'] == 'Temporal lobe' else 0


def apart(m, n):
    """Whether two parts only touch, with a fissure between them: as `apart` in src/braingrid.js."""
    a, b = m['group'] in BP.LOBES, n['group'] in BP.LOBES
    if a and b:
        return {side(m), side(n)} == {'left', 'right'} or {bank(m), bank(n)} == {OVER, UNDER}
    return (a or b) and (n if a else m)['group'] in ('Cerebellum', 'Brainstem')


def white_banks(white, gyri, mesh):
    """Which bank of the Sylvian fissure each voxel of a hemisphere's white matter belongs to: a function of points."""
    from scipy import ndimage as nd
    v, f = mesh[white['id']]
    g = BB.Grid(v.min(0) - 3, v.max(0) + 3, H)
    vol = np.zeros(g.shape, bool)
    BB.paint(vol, *BB.solid(v, f, g), True)
    core = nd.distance_transform_edt(vol) * H >= CORE
    lab = np.zeros(g.shape, np.uint8)       # bank + 1 of the gyrus in each voxel
    for m in gyri:
        s = BB.solid(*mesh[m['id']], g)
        if s:
            BB.paint(lab, *s, bank(m) + 1)
    at = nd.distance_transform_edt(lab == 0, return_distances=False, return_indices=True)
    out = np.where(core, lab[tuple(at)], 0).astype(np.uint8)
    step = nd.generate_binary_structure(3, 1)
    for _ in range(60):                     # out from the core, through white matter only
        grown = np.where(out > 0, out, nd.grey_dilation(out, footprint=step) * vol)
        if (grown == out).all():
            break
        out = grown

    def of(p):
        i = np.clip(np.floor((p - g.lo) / H).astype(int), 0, np.array(g.shape) - 1)
        return out[tuple(i.T)].astype(int) - 1
    return of


def main(data):
    from scipy.spatial import cKDTree
    meta, buf = BB.read_atlas(data)
    if meta.get('seams'):
        sys.exit('The seams have their pia already.')
    pias = {m['name'][len('Pia mater of '):]: m for m in meta['parts'] if m['kind'] == 'pia'}
    parts = [m for m in meta['parts'] if m['kind'] == 'brain' and BB.classify(m['name'], m['kind'])]
    mesh = {m['id']: BB.atlas_mesh(m, buf) for m in parts}
    K = np.concatenate([np.sort(BP.keys(mesh[m['id']][0])[mesh[m['id']][1]], 1) for m in parts])
    own = np.concatenate([np.full(len(mesh[m['id']][1]), i) for i, m in enumerate(parts)])
    first = np.cumsum([0] + [len(mesh[m['id']][1]) for m in parts])
    o = np.lexsort(K.T[::-1])
    same = (K[o][1:] == K[o][:-1]).all(1)
    pairs = {}
    for a, b in zip(o[:-1][same], o[1:][same]):
        pairs.setdefault((own[a], own[b]), []).append((a, b))

    sheets = []                              # (pia it goes to, points, triangles, what it lies between)
    trees, whites = {}, {}
    for (i, j), faces in pairs.items():
        m, n = parts[i], parts[j]
        faces = np.array(faces)
        if all(p['group'] in BP.LOBES and BB.classify(p['name'], p['kind']) == 'C' for p in (m, n)):
            continue                         # two gyri: build_pia.py has done that
        if apart(m, n):
            # it goes with the lobe under the fissure
            if n['group'] in BP.LOBES and (m['group'] not in BP.LOBES or bank(n) == UNDER):
                m, n, i, j, faces = n, m, j, i, faces[:, ::-1]
            pick = np.ones(len(faces), bool)
        else:
            if re.search('cerebral white matter', m['name'], re.I):
                m, n, i, j, faces = n, m, j, i, faces[:, ::-1]
            if not re.search('cerebral white matter', n['name'], re.I) or not bank(m) or side(m) != side(n):
                continue
            gyri = [p for p in parts if p['group'] in BP.LOBES and BB.classify(p['name'], p['kind']) == 'C' and side(p) == side(n)]
            if n['id'] not in whites:
                whites[n['id']] = white_banks(n, gyri, mesh)
                for b in (OVER, UNDER):
                    trees[n['id'], b] = cKDTree(np.concatenate([mesh[p['id']][0] for p in gyri if bank(p) == b]))
            v, f = mesh[m['id']]
            t = f[faces[:, 0] - first[i]]
            mid = v[t].mean(1)
            nrm = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
            other = OVER + UNDER - bank(m)
            pick = (whites[n['id']](mid + 0.7 * nrm) == other) & (trees[n['id'], other].query(mid)[0] < NEAR)
        v, f = mesh[m['id']]
        f = f[faces[pick, 0] - first[i]]
        if not len(f):
            continue
        used, inv = np.unique(f, return_inverse=True)
        v, f = v[used], inv.reshape(-1, 3)
        s = BP.sheets(v, f)
        size = np.bincount(s, np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2, len(v))
        f = f[size[s] > LEAST]
        if len(f):
            sheets.append((BP.region(m['name'], m['group']), v, f, (m, n)))
            print('  %-36s | %-32s %6.1f mm2' % (m['name'], n['name'], size[size > LEAST].sum()))

    tints = {m['id']: bytearray(buf[m['tint']:m['tint'] + m['vCount']]) for m in meta['parts'] if 'tint' in m}
    replace = {}
    for name, v, f, two in sheets:
        p = pias[name]
        used = np.unique(f)
        there = np.unique(BP.keys(v[used]))
        for m in two:
            t = np.frombuffer(tints[m['id']], np.uint8).copy()
            on = np.isin(BP.keys(mesh[m['id']][0]), there)
            t[on] = np.maximum(t[on], 128)
            tints[m['id']] = bytearray(t.tobytes())
        inv = np.full(len(v), -1)
        inv[used] = np.arange(len(used))
        sv, sf, inner = BP.shell(v[used], inv[f], -BP.THICK / 2, BP.THICK / 2, False)
        pv, pf = replace.get(p['id']) or BB.atlas_mesh(p, buf)
        replace[p['id']] = np.concatenate([pv, sv]), np.concatenate([pf, sf + len(pv)])
        assert len(replace[p['id']][0]) < 65536, name
        tints[p['id']] += inner.tobytes()
    meta['seams'] = 1
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = at
                at += h.write(bytes(tints[m['id']]))
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('seams: %d sheets, atlas %.1f MB' % (len(sheets), at / 1e6))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
