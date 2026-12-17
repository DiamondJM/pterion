#!/usr/bin/env python3
"""Work out what each operation in Compete asks for, as data/compete/<id>.json and <id>.bin.

Usage:  python3 tools/build_compete.py          (after tools/build_data.py, if the atlas changes)

The browser scores a run by looking at which cells of the bone grid are gone. This script says
what each cell is worth. For every operation it labels the cells of the grid (0.8 mm, the same
grid src/carve.js cuts in):

    0        not part of the operation: bone taken here is stray
    1        may go, earns nothing
    2 to 99  a zone that earns points when it is opened or drilled away
    100 up   bone that is to be left alone, and costs points

and writes the labels run-length coded: little-endian uint32, run << 8 | label, cells in the
order x fastest, then y, then z. The json has the zones with their points, and for every vessel
and nerve how bad it is to reach it in that operation.

The pterion, the orbit and the sphenoid ridge come from tools/anatomy.py, the textbook outline
of a pterional opening from tools/pterional.py. The landmarks of the far lateral approach are
found here from the occipital bone and the atlas (C1). Needs numpy.

Viewer space: X = patient left, Y = superior, Z = anterior, mm. All operations are on the right.
"""
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import anatomy as A    # noqa: E402
import pterional as E  # noqa: E402

OUT = os.path.join(ROOT, 'data', 'compete')
GRID = {'size': [197, 276, 269], 'min': [-79.17030334472656, -111.3499984741211, -105.96309661865234], 'voxel': 0.8}  # the one src/carve.js makes
WALL = 9.0   # mm: thickness of skull wall an opening is judged on


def dilate(m, n):
    for _ in range(n):
        g = m.copy()
        for ax in range(3):
            g |= np.roll(m, 1, ax) | np.roll(m, -1, ax)
        m = g
    return m


def outline_distance(dz, dy):
    """How far outside the pterional outline each line of sight from the side is, mm (0 inside)."""
    p = np.array(E.OUTLINE + E.OUTLINE[:1], float)
    d = np.full(dz.shape, 1e9)
    for a, b in zip(p[:-1], p[1:]):
        ab = b - a
        t = np.clip(((dz - a[0]) * ab[0] + (dy - a[1]) * ab[1]) / (ab @ ab), 0, 1)
        d = np.minimum(d, np.hypot(dz - a[0] - t * ab[0], dy - a[1] - t * ab[1]))
    return np.where(E.inside(E.OUTLINE, dz, dy), 0, d)


class Head:
    def __init__(self):
        self.G = A.Grid(GRID['size'], GRID['min'], GRID['voxel'])
        self.atlas, self.names, self.owner = A.load(self.G)
        self.L = A.landmarks(self.G, self.atlas, self.names, self.owner)
        z, y, x = np.indices(self.G.shape, dtype=np.float32)
        o, v = self.G.origin, self.G.voxel
        self.x, self.y, self.z = o[0] + (x + .5) * v, o[1] + (y + .5) * v, o[2] + (z + .5) * v
        self.side = E.side_view(self.G, self.atlas, self.names, self.owner, self.L)
        self.c1 = self.mesh('Atlas') & (self.owner == 0)

    def mesh(self, name):
        return A.voxelise(self.G, *self.atlas.named(name))

    def bone(self, *names):
        return np.isin(self.owner, [self.names.index(n) + 1 for n in names])

    def cells(self, idx):
        m = np.zeros(self.G.shape, bool)
        m[tuple(idx.T)] = True
        return m


def zone(id, title, points, full, view=None, about=''):
    return {'id': id, 'title': title, 'points': points, 'full': full, 'view': view, 'about': about}


SIDE = [1, 0, 0]


def pterional_zones(H, weights):
    """The zones of a pterional opening, and the labels for them."""
    V, L = H.side, H.L
    line = lambda m: m[:, :, None] & V['wall']
    out, dz, dy = V['outline'], V['dz'], V['dy']
    key, low, front = (out & E.EXTENT[k](dz, dy) for k in ('front_frontal', 'low_temporal', 'front_temporal'))
    rest = out & ~key & ~low & ~front
    masks = [line(rest & (dy >= -3)), line(key), line(rest & (dy < -3)), line(low), line(front), H.cells(L['ridge'])]
    zones = [
        zone('frontal', 'Frontal exposure', weights[0], 0.75, SIDE, 'bone over the frontal lobe, above and behind the pterion'),
        zone('keyhole', 'Forward to the keyhole', weights[1], 0.75, SIDE, 'frontal bone 10 to 27 mm in front of the pterion'),
        zone('temporal', 'Temporal exposure', weights[2], 0.75, SIDE, 'temporal squama behind the pterion'),
        zone('low_temporal', 'Down to the middle fossa floor', weights[3], 0.75, SIDE, 'temporal squama from 15 to 31 mm below the pterion'),
        zone('front_temporal', 'Over the temporal pole', weights[4], 0.75, SIDE, 'just below the pterion, forward over the temporal pole'),
        zone('ridge', 'Sphenoid ridge', weights[5], 0.60, None, 'the lateral ridge, 8 to 26 mm deep to the pterion'),
    ]
    return zones, masks


