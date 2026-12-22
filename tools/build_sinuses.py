"""The air sinuses: frontal, sphenoid and maxillary sinuses and ethmoid cells, hollowed out of the skull.

BodyParts3D's skull is solid where its air sinuses should be (each maxilla has a small hollow in
front, open to the nose, and no more). This step cuts them, in the shapes they have on CT scans of
other people, fitted to this skull.

Sources, all CC BY 4.0:

- Sphenoid and maxillary sinuses: skull A0033 of MUG500+ (Li et al. 2021, Data in Brief 39:107524,
  doi:10.6084/m9.figshare.9616319), a head CT with the bone segmented at 0.52 x 0.52 x 0.75 mm.
- Frontal sinuses: skull A0034 of the same set. A0033's are small and in four parts.
- Ethmoid cells: scan P126 of NasalSeg (Zhang et al. 2024, Scientific Data 11:1329,
  doi:10.5281/zenodo.13893419), a sinus CT with its grey values, on which the thin septa show.

How they are made (make() below; run once, it writes tools/sinuses.obj, which is kept):

1.  Fit. Each scan's bone is laid on this skull's: moved, turned, scaled and sheared, then bent by a
    smooth B-spline, stiff enough (30 mm and more between its knots) to leave the sinuses their shape. The
    nose and ethmoid, the teeth and whatever lies deeper than 1.6 mm in this skull's bone are left
    out of the comparison: there this skull has no more to say.
2.  Room. A sinus stays inside the bone it belongs to, under a wall of WALL mm at the least on every
    side, so that no outer surface, canal or foramen changes and the optic canals, carotid grooves,
    sella and tooth sockets keep their bone. The front hollow of a maxilla counts as room.
    The nerves and vessels in the bone keep CLEAR mm to the air as well, and so stay in bone, but for the
    middle superior alveolar nerve: see ALVEOLAR.
3.  Shape. Of the scan's air in that room, what a ball of a few mm fits into: marrow spaces go. For
    the ethmoid the whole room inside its labyrinths is divided along the septa of the scan (a
    watershed of its grey values) into cells, 0.8 mm apart; cells under 170 mm3 join a neighbour.

What is not from a scan: the thickness of the walls, which are thicker than life (the lamina papyracea and
the ethmoid septa are 0.1 to 0.5 mm in the body, too thin for the 0.8 mm grid of the bone tools), and that
the sinuses are closed: their ostia are not modelled, but for the maxillary hiatus this skull has.
There is no mucosa and no nasal air space of its own.

At build time (main() below) the sinuses are cut out of the finished atlas: an inner surface is added
to the frontal, sphenoid and ethmoid, whose own points and triangles stay as they are; the
maxillary sinuses run into the hollow there is, so those two bones are cut (manifold3d).

    python3 tools/build_sinuses.py data                       last, once per atlas; needs numpy, manifold3d
    python3 tools/build_sinuses.py make data mug500 nasalseg  the fit; also scipy, scikit-image, SimpleITK

mug500 is a folder holding A0033.nrrd and A0034.nrrd, nasalseg one holding P126_img.nrrd and P126_seg.nrrd.
All positions are in viewer millimetres (X = patient left, Y = up, Z = anterior).
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402

OBJ = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sinuses.obj')
BONES = {'frontal': 'FJ6310', 'sphenoid': 'FJ6485', 'maxilla_right': 'FJ6468', 'maxilla_left': 'FJ6380', 'ethmoid': 'FJ6309'}
CREDIT = ('; air sinuses: MUG500+ (doi:10.6084/m9.figshare.9616319) and NasalSeg (doi:10.5281/zenodo.13893419), CC BY 4.0')
WALL = {'frontal': 1.4, 'sphenoid': 1.1, 'maxilla_right': 1.3, 'maxilla_left': 1.3, 'ethmoid': 0.7}   # mm of bone left

# The fit's box and grid: [x, y, z] in viewer mm.
LO, H, SHAPE = np.array([-50.25, -60.25, -0.25]), 0.5, (201, 241, 211)


# ---------------------------------------------------------------- build time

def load():
    """{'frontal' | 'sphenoid' | ...: (verts, faces)}, closed, facing out of the air; and the two nerves."""
    out, verts, cur = {}, [], None
    with open(OBJ) as f:
        for line in f:
            w = line.split()
            if line.startswith('v '):
                verts.append([float(c) for c in w[1:4]])
            elif line.startswith('o '):
                cur = out.setdefault(w[1], [])
            elif line.startswith('f '):
                cur.append([int(c) - 1 for c in w[1:4]])
    verts = np.array(verts)
    for k, f in out.items():
        used, at = np.unique(np.array(f), return_inverse=True)
        out[k] = verts[used], at.reshape(-1, 3)
    return out


def volume(v, f):
    return np.einsum('ij,ij->i', v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum() / 6000


def is_open(v, f):
    """Edges that are not shared by two triangles facing the same way."""
    _, f = BB.weld(v, f)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    n = f.max() + 1
    a, ca = np.unique(e[:, 0] * n + e[:, 1], return_counts=True)
    b = np.unique(e[:, 1] * n + e[:, 0])
    return int((ca > 1).sum() + len(np.setxor1d(a, b)))


def cut(bone, air):
    """Take the air out of a bone it opens out of."""
    import manifold3d as M
    solid = [M.Manifold(M.Mesh(v.astype(np.float32), f.astype(np.uint32))) for v, f in (BB.weld(*bone), BB.weld(*air))]
    for s in solid:
        assert s.status() == M.Error.NoError, s.status()
    left = max((solid[0] - solid[1]).decompose(), key=lambda s: s.volume()).to_mesh()   # without crumbs
    return np.asarray(left.vert_properties)[:, :3].astype(float), np.asarray(left.tri_verts).astype(np.int64)


def main(data):
    meta, buf = BB.read_atlas(data)
    assert 'sinuses' not in meta, 'the sinuses are cut already: once per atlas'
    P = {m['id']: m for m in meta['parts']}
    replace = {}
    for k, air in load().items():
        if k.startswith('alveolar'):
            replace[ALVEOLAR[k[9:]]] = air
            continue
        m = P[BONES[k]]
        v, f = BB.atlas_mesh(m, buf)
        was = volume(v, f)
        if k.startswith('maxilla'):
            v, f = cut((v, f), air)
        else:
            v, f = np.concatenate([v, air[0]]), np.concatenate([f, air[1][:, ::-1] + len(v)])
        assert len(v) < 65536 and not is_open(v, f), k
        replace[m['id']] = v, f
        print('  %-15s %5.1f ml of air, %5.1f ml of bone left of %.1f, %d points' % (m['name'], was - volume(v, f), volume(v, f), was, len(v)))
    meta['sinuses'] = 1
    if CREDIT not in meta['source']:
        meta['source'] += CREDIT
    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    assert not set(tints) & set(replace)
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = at
                at += h.write(tints[m['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('sinuses: %d parts, atlas %.1f MB' % (len(meta['parts']), at / 1e6))


# ---------------------------------------------------------------- make (run once)
# In the fit a point is (x, -z, y): the scans' own axes, left, back and up.

def ball(r):
    n = int(r / H) + 1
    return (np.mgrid[-n:n + 1, -n:n + 1, -n:n + 1] ** 2).sum(0) <= (r / H) ** 2


def skull(meta, buf):
    """This skull without the mandible and vertebrae, 0 or 1 on a grid of 0.8 mm."""
    import SimpleITK as K
    import build_layers as BL
    g = BB.Grid(np.array([-80, -75, -112.]), np.array([80, 112, 110.]), 0.8)
    a = np.zeros(g.shape, bool)
    for m in meta['parts']:
        if m['kind'] == 'bone' and 'mandib' not in m['name'].lower() and 'vertebra' not in m['name'].lower():
            a |= BL.filled([BB.atlas_mesh(m, buf)], g)
    i = K.GetImageFromArray(a.transpose(1, 2, 0)[:, ::-1].astype(np.float32))
    i.SetSpacing((g.h,) * 3)
    i.SetOrigin([float(g.lo[0] + g.h / 2), float(-(g.lo[2] + (a.shape[2] - 0.5) * g.h)), float(g.lo[1] + g.h / 2)])
    return i


def stage(fix, mask, mov, tx, start, smooth, count, steps):
    """One stage of a fit: tx is changed in place."""
    import SimpleITK as K
    R = K.ImageRegistrationMethod()
    R.SetMetricAsCorrelation()
    R.SetMetricSamplingStrategy(R.RANDOM)
    R.SetMetricSamplingPercentage(min(1., count / K.GetArrayViewFromImage(mask).size), 1)
    R.SetMetricFixedMask(mask)
    R.SetInterpolator(K.sitkLinear)
    if steps is None:
        R.SetOptimizerAsRegularStepGradientDescent(2., .02, 60)
        R.SetOptimizerScalesFromPhysicalShift()
    else:
        R.SetOptimizerAsLBFGSB(1e-5, steps, 5, int(steps * 1.4))
    if start is not None:
        R.SetMovingInitialTransform(start)
    R.SetInitialTransform(tx, True)
    R.Execute(K.SmoothingRecursiveGaussian(fix, smooth), K.SmoothingRecursiveGaussian(mov, smooth))
    return R.GetMetricValue()


def coarser(i, h, mask=False):
    import SimpleITK as K
    if not mask:
        i = K.SmoothingRecursiveGaussian(i, h * .45)
    return K.Resample(i, [int(a * b / h) for a, b in zip(i.GetSize(), i.GetSpacing())], K.Transform(),
                      K.sitkNearestNeighbor if mask else K.sitkLinear, i.GetOrigin(), (h,) * 3, i.GetDirection(), 0)


def crop(i, lo, hi):
    a, b = ([int(round((p - o) / s)) for p, o, s in zip(q, i.GetOrigin(), i.GetSpacing())] for q in (lo, hi))
    return i[a[0]:b[0], a[1]:b[1], a[2]:b[2]]


def counted(fix):
    """Where the two skulls are compared (see 1 above)."""
    import SimpleITK as K
    d = K.SignedMaurerDistanceMap(K.Cast(fix > .5, K.sitkUInt8), False, False, True)
    m = K.GetArrayFromImage(d > -1.6).astype(np.uint8)
    o, h = fix.GetOrigin(), fix.GetSpacing()[0]
    at = lambda p, k: max(0, int((p - o[k]) / h))
    m[at(-70, 2):at(-2, 2), at(-84, 1):at(-34, 1), at(-19, 0):at(19, 0)] = 0   # nose and ethmoid
    m[:at(-52, 2)] = 0                                                         # teeth
    e = K.GetImageFromArray(m)
    e.CopyInformation(fix)
    return e


def fitted(fix, part, bone, tx, knots, fine, smooth):
    """Lay a scan's bone on fix: tx (affine, a first guess), a bend of the whole, a finer one of `part`."""
    import SimpleITK as K
    mask = counted(fix)
    f, k, m = coarser(fix, 2.), coarser(mask, 2., True), coarser(bone, 2.)
    stage(f, k, m, tx, None, 4., 60000, None)
    a = stage(f, k, m, tx, None, 2., 60000, None)
    q = K.BSplineTransformInitializer(fix, knots, 3)
    b = stage(f, k, m, q, tx, 2., 60000, 20)
    both = K.CompositeTransform([tx, q])
    r = K.BSplineTransformInitializer(part, fine, 3)
    c = stage(part, counted(part), K.Resample(bone, part, both, K.sitkLinear, 0), r, None, smooth, 60000, 20)
    print('  correlation with this skull %.2f, bent %.2f, finer %.2f' % (-a, -b, -c))
    return K.CompositeTransform([tx, q, r])


