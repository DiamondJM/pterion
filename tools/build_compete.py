#!/usr/bin/env python3
"""Work out what each operation in Compete asks for, as data/compete/<id>.json and <id>.bin.

Usage:  python3 tools/build_compete.py [operation ...]     (after tools/build_vessels.py, before tools/build_layers.py;
                                                           the temporal lobectomy again after tools/build_caudate.py)
        python3 tools/build_compete.py wide     mark only label 99 again, in the files as they are

The browser scores a run by looking at which cells of the bone grid are gone. This script says
what each cell is worth. For every operation it labels the cells of the grid (0.8 mm, the same
grid src/carve.js cuts in):

    0        not part of the operation: bone taken here is stray
    1        may go, earns nothing
    2 to 98  a zone that earns points when it is opened or drilled away
    99       may go, earns nothing: the rest of a full frontotemporal flap (see `wide`)
    100 up   bone that is to be left alone, and costs points

and writes the labels run-length coded: little-endian uint32, run << 8 | label, cells in the
order x fastest, then y, then z. The json has the zones with their points, and for every vessel
and nerve how bad it is to reach it in that operation.

The temporal lobectomy is worked out the same way, but most of its cells are brain: a zone or guard with
"of": "brain" is judged by what the aspirator took (see temporal_lobectomy).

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


# A full frontotemporal bone flap seen from the side, mm in front of and above the pterion: about 11 by 9 cm, from the floor of the
# middle fossa up to 6 cm above the pterion, forward over the orbit and back behind the ear, and never within 12 mm of the midline. Taking any of it is allowed in
# the operations on this side of the head (the user's decision, 2026-12-22), whatever part of it the operation needs.
FLAP = [(-42, -34), (12, -34), (15, -12), (24, -8), (40, -2), (52, 6), (52, 30), (44, 48), (28, 60), (-22, 62), (-50, 52),
        (-66, 26), (-63, -2), (-52, -20)]
WIDE = 99    # label of the bone that only this allows (WIDE in src/compete/score.js)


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


def wide(H):
    """The bone of FLAP, as deep as the wall of the skull is, and the bone at any depth within 8 mm of the pterional outline.
    Not the walls of the orbit."""
    dz, dy = H.side['dz'], H.side['dy']
    vault = H.bone('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone') & (H.x < -12)
    near = (outline_distance(dz, dy) < 8)[:, :, None]
    return vault & (E.inside(FLAP, dz, dy)[:, :, None] & H.side['wall'] | near) & ~H.cells(H.L['orbit_wall'])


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
        zone('frontal', 'Frontal exposure', weights[0], 0.80, SIDE, 'bone over the frontal lobe, above and behind the pterion'),
        zone('keyhole', 'Forward to the keyhole', weights[1], 0.80, SIDE, 'frontal bone 10 to 27 mm in front of the pterion'),
        zone('temporal', 'Temporal exposure', weights[2], 0.80, SIDE, 'temporal squama behind the pterion'),
        zone('low_temporal', 'Down to the middle fossa floor', weights[3], 0.80, SIDE, 'temporal squama from 15 to 31 mm below the pterion'),
        zone('front_temporal', 'Over the temporal pole', weights[4], 0.80, SIDE, 'just below the pterion, forward over the temporal pole'),
        zone('ridge', 'Sphenoid ridge', weights[5], 0.60, None, 'the lateral ridge, 8 to 26 mm deep to the pterion'),
    ]
    return zones, masks


def pterional(H):
    zones, masks = pterional_zones(H, (7, 8, 5, 9, 7, 7))
    # The craniotomy counts bone that came away in a flap, and drilled bone only up to as much again
    # (rules 7, 2026-12-17): grinding the opening away earns nothing by itself. The ridge is drilled.
    for q in zones:
        if q['id'] != 'ridge':
            q['lift'] = True
    vault = H.bone('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone')
    near = outline_distance(H.side['dz'], H.side['dy'])[:, :, None] < 8
    allowed = vault & near & (H.x < -12)
    guards = [dict(id='orbit', title='Orbital wall opened', per_mm2=1 / 12, cap=20, mask=H.cells(H.L['orbit_wall']))]
    return dict(title='Pterional', side='right', flap=dict(points=7, full_cm3=6.0),
                view=dict(az=78, el=12, target=[-30, 0, 30], dist=470), show=[],
                retract=['Sphenoid bone'], zones=zones, masks=masks, allowed=allowed, guards=guards)


def orbitozygomatic(H):
    """The cuts of an orbitozygomatic osteotomy, scored by the bone they free (rules 7).

    The frontotemporal flap is the pterional one carried forward to the supraorbital foramen. The
    orbital part follows the user's own run (2026-12-17) and the textbook one-piece osteotomy: a
    McCarty keyhole at the frontosphenoid suture behind the frontozygomatic suture, opening the
    anterior fossa above and the orbit below; from its orbital side a cut down the lateral wall to
    the inferior orbital fissure; from the fissure a cut out across the malar eminence; a cut
    through the root of the arch; and across the roof and the superior rim lateral to the
    supraorbital foramen. Every zone but the keyhole and the ridge counts bone that came away in a
    piece ('lift'), whichever tool cut the piece free, and bone drilled away only up to as much as
    came away in pieces (the cuts themselves): bone ground away earns nothing by itself. Several
    pieces do for that; `whole` is what one piece with all of it earns on top (rules 13): it has to
    hold the share `held` of every part marked 'lift'.
    """
    zones, masks = pterional_zones(H, (3, 3, 2, 3, 3, 3))
    for q in zones:
        if q['id'] != 'ridge':
            q['lift'] = True
    L, x, y, z = H.L, H.x, H.y, H.z
    frontal, zyg, sph, temp = (H.bone(n) for n in ('Frontal bone', 'Right zygomatic bone', 'Sphenoid bone', 'Right temporal bone'))
    orbit = H.cells(L['orbit'])
    by_orbit = dilate(orbit, 9)          # bone within 7 mm of the orbital cavity
    lining = dilate(orbit, 4) & ~orbit   # the walls themselves
    # The supraorbital foramen: where the supraorbital nerve leaves the orbit (its lowest point in
    # the atlas). The rim and roof are cut lateral to it.
    nerve, _ = H.atlas.named('Right supra-orbital nerve')
    fx, fy = nerve[np.argmin(nerve[:, 1])][:2]
    # The frontozygomatic suture, and the McCarty keyhole: on the frontosphenoid suture where the
    # roof meets the lateral wall, 6 to 18 mm behind the frontozygomatic suture.
    fz = frontal & dilate(zyg, 1) & (x < 0)
    FZ = np.array([x[fz].mean(), y[fz].mean(), z[fz].mean()])
    fs = frontal & dilate(sph, 1) & lining & (z > FZ[2] - 18) & (z < FZ[2] - 6) & (x < FZ[0] + 18)
    K = np.array([x[fs].mean(), y[fs].mean(), z[fs].mean()])
    print('  frontozygomatic suture', FZ.round(1), 'keyhole', K.round(1), 'supraorbital foramen', round(float(fx), 1), round(float(fy), 1))
    keyhole = (frontal | sph) & (np.sqrt((x - K[0]) ** 2 + (y - K[1]) ** 2 + (z - K[2]) ** 2) < 6)
    # The anterior end of the inferior orbital fissure, where the zygoma closes it: the gap between
    # the sphenoid or zygoma above and the maxilla below, beside the orbit.
    up, mx = dilate(sph | zyg, 8), dilate(H.bone('Right maxilla'), 8)
    gap = (H.owner == 0) & up & mx & dilate(orbit, 5) & ~orbit & (x < -28) & (z > 48) & (z < 66)
    IOF = np.array([x[gap].mean(), y[gap].mean(), z[gap].mean()])
    print('  inferior orbital fissure, front end', IOF.round(1))
    taken = np.logical_or.reduce(masks)
    top = L['pterion'][1] + max(v for _, v in E.OUTLINE)
    medial = frontal & ~taken & ~by_orbit & (x < fx - 0.25 * np.clip(y - fy, 0, None)) & (y > fy - 2) & (y < top) & (z > L['pterion'][2] + 8)
    front, back = 62, K[2] - 4          # the rim lies in front of z 62; the walls go back past the keyhole
    sup_rim = frontal & by_orbit & (x < fx) & (z > front) & (y > -2) & ~keyhole
    lat_rim = zyg & (z > front) & (y > -18) & (y < 8)
    # The roof is cut from the keyhole forward and medially to the rim at the foramen: what lies
    # lateral to that line comes away.
    edge = K[0] + (fx - K[0]) * np.clip((z - K[2]) / (front - K[2]), 0, 1)
    roof = frontal & lining & (x < edge) & (z > back) & (z <= front) & (y > -2) & ~keyhole & ~sup_rim
    wall = (sph | zyg) & lining & (x < K[0] + 12) & (z > back) & (z <= front) & ~keyhole & ~lat_rim
    to_iof = wall & (y < IOF[1] + 8)
    wall &= ~to_iof & (y > IOF[1] + 8)
    # The upper part of the zygoma's body, above the malar cut from the fissure out across the
    # eminence, and the arch back to its root in front of the articular tubercle.
    oz = sup_rim | lat_rim | roof | wall | to_iof
    malar = zyg & ~oz & (y > -38 + 0.45 * np.clip(z - 50, 0, 30)) & (z > 30)
    arch = (temp & (x < -55) & (y < -18) & (y > -36) & (z > 16)) | (zyg & ~oz & ~malar & (z <= 30) & (y > -36))
    extra = [
        (zone('medial_frontal', 'Frontal bone to the supraorbital foramen', 3, 0.8, None, 'forward across the frontal bone and down to the rim at the supraorbital foramen'), medial),
        (zone('mccarty', 'McCarty keyhole', 3, 0.6, None, 'a burr hole on the frontosphenoid suture behind the frontozygomatic suture, into the anterior fossa above and the orbit below'), keyhole),
        (zone('sup_rim', 'Superior orbital rim', 3, 0.8, None, 'the rim from the frontozygomatic suture to the supraorbital foramen'), sup_rim),
        (zone('lat_rim', 'Lateral orbital rim', 3, 0.8, None, 'the frontal process of the zygoma'), lat_rim),
        (zone('roof', 'Orbital roof', 3, 0.8, None, 'the roof lateral to a cut from the keyhole forward to the rim at the supraorbital foramen'), roof),
        (zone('lat_wall', 'Lateral orbital wall', 3, 0.8, None, 'from the keyhole down the lateral wall, behind the rim'), wall),
        (zone('to_iof', 'Down to the inferior orbital fissure', 3, 0.8, None, 'the lowest 8 mm of the lateral wall, where its cut meets the fissure'), to_iof),
        (zone('malar', 'Malar eminence', 3, 0.8, None, 'the upper body of the zygoma, above a cut from the fissure out across the eminence'), malar),
        (zone('arch', 'Zygomatic arch', 3, 0.8, None, 'the arch back to its root'), arch),
    ]
    for q, m in extra:
        if q['id'] != 'mccarty':
            q['lift'] = True
        zones.append(q); masks.append(m)
    allowed = H.bone('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone', 'Right zygomatic bone')
    near = (outline_distance(H.side['dz'], H.side['dy'])[:, :, None] < 10) | dilate(medial | oz | keyhole | malar | arch, 8)
    return dict(title='Orbitozygomatic', side='right', flap=dict(points=0, full_cm3=6.0), whole=dict(points=6, held=0.2),
                view=dict(az=58, el=10, target=[-30, 0, 35], dist=470),
                show=['zone:orbit'],   # the small vessels and nerves of the orbit, which start hidden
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
                show=['group:Cervical spine', 'group:Spinal cord', 'group:Cervical dura', 'group:Cervical nerve roots', 'Right vertebral artery, extracranial part (V1-V3)',
                      'Left vertebral artery, extracranial part (V1-V3)'],
                retract=[], zones=zones, masks=[squama, rim, third, lamina], allowed=allowed, guards=guards)


POLE = 42.0            # mm, viewer Z: the front of the temporal pole
TEMPORAL = ('superior temporal gyrus', 'middle temporal gyrus', 'inferior temporal gyrus', 'fusiform gyrus')
# What ends the run, and what costs a good deal, when the aspirator is in it. The rest of the brain outside the field is stray.
GRAVE = ('globus pallidus', 'putamen')
DEEP = ('claustrum', 'caudate nucleus', 'nucleus accumbens', 'internal capsule', 'thalamus', 'hypothalam', 'geniculate', 'preoptic nucleus',
        'mammillary', 'tuber cinereum', 'periventricular nucleus', 'suprachiasmatic', 'supraoptic', 'habenula', 'stria medullaris')


def temporal_lobectomy(H):
    """A right anterior temporal lobectomy with the mesial structures, as the user laid it out (2026-12-22).

    The opening earns little. The lateral temporal lobe is to go back to 4 cm from the pole, best in one piece, and so are
    the hippocampus, the uncus and the parahippocampal gyrus, with the lower third of the amygdala. From 4 to 5 cm is
    free; further back costs safety, and so does brain outside the temporal lobe. The atlas has one part for all the white
    matter of a hemisphere: a cell of it is the temporal lobe's if it lies nearer to that lobe's grey matter than to the
    insula, the other lobes or the deep nuclei; the next 4 mm of it is free. The uncus is no part of its own either: it is the medial side
    of the parahippocampal gyrus, in front.
    """
    from scipy.ndimage import distance_transform_edt as far
    x, y, z, V = H.x, H.y, H.z, H.side
    right = [p for p in H.atlas.parts if p['kind'] == 'brain' and not p['name'].lower().startswith('left') and ' left ' not in p['name'].lower()]
    part = lambda *keys: np.logical_or.reduce([H.mesh(p['name']) for p in right if any(k in p['name'].lower() for k in keys)])
    gyri, white = part(*TEMPORAL), part('cerebral white matter')
    hippo, para, amyg = part('hippocampus proper'), part('parahippocampal gyrus'), part('amygdala')
    gyri &= ~(hippo | para | amyg)
    deep = part(*GRAVE, *DEEP)
    others = deep | part('insula', 'frontal gyrus', 'orbital gyrus', 'straight gyrus', 'central gyrus', 'supramarginal', 'angular gyrus', 'cingulate')
    mine = gyri | hippo | para | amyg
    white &= ~(mine | others) & (far(~mine) < far(~others))
    lateral, mesial = gyri | white, hippo | para
    # The stem is cut through white matter that lies as near the insula: what is within 4 mm of the temporal lobe is free.
    stem = part('cerebral white matter') & ~mine & ~others & ~white & (far(~(mine | white)) * GRID['voxel'] <= 4)
    four, five = z > POLE - 40, z > POLE - 50
    low = amyg & (y < np.quantile(y[amyg], 1 / 3))
    uncus = para & four & (x > -22)
    # The bone: the temporal squama and the greater wing in front of it, below the Sylvian line, down to the middle fossa floor.
    P = H.L['pterion']
    dz, dy = V['dz'], V['dy']
    field = (dz > -46) & (dz < 4) & (dy > -30) & (dy < -2 + np.clip(-0.3 * (dz + 12), 0, 8))
    bone = field[:, :, None] & V['wall'] & H.bone('Right temporal bone', 'Sphenoid bone', 'Right parietal bone')
    near = dilate(field[:, :, None], 12)     # a centimetre round it
    print('  pterion', P.round(1), ' amygdala, lower third below y %.1f' % y[low].max())
    zones = [
        zone('craniotomy', 'Temporal craniotomy', 3, 0.70, SIDE, 'the temporal squama and the greater sphenoid wing below the pterion'),
        zone('lateral', 'Temporal lobe to 4 cm', 15, 0.9, None, 'superior, middle and inferior temporal and fusiform gyri with their white matter, back to 4 cm from the pole'),
        zone('hippocampus', 'Hippocampus', 8, 0.9, None, 'back to 4 cm from the temporal pole'),
        zone('parahippocampal', 'Parahippocampal gyrus', 5, 0.9, None, 'back to 4 cm from the temporal pole'),
        zone('uncus', 'Uncus', 5, 0.9, None, 'the medial side of the parahippocampal gyrus, in front'),
        zone('amygdala', 'Lower third of the amygdala', 4, 0.9, None, 'the rest of it may stay'),
    ]
    for q in zones[1:]:
        q['of'] = 'brain'
    masks = [bone, lateral & four, hippo & four, para & four & ~uncus, uncus, low]
    guards = [dict(id='lateral_back', title='Temporal lobe taken past 5 cm', of='brain', per_cm3=1, cap=15, mask=lateral & ~five),
              dict(id='mesial_back', title='Hippocampus or parahippocampal gyrus taken past 5 cm', of='brain', per_cm3=4, cap=12, mask=mesial & ~five)]
    skull = H.bone('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone') & near & (x < -12)
    allowed = skull | (H.owner == 0) & (((lateral | mesial | stem) & five) | amyg | deep | part('fornix', 'anterior commissure'))
    return dict(title='Temporal lobectomy', side='right', soft=True, drain=1, flap=dict(points=0, full_cm3=6.0),
                dura=dict(points=2, full_cm2=8.0), piece=dict(points=8, full_cm3=15.0),
                view=dict(az=88, el=6, target=[-30, 2, 12], dist=430), show=[], retract=['Sphenoid bone'],
                zones=zones, masks=masks, allowed=allowed, guards=guards)


# ---------------------------------------------------------------- vessels and nerves

FRONTOTEMPORAL = ('pterional', 'orbitozygomatic', 'temporal-lobectomy')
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
                # The inner ear lies in the bone, where the test above calls it outside the skull;
                # opening it costs the hearing and balance on that side.
                if p.get('tissue') == 'labyrinth':
                    c = 'major'
                # The lower cranial nerves are the far lateral approach's own, in the canal and out of it.
                if op == 'far-lateral' and 'neck part' not in low and group in ('CN IX Glossopharyngeal', 'CN X Vagus', 'CN XI Accessory', 'CN XII Hypoglossal'):
                    c = 'major'
                # The sinuses in the rim of the foramen magnum are divided as it is opened.
                if op == 'far-lateral' and ('marginal sinus' in low or 'occipital sinus' in low):
                    c = 'minor+'
                # The small branches that cross the rim and the zygoma are divided with the osteotomy.
                # Small vessels and nerves the operation does not display are not charged for (see `show`,
                # and what the viewer opens with: `startsOn` in src/main.js).
                if p.get('zone') == 'outside' or (p.get('zone') == 'orbit' and op != 'orbitozygomatic'):
                    c = 'free'
                if op == 'orbitozygomatic' and any(k in low for k in ('zygomatic', 'lacrimal', 'palpebral', 'infra-orbital', 'supra-orbital', 'supratrochlear', 'dorsal nasal')):
                    c = 'free'
            out[name] = c
    if op == 'temporal-lobectomy':
        soft_structures(H, out)
    return out


def soft_structures(H, out):
    """For an operation inside the brain: the arteries of the temporal pole are taken with it, and parts of the brain are graded too."""
    for p in H.atlas.parts:
        if p['kind'] == 'artery' and p['name'] in ('Right anterior temporal artery', 'Right polar temporal artery'):
            out[p['name']] = 'free'
        elif p['kind'] == 'brain':
            for name in filter(None, (p['name'], p.get('mirrorName'))):
                low = name.lower()
                if any(k in low for k in GRAVE):
                    out[name] = 'critical'
                elif any(k in low for k in DEEP):
                    out[name] = 'deep'
    for side in ('Left', 'Right'):
        assert side + ' optic tract' in out
        out[side + ' optic tract'] = 'critical'


def write_labels(id, label):
    flat = label.ravel()
    cut = np.flatnonzero(np.diff(flat)) + 1
    start = np.concatenate([[0], cut])
    run = np.diff(np.concatenate([start, [flat.size]]))
    (run.astype('<u4') << 8 | flat[start]).astype('<u4').tofile(os.path.join(OUT, id + '.bin'))


def widen():
    """Mark the bone of `wide` again in the fields as they are, and nothing else: no zone changes."""
    H = Head()
    m = wide(H)
    for id in FRONTOTEMPORAL:
        runs = np.fromfile(os.path.join(OUT, id + '.bin'), '<u4')
        label = np.repeat((runs & 255).astype(np.uint8), runs >> 8).reshape(H.G.shape)
        label[label == WIDE] = 0
        label[(label == 0) & m] = WIDE
        write_labels(id, label)
        print('%-20s %6.1f cm3 of bone more may be taken' % (id, (label == WIDE).sum() * H.G.voxel ** 3 / 1000))


def main(only=()):
    H = Head()
    os.makedirs(OUT, exist_ok=True)
    result = {}
    for id, make in (('pterional', pterional), ('orbitozygomatic', orbitozygomatic), ('far-lateral', far_lateral), ('temporal-lobectomy', temporal_lobectomy)):
        if only and id not in only:
            continue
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
        if not op.get('soft'):
            label[(H.owner == 0) & ~H.c1] = 0
        if id in FRONTOTEMPORAL:
            label[(label == 0) & wide(H)] = WIDE
        assert sum(op.get(k, {}).get('points', 0) for k in ('flap', 'whole', 'dura', 'piece')) + sum(q['points'] for q in op['zones']) == 50, 'the progress bar goes to 50'
        for q in op['zones'] + op['guards']:
            n = int((label == q['label']).sum())
            q['cells'] = n
            print('  %-34s label %2d %7d cells %6.2f cm3' % (q['title'], q['label'], n, n * H.G.voxel ** 3 / 1000))
        write_labels(id, label)
        op.update(id=id, grid={'size': [H.G.nx, H.G.ny, H.G.nz], 'voxel': H.G.voxel}, structures=structures(H, id))
        with open(os.path.join(OUT, id + '.json'), 'w') as f:
            json.dump(op, f, separators=(',', ':'))
        result[id] = (op, label)
    return H, result


if __name__ == '__main__':
    widen() if sys.argv[1:] == ['wide'] else main(sys.argv[1:])