def pterional(H):
    zones, masks = pterional_zones(H, (7, 8, 5, 9, 7, 7))
    vault = H.bone('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone')
    near = outline_distance(H.side['dz'], H.side['dy'])[:, :, None] < 8
    allowed = vault & near & (H.x < -12)
    guards = [dict(id='orbit', title='Orbital wall opened', per_mm2=1 / 12, cap=20, mask=H.cells(H.L['orbit_wall']))]
    return dict(title='Pterional', side='right', flap=dict(points=7, full_cm3=6.0),
                view=dict(az=78, el=12, target=[-30, 0, 30], dist=470), show=[],
                retract=['Sphenoid bone'], zones=zones, masks=masks, allowed=allowed, guards=guards)


def orbitozygomatic(H):
    zones, masks = pterional_zones(H, (3, 4, 3, 5, 4, 3))
    L, x, y, z = H.L, H.x, H.y, H.z
    frontal, zyg, sph, temp = (H.bone(n) for n in ('Frontal bone', 'Right zygomatic bone', 'Sphenoid bone', 'Right temporal bone'))
    orbit = H.cells(L['orbit'])
    by_orbit = dilate(orbit, 9)          # bone within 7 mm of the orbital cavity
    notch = -25.0                        # the supraorbital notch: the rim is cut lateral to it
    # The flap is larger than a pterional one: its frontal limb comes forward across the frontal
    # bone and down to the rim at the supraorbital foramen, where the supraorbital nerve leaves
    # the orbit (its lowest point in the atlas). Above the rim the medial edge leans out a little,
    # and the flap is as high as the pterional outline. What the pterional zones already have
    # stays theirs.
    nerve, _ = H.atlas.named('Right supra-orbital nerve')
    fx, fy = nerve[np.argmin(nerve[:, 1])][:2]
    taken = np.logical_or.reduce(masks)
    top = L['pterion'][1] + max(v for _, v in E.OUTLINE)
    medial = frontal & ~taken & ~by_orbit & (x < fx - 0.25 * np.clip(y - fy, 0, None)) & (y > fy - 2) & (y < top) & (z > L['pterion'][2] + 8)
    # The rim: frontal bone over the front of the orbit, and the frontal process of the zygoma.
    rim = (frontal & by_orbit & (x < notch) & (z > 62) & (y > -2)) | (zyg & (y > -18) & (y < 8))
    # The roof and lateral wall behind the rim, as far back as the two osteotomies meet.
    walls = (frontal | sph | zyg) & dilate(orbit, 4) & (x < notch) & (z > 46) & (z <= 62) & (y > -20) & ~rim
    # The upper part of the zygoma's body with its temporal process, and the arch to its root,
    # in front of the articular tubercle.
    body = zyg & ~rim & ~walls & (y > -38 + 0.45 * np.clip(z - 50, 0, 30))
    arch = temp & (x < -55) & (y < -18) & (y > -36) & (z > 16)
    extra = [
        (zone('medial_frontal', 'Frontal bone to the supraorbital foramen', 6, 0.65, None, 'forward across the frontal bone and down to the rim at the supraorbital foramen'), medial),
        (zone('rim', 'Orbital rim', 7, 0.65, None, 'the superior rim lateral to the supraorbital notch, and the lateral rim'), rim),
        (zone('walls', 'Orbital roof and lateral wall', 5, 0.55, None, 'the front part of both, behind the rim'), walls),
        (zone('zygoma', 'Zygoma and arch', 5, 0.60, None, 'the upper body of the zygoma and the arch, back to its root'), body | arch),
    ]
    for q, m in extra:
        zones.append(q); masks.append(m)
    allowed = H.bone('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone', 'Right zygomatic bone')
    near = (outline_distance(H.side['dz'], H.side['dy'])[:, :, None] < 10) | dilate(medial | rim | walls | body | arch, 8)
    return dict(title='Orbitozygomatic', side='right', flap=dict(points=5, full_cm3=6.0),
                view=dict(az=58, el=10, target=[-30, 0, 35], dist=470), show=[],
                retract=['Sphenoid bone', 'Right zygomatic bone'], zones=zones, masks=masks, allowed=allowed & near & (x < -12), guards=[])