def on_grid(scan, tx, outside):
    import SimpleITK as K
    ref = K.Image([SHAPE[0], SHAPE[2], SHAPE[1]], K.sitkFloat32)
    ref.SetSpacing((H,) * 3)
    ref.SetOrigin((LO[0] + H / 2, -(LO[2] + (SHAPE[2] - .5) * H), LO[1] + H / 2))
    return K.GetArrayFromImage(K.Resample(scan, ref, tx, K.sitkLinear, outside)).transpose(2, 0, 1)[:, :, ::-1]


def head(fix, path):
    """A MUG500+ skull (bone 0 or 1) on the grid. First guess: the vaults' boxes, 80 mm from the top down."""
    import SimpleITK as K
    raw = K.Cast(K.BinaryMedian(K.ReadImage(path), (1, 1, 0)), K.sitkFloat32)
    i = K.SmoothingRecursiveGaussian(raw, .7)
    bone = K.Resample(i, [int(a * b / .9) for a, b in zip(i.GetSize(), i.GetSpacing())], K.Transform(), K.sitkLinear,
                      i.GetOrigin(), (.9,) * 3, i.GetDirection(), 0)

    def vault(im):
        a = K.GetArrayViewFromImage(im) > .5
        top = im.TransformIndexToPhysicalPoint((0, 0, int(np.nonzero(a.sum((1, 2)) > 60)[0].max())))[2]
        k = im.TransformPhysicalPointToIndex((im.GetOrigin()[0], im.GetOrigin()[1], top - 1))[2]
        h, o = im.GetSpacing()[0], im.GetOrigin()
        q = np.argwhere(a[max(0, k - int(80 / h)):k].sum(0) > 6)
        lo, hi = np.percentile(q, 1, 0), np.percentile(q, 99, 0)
        return np.array([o[0] + (lo[1] + hi[1]) / 2 * h, o[1] + (lo[0] + hi[0]) / 2 * h, top]), (hi - lo) * h
    (cf, sf), (cm, sm) = vault(fix), vault(bone)
    tx = K.AffineTransform(3)
    tx.SetMatrix(np.diag([float(np.mean(sm / sf))] * 3).ravel().tolist())
    tx.SetCenter([float(c) for c in cf])
    tx.SetTranslation([float(c) for c in cm - cf])
    part = crop(fix, (-60, -108, -55), (60, -5, 70))
    return on_grid(raw, fitted(fix, part, bone, tx, [4, 4, 4], [4, 3, 4], 1.6), 0)