def far_lateral(H):
    x, y, z, v = H.x, H.y, H.z, H.G.voxel
    occ = H.bone('Occipital bone')
    # The foramen magnum: its back edge (the opisthion) in the midline.
    mid = occ & (np.abs(x) < 3) & (z < -20)
    low = y[mid].min()
    edge = mid & (y < low + 6)
    op = np.array([0, float(y[edge].mean()), float(z[edge].max())])
    # The bone between it and the nuchal lines faces down and back. Lines of sight run in at
    # right angles to it; `up` is how far a point lies above the rim along the bone.
    d = np.array([0, 0.80, 0.60])
    up = (y - op[1]) * d[2] - (z - op[2]) * d[1]
    depth = (y - op[1]) * d[1] + (z - op[2]) * d[2]
    # The squama's outer 9 mm along those lines, right of the midline and medial to the sigmoid sinus.
    ui, xi = np.round(up / v).astype(int), np.round((x - x.min()) / v).astype(int)
    ui -= ui.min()
    key = ui * (xi.max() + 1) + xi
    # Only bone that closes the posterior fossa from behind: it has the cerebellum or brainstem in front.
    cand = occ & (z < op[2] + 26) & (up > -32) & (up < 60)
    first = np.full(key.max() + 1, 1e9)
    np.minimum.at(first, key[cand], depth[cand])
    wall = cand & (depth - first[key] < WALL)
    sig = np.vstack([H.atlas.named('Right sigmoid sinus')[0], H.atlas.named('Right transverse sinus')[0]])
    s_up = (sig[:, 1] - op[1]) * d[2] - (sig[:, 2] - op[2]) * d[1]
    # The sinus's inner edge at each height: the opening stops 1 mm short of it.
    edge_x = np.full(400, -60.0)
    for k in range(400):
        near = sig[np.abs(s_up - (k * 0.25 - 40)) < 2.5]
        if len(near):
            edge_x[k] = max(near[:, 0].max() + 1, -60)
    lateral = edge_x[np.clip(((up + 40) * 4).astype(int), 0, 399)]

    # The condyle: occipital bone that stands on the atlas, 9 mm up from the joint.
    joint = np.zeros(H.G.shape, bool)
    for k in range(1, 4):
        joint |= occ & np.roll(H.c1, k, 1) & (x < -5)
    foot = joint.any(1)                                     # its footprint, [z, x]
    jy = np.where(joint, y, 1e9).min(1)
    condyle = occ & foot[:, None, :] & (y - jy[:, None, :] < 9)
    fz, fx = np.nonzero(foot)
    pts = np.stack([x[0, 0, fx], z[fz, 0, 0]], 1)
    c = pts.mean(0)
    axis = np.linalg.eigh(np.cov((pts - c).T))[1][:, 1]
    axis = axis if axis[1] > 0 else -axis                    # its long axis, pointing forward
    along = (x - c[0]) * axis[0] + (z - c[1]) * axis[1]
    s = (pts - c) @ axis
    back, length = s.min(), np.ptp(s)
    third, half = condyle & (along < back + length / 3), condyle & (along > back + length / 2)
    print('  opisthion', op.round(1), ' condyle: centre', c.round(1), 'length %.1f mm, axis %.0f degrees off the midline'
          % (length, np.degrees(np.arctan2(abs(axis[0]), axis[1]))))

    # The rim of the foramen: the opening's lowest 10 mm, from the midline round to the condyle.
    plate = wall & ~condyle & (x < -2) & (x > lateral)
    rim = plate & (up < 10) & (x > -32)
    squama = plate & (up >= 10) & (up < 30) & (x > -45)      # some 4 cm wide
    # The right half of the atlas's arch, from beside the midline to the lateral mass.
    c1_post = float(z[H.c1 & (np.abs(x) < 3)].min())
    mass = float(z[fz.min(), 0, 0])                         # the back of the joint
    lamina = H.c1 & (x < -3) & (x > -22) & (z < mass - 1)
    print('  atlas: back of the arch z %.1f, lateral mass from z %.1f' % (c1_post, mass))
    zones = [
        zone('squama', 'Suboccipital opening', 11, 0.70, d.tolist(), 'occipital bone from 10 to 30 mm above the foramen magnum, midline to sigmoid sinus'),
        zone('rim', 'Foramen magnum opened', 12, 0.70, d.tolist(), 'the rim and the 10 mm above it, from the midline to the condyle'),
        zone('condyle', 'Posterior third of the condyle', 10, 0.60, None, 'the back third, behind the hypoglossal canal'),
        zone('c1', 'C1 hemilaminectomy', 10, 0.65, None, 'the right half of the posterior arch, up to the lateral mass'),
    ]
    allowed = ((occ & (up < 42) & (x < 10) & (z < op[2] + 26)) | (H.c1 & (x < 6) & (z < mass + 4))
               | (H.bone('Right temporal bone') & (z < -12) & (y < 5)) | condyle)
    guards = [dict(id='instability', title='Condyle taken past its middle', per_cm3=10, cap=15, mask=half)]
    return dict(title='Far lateral', side='right', flap=dict(points=7, full_cm3=5.0),
                view=dict(az=150, el=-28, target=[-15, -30, -25], dist=420),
                show=['group:Cervical spine', 'group:Spinal cord', 'Right vertebral artery, extracranial part (V1-V3)',
                      'Left vertebral artery, extracranial part (V1-V3)'],
                retract=[], zones=zones, masks=[squama, rim, third, lamina], allowed=allowed, guards=guards)