def face(fix, image, label):
    """A NasalSeg scan's Hounsfield units on the grid. First guess: the nasal cavities (labels 3 and 4)."""
    import SimpleITK as K
    raw = K.ReadImage(image, K.sitkFloat32)
    st = K.LabelShapeStatisticsImageFilter()
    st.Execute(K.Cast(K.ReadImage(label), K.sitkUInt8))
    nose = (np.array(st.GetCentroid(3)) + np.array(st.GetCentroid(4))) / 2
    tx = K.AffineTransform(3)
    tx.SetCenter((0., -60., -33.))
    tx.SetTranslation([float(a - o) for a, o in zip(nose, (0., -60., -33.))])
    part = crop(fix, (-52, -104, -62), (52, -4, 14))
    bone = coarser(K.IntensityWindowing(raw, 120, 520, 0, 1), .8)
    return on_grid(raw, fitted(part, part, bone, tx, [3, 3, 3], [4, 4, 3], 1.4), -3000)


def signed(m):
    from scipy import ndimage as N
    return (N.distance_transform_edt(~m) - N.distance_transform_edt(m)) * H


def big(m, least):
    """The pieces of m of `least` mm3 or more."""
    from scipy import ndimage as N
    lab, _ = N.label(m)
    s = np.bincount(lab.ravel()) * H ** 3
    s[0] = 0
    return (s >= least)[lab]