# ---------------------------------------------------------------- vessels and nerves

CRITICAL = ('internal carotid artery, ', 'vertebral artery, ', 'trunk of basilar artery')


def structures(H, op):
    """For every vessel and nerve: 'free', 'minor', 'major', 'critical' or 'orbital'. A '+' after
    it means that it lies outside the dura, where the craniotome's footplate runs."""
    out = {}
    for p in H.atlas.parts:
        if p['kind'] not in ('artery', 'vein', 'nerve'):
            continue
        for name in filter(None, (p['name'], p.get('mirrorName'))):
            low, group = name.lower(), p['group']
            if any(k in low for k in CRITICAL):
                c = 'critical+' if 'extracranial' in low else 'critical'
            else:
                where = E.classify(name, group, H.L['where'])
                c = {'expected': 'free', 'outside': 'free', 'orbital': 'orbital'}.get(where)
                if c is None:
                    c = ('major' if E.major(name, p['kind'], group) else 'minor') + ('+' if group == 'Dural venous sinuses' else '')
                # The lower cranial nerves are the far lateral approach's own, in the canal and out of it.
                if op == 'far-lateral' and 'neck part' not in low and group in ('CN IX Glossopharyngeal', 'CN X Vagus', 'CN XI Accessory', 'CN XII Hypoglossal'):
                    c = 'major'
                # The sinuses in the rim of the foramen magnum are divided as it is opened.
                if op == 'far-lateral' and ('marginal sinus' in low or 'occipital sinus' in low):
                    c = 'minor+'
                # The small branches that cross the rim and the zygoma are divided with the osteotomy.
                if op == 'orbitozygomatic' and any(k in low for k in ('zygomatic', 'lacrimal', 'palpebral', 'infra-orbital', 'supra-orbital', 'supratrochlear')):
                    c = 'free'
            out[name] = c
    return out


def main():
    H = Head()
    os.makedirs(OUT, exist_ok=True)
    result = {}
    for id, make in (('pterional', pterional), ('orbitozygomatic', orbitozygomatic), ('far-lateral', far_lateral)):
        print(id)
        op = make(H)
        label = np.zeros(H.G.shape, np.uint8)
        label[op.pop('allowed')] = 1
        for k, (q, m) in enumerate(zip(op['zones'], op.pop('masks'))):
            q['label'] = k + 2
            label[m] = k + 2
        for k, g in enumerate(op['guards']):
            g['label'] = k + 100
            label[g.pop('mask')] = k + 100
        label[(H.owner == 0) & ~H.c1] = 0
        assert op['flap']['points'] + sum(q['points'] for q in op['zones']) == 50, 'the progress bar goes to 50'
        for q in op['zones'] + op['guards']:
            n = int((label == q['label']).sum())
            q['cells'] = n
            print('  %-34s label %2d %7d cells %6.2f cm3' % (q['title'], q['label'], n, n * H.G.voxel ** 3 / 1000))
        flat = label.ravel()
        cut = np.flatnonzero(np.diff(flat)) + 1
        start = np.concatenate([[0], cut])
        run = np.diff(np.concatenate([start, [flat.size]]))
        (run.astype('<u4') << 8 | flat[start]).astype('<u4').tofile(os.path.join(OUT, id + '.bin'))
        op.update(id=id, grid={'size': [H.G.nx, H.G.ny, H.G.nz], 'voxel': H.G.voxel}, structures=structures(H, id))
        with open(os.path.join(OUT, id + '.json'), 'w') as f:
            json.dump(op, f, separators=(',', ':'))
        result[id] = (op, label)
    return H, result


if __name__ == '__main__':
    main()