def sinus(key, air, own, deep, r, wide, least):
    """A field, below 0 in the sinus. own: the bone, deep: how far inside it, r: the ball that has to fit."""
    from scipy import ndimage as N
    room = deep > WALL[key]
    a = air & own & room & (np.abs(LO[0] + np.arange(SHAPE[0]) * H) < wide)[:, None, None]
    core = big(N.binary_opening(a, ball(r)), least)
    a = N.binary_propagation(core, mask=a & (N.distance_transform_edt(~core) * H < r * .75))
    if key.startswith('maxilla'):       # the sinus itself, not the hard palate or the frontal process
        core = big(N.binary_opening(a, ball(4.)), 2000)
        a = big(a & (N.distance_transform_edt(~core) * H < 3.5), 2000)
    a |= ~big(~a, 40) & room            # specks of noise standing in the air
    return np.maximum(N.gaussian_filter(signed(a), 1.) + .05, WALL[key] - deep)


def cells(hu, deep):
    from scipy import ndimage as N
    from skimage.measure import label
    from skimage.segmentation import watershed
    hu = N.gaussian_filter(hu.astype(np.float32).clip(-1000, 400), 1.)
    room = (deep > WALL['ethmoid']) & (np.abs(LO[0] + np.arange(SHAPE[0]) * H) > 3.2)[:, None, None]
    core = N.binary_opening(room, ball(2.1))            # not the turbinates and plates
    room = big(room & (N.distance_transform_edt(~core) * H < 1.6), 400)
    land = N.gaussian_filter(hu / 1400 - np.minimum(deep, 3) / 3 * .35, .7)
    lab = watershed(land, label((N.minimum_filter(land, size=7) == land) & room), mask=room)
    while True:
        s = np.bincount(lab.ravel()) * H ** 3
        s[0] = 1e9
        s[s == 0] = 1e9
        i = int(s.argmin())
        if s[i] >= 170:
            break
        m = lab == i
        q = np.bincount(np.append(lab[N.binary_dilation(m) & ~m], 0))
        q[0] = 0
        lab[m] = int(q.argmax()) if q.max() > 0 else 0
    f = np.full(SHAPE, 9., np.float32)
    ids = [i for i in np.unique(lab) if i]
    for i in ids:
        f = np.minimum(f, N.gaussian_filter(signed(lab == i), 1.) + .42)
    left = sum(np.argwhere(lab == i)[:, 0].mean() * H + LO[0] > 0 for i in ids)
    print('  ethmoid cells: %d right, %d left' % (len(ids) - left, left))
    return np.maximum(f, WALL['ethmoid'] - deep)


LOSS = 0.15     # mm the kept mesh may stray from the shape
CLEAR = 1.0     # mm from the nerves and vessels in the bone's own canals to the air
# The middle superior alveolar nerve ran through the middle of the solid maxilla. In the body it lies in the
# sinus's side wall, so its trunk is led there; its two twigs in the alveolar process stay (left side).
ALVEOLAR = {'left': 'FJ3957', 'right': 'FJ3991'}
TWIGS = [[(23.4, -51.4, 66.6), (22.7, -53.3, 70.0), (22.0, -55.0, 72.0), (21.4, -57.2, 74.4), (21.0, -59.3, 76.4), (20.4, -61.9, 78.8)],
         [(23.4, -51.4, 66.6), (23.9, -55.0, 67.6), (23.7, -57.7, 69.4), (23.4, -60.1, 71.2), (23.3, -62.8, 73.2)]]
TRUNK, RADIUS = [(27.2, -25.2, 53.8), (23.4, -51.4, 66.6)], 0.35


def spline(p):
    import build_stem
    return build_stem.spline(np.array(p, float))


def mirrored(p, side):
    return p if side == 'left' else p * [-1, 1, 1] - [1.3, 0, 0]


def course(side, field, deep, own, g):
    """The nerve's trunk in the wall round the sinus: the shortest way that is bone, rather to the side."""
    from scipy import ndimage as N
    from skimage.graph import route_through_array
    x = np.abs(LO[0] + np.arange(SHAPE[0]) * H + (0 if side == 'left' else .65))[:, None, None]
    out = N.distance_transform_edt(field < 0) * H - N.distance_transform_edt(field >= 0) * H    # + in the air
    cost = np.where((-out > .5) & own & (deep > .1), 1. + np.clip(38 - x, 0, 20) * .15, 400.)
    ends = [tuple(np.floor((mirrored(np.array(e, float), side) - g.lo) / H).astype(int)) for e in TRUNK]
    way, _ = route_through_array(cost, *ends, fully_connected=True, geometric=True)
    way = g.lo + (np.array(way) + .5) * H
    way[0], way[-1] = (mirrored(np.array(e, float), side) for e in TRUNK)
    c = N.gaussian_filter1d(np.pad(way, ((6, 6), (0, 0)), 'reflect', reflect_type='odd'), 1.6, axis=0)[6:-6]
    air = N.map_coordinates(out, ((c - g.lo) / H - .5).T, order=1)
    print('  %s middle superior alveolar nerve: %.0f mm, %.1f mm from the air at the least' % (side, np.linalg.norm(np.diff(c, axis=0), axis=1).sum(), -air.max()))
    return c[::2] if len(c) % 2 else np.concatenate([c[::2], c[-1:]])


def make(data, mug, nasal):
    from concurrent.futures import ThreadPoolExecutor
    from scipy import ndimage as N
    from scipy.spatial import cKDTree
    from skimage.measure import marching_cubes
    import manifold3d as M
    import build_layers as BL
    meta, buf = BB.read_atlas(data)
    assert 'sinuses' not in meta, 'needs the solid skull: an atlas from before this step'
    P = {m['id']: m for m in meta['parts']}
    g = BB.Grid(LO, LO + (np.array(SHAPE) - 1) * H - .01, H)
    assert g.shape == SHAPE
    every = np.zeros(SHAPE, bool)
    for m in meta['parts']:
        if m['kind'] == 'bone':
            every |= BL.filled([BB.atlas_mesh(m, buf)], g)
    keep = np.zeros(SHAPE, bool)        # what runs through the bone, but the nerves that get a new course
    for m in meta['parts']:
        if m['kind'] == 'bone' or m['id'] in ALVEOLAR.values():
            continue
        v, f = BB.atlas_mesh(m, buf)
        if (v.max(0) > g.lo).all() and (v.min(0) < g.lo + np.array(SHAPE) * H).all():
            keep |= BL.filled([(v, f)], g)
            at = np.floor((BL.samples(v, f, .3) - g.lo) / H).astype(int)
            keep[tuple(at[((at >= 0) & (at < SHAPE)).all(1)].T)] = True
    for side in ALVEOLAR:
        for twig in TWIGS:
            keep[tuple(np.floor((mirrored(spline(twig), side) - g.lo) / H).astype(int).T)] = True
    soft = N.distance_transform_edt(~keep) * H
    own, deep = {}, {}
    for k, i in BONES.items():
        e = BL.filled([BB.atlas_mesh(P[i], buf)], g)
        if k.startswith('maxilla'):     # with its front hollow
            shut = N.distance_transform_edt(N.distance_transform_edt(~every) * H <= 7) * H > 7
            e |= shut & ~every & (N.distance_transform_edt(~e) * H < 10.5)
        inner = N.distance_transform_edt(e) * H - H / 2
        face_ = BL.samples(*BB.atlas_mesh(P[i], buf), .3)       # the true surface: fissures finer than the grid count
        at = np.floor((face_ - g.lo) / H).astype(int)
        ok = ((at >= 0) & (at < SHAPE)).all(1)
        ok[ok] = inner[tuple(at[ok].T)] < 1.2                   # but not the front hollow's own wall
        near = np.argwhere((inner > 0) & (inner < 3))
        inner[tuple(near.T)] = np.minimum(inner[tuple(near.T)], cKDTree(face_[ok]).query(g.lo + (near + .5) * H)[0])
        own[k], deep[k] = e, np.minimum(inner, WALL[k] + soft - CLEAR).astype(np.float32)
    fix = skull(meta, buf)
    with ThreadPoolExecutor(3) as T:
        a, b, c = (T.submit(head, fix, os.path.join(mug, 'A0033.nrrd')), T.submit(head, fix, os.path.join(mug, 'A0034.nrrd')),
                   T.submit(face, fix, os.path.join(nasal, 'P126_img.nrrd'), os.path.join(nasal, 'P126_seg.nrrd')))
        a, b = (N.gaussian_filter(q.result(), .6) < .475 for q in (a, b))
        hu = c.result()
    with ThreadPoolExecutor(5) as T:
        jobs = {'frontal': T.submit(sinus, 'frontal', b, own['frontal'], deep['frontal'], 1.6, 40, 700),
                'sphenoid': T.submit(sinus, 'sphenoid', a, own['sphenoid'], deep['sphenoid'], 2.4, 23, 900),
                'ethmoid': T.submit(cells, hu, deep['ethmoid'])}
        jobs.update({k: T.submit(sinus, k, a, own[k], deep[k], 2.4, 60, 500) for k in ('maxilla_right', 'maxilla_left')})
        field = {k: j.result() for k, j in jobs.items()}
    import build_stem
    out, base = [], 0
    extra = {}
    for side, i in ALVEOLAR.items():
        k = 'maxilla_' + side
        c = course(side, field[k], deep[k], own[k], g)
        extra['alveolar_' + side] = build_stem.joined([build_stem.tube(q, RADIUS, 7) for q in [c] + [mirrored(spline(t), side)[::2] for t in TWIGS]])
    for k in BONES:
        f = np.where(big(field[k] < 0, 60) | (field[k] >= 0), field[k], .1)
        v, t = marching_cubes(f.astype(np.float32), 0.)[:2]
        v, t = BB.weld(LO + H / 2 + v * H, t)
        s = M.Manifold(M.Mesh(v.astype(np.float32), (t if volume(v, t) > 0 else t[:, ::-1]).astype(np.uint32)))
        assert s.status() == M.Error.NoError, s.status()
        s = s.simplify(LOSS).to_mesh()
        v, t = BB.weld(np.round(np.asarray(s.vert_properties)[:, :3].astype(float), 3), np.asarray(s.tri_verts).astype(np.int64))
        assert not is_open(v, t), k
        print('  %-14s %5.2f ml, %d triangles' % (k, volume(v, t), len(t)))
        extra[k] = v, t
    for k, (v, t) in extra.items():
        out += ['o ' + k] + ['v %.3f %.3f %.3f' % tuple(p) for p in v] + ['f %d %d %d' % tuple(q + base + 1) for q in t]
        base += len(v)
    with open(OBJ, 'w') as h:
        h.write("# The air sinuses fitted to Pterion's skull by tools/build_sinuses.py (see there for the sources, CC BY 4.0).\n"
                '# Viewer mm: X = patient left, Y = up, Z = anterior.\n' + '\n'.join(out) + '\n')


if __name__ == '__main__':
    if sys.argv[1:2] == ['make']:
        make(*sys.argv[2:5])
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else 'data')
