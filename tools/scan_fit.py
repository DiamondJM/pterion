#!/usr/bin/env python3
"""Measure the brain in data/ against MRI of real people, and work out tools/scan_fit.npz.

Usage:  python3 tools/scan_fit.py score data scans      how each structure compares with the scans
        python3 tools/scan_fit.py fit   data scans      makes tools/scan_fit.npz; data: straight from the
                                                        BodyParts3D meshes, by build_data.py alone
        python3 tools/scan_fit.py stem  data scans      makes tools/stem_fit.npz, for tools/build_stem.py; the scans
                                                        must have been laid on the model by one of the other two

Needs numpy, scipy, nibabel, SimpleITK and about 300 MB of scans, which it downloads into `scans` the first time.
Not part of the build: scan_fit.npz is kept in the repository. Run it only to measure, or to fit anew.

The scans are T1-weighted MPRAGE without contrast, 0.6 to 0.8 mm, of ten healthy adults, from four studies on OpenNeuro
(CC0): ds000224, the Midnight Scan Club (six people); ds004894 (two); ds002872; and ds004835 (at 7 tesla). Their
FreeSurfer segmentations are from OpenNeuro's own derivatives. Each brain is laid on the model's with an affine
transform (mutual information against a T1-like picture of the model), so sizes are at the model's scale: it is a large
head, about 8 % longer each way than the mean of the ten.

What goes into scan_fit.npz (viewer space):
  warp         the movement of the deep structures, 1/100 mm on a 2 mm grid. The signed distances to the caudate,
               putamen, pallidum, thalamus, hippocampus, amygdala, ventricles and the callosum at the midline are
               averaged over the ten scans and both sides, and the model's brought onto them by a smooth, one-to-one
               movement (`fit_warp`), nil at bone, dura, the trunks and nerves at the base, the brainstem, the
               cerebellum and the outside of the brain, and symmetric.
  hippocampus, accumbens, amygdala    signed distance (1/12 mm) to the average of the scans, left side
  arbor        the white matter of the cerebellum, 0.5 mm voxels, from one scan (ds000224, sub-MSC05), since an
               average has no branches: its cerebellum brought onto the model's, and its T1 cut at the level that
               gives the 22 % of white matter FreeSurfer finds
And into stem_fit.npz: the mean T1 of the ten about the brainstem, 200 = the white matter of each brainstem, 1 mm voxels,
the same on both sides; and how many of the ten have the fourth ventricle there (200 = all).
"""
import glob
import json
import os
import re
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
from scipy import ndimage as ndi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402

RAW = 'https://s3.amazonaws.com/openneuro.org/'
SEG = 'https://openneuro-derivatives.s3.amazonaws.com/fmriprep/%s-fmriprep/sourcedata/freesurfer/%s/mri/%s'
SCANS = [('ds000224', 'sub-MSC%02d' % i) for i in range(1, 7)] + [
    ('ds004894', 'sub-01'), ('ds004894', 'sub-02'), ('ds002872', 'sub-01'), ('ds004835', 'sub-01')]
ARBOR = 'ds000224_sub-MSC05'
WHITE = 100.0                         # FreeSurfer scales white matter to 110
LO, SHAPE = np.array([-80, -60, -104.0]), (160, 168, 200)     # the model's volume, 1 mm, X as Left
BOX = (slice(24, 136), slice(44, 132), slice(24, 164))        # the part of it that may move
NUC = (slice(84, 132), slice(44, 100), slice(60, 150))        # where the small nuclei are, left side
STIFF = 1.25                          # voxels of 2 mm: less folds space over, more leaves the thalamus low
G = '(thalamus|lateral genic|medial genic)'
# name, model's parts, FreeSurfer's labels: left and right
DEEP = [('caudate', '%s caudate', 11, 50), ('putamen', '%s putamen', 12, 51), ('pallidum', '%s globus', 13, 52),
        ('thalamus', '%s ' + G, 10, 49), ('hippocampus', '%s hippocampus', 17, 53), ('amygdala', '%s amygdala', 18, 54),
        ('lateral ventricle', '%s lateral ventricle', (4, 5, 31), (43, 44, 63))]
MORE = [('accumbens', '%s nucleus accumbens', 26, 58), ('cerebellum', '%s cerebellar', (7, 8), (46, 47)),
        ('cerebral white matter', '%s (cerebral white|internal capsule)', 2, 41),
        ('cerebellar white matter', '%s cerebellar white', 7, 46), ('insula', '%s insula', 1035, 2035),
        ('cortex', '%s .*(gyrus|insula|cuneus|lobule)', tuple(range(1001, 1036)), tuple(range(2001, 2036)))]
FIXED_NERVE = re.compile(r'CN (II|III|IV|V|VI|VII|VIII)\b')
FIXED_ARTERY = re.compile(r'internal carotid|basilar|\(M1\)|\(M2\)|\(P1\)|\(A1\)|anterior communicating|posterior communicating artery$', re.I)


def fetch(where):
    def one(job):
        url, path = job
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with urllib.request.urlopen(url, timeout=120) as r, open(path + '.part', 'wb') as h:
                h.write(r.read())
            os.rename(path + '.part', path)
    jobs = [(SEG % (d, s, f.replace('+', '%2B')), os.path.join(where, d + '_' + s, f)) for d, s in SCANS for f in ('T1.mgz', 'aparc+aseg.mgz')]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, jobs))
    return [os.path.join(where, d + '_' + s) for d, s in SCANS]


def model(data):
    """The model as a labelled volume, the names of the labels, and its parts."""
    meta, buf = BB.read_atlas(data)
    parts = []
    for m in meta['parts']:
        parts.append((m['name'], m) + BB.atlas_mesh(m, buf))
        if m.get('mirrorName'):
            parts.append((m['mirrorName'], m) + BB.atlas_mesh(m, buf, True))
    g = BB.Grid(LO, LO + np.array(SHAPE), 1.0)
    tissue = [p for p in parts if p[1]['kind'] in ('brain', 'ventricle')]

    def rank(p):
        t, n = p[1]['tissue'], p[0]
        return 1 if 'cerebral white' in n else 2 if t == 'grey' and 'half' not in n else 4 if t in ('nucleus', 'csf') else 3
    L, names = np.zeros(SHAPE, np.int16), ['']
    for p in sorted(tissue, key=rank):
        names.append(p[0])
        got = BB.solid(p[2], p[3], g)
        if got:
            BB.paint(L, got[0], got[1], len(names) - 1)
    return g, L, names, {p[0]: p[1]['tissue'] for p in tissue}, parts


def t1_like(L, names, tissue):
    def grey(n):
        t, n = tissue[n], n.lower()
        if t in ('csf', 'plexus'):
            return 25 if t == 'csf' else 45
        if t == 'white':
            return 110
        for pat, v in (('midbrain|pons|medulla|spinal', 95), ('pallidus', 98), ('hypothalam', 72), ('thalamus', 88), ('cerebellar', 80)):
            if re.search(pat, n):
                return v
        return 72
    return np.array([0] + [grey(n) for n in names[1:]], np.float32)[L]


ras = lambda a: np.flip(a.transpose(0, 2, 1), 0)            # noqa: E731  viewer (Left, Superior, Anterior) to scanner (R, A, S)
viewer = lambda a: np.flip(a, 0).transpose(0, 2, 1)         # noqa: E731  and back
sd = lambda m, most=8: np.clip(ndi.distance_transform_edt(~m) - ndi.distance_transform_edt(m), -most, most).astype(np.float32) if m.any() else np.full(m.shape, most, np.float32)  # noqa: E731


def register(folder, tmp):
    """Lay one scan on the model: writes its labels in the model's volume."""
    import nibabel as nib
    import SimpleITK as sitk
    sitk.ProcessObject.SetGlobalDefaultNumberOfThreads(2)
    out = os.path.join(folder, 'labels_on_model.nii.gz')
    if os.path.exists(out):
        return

    def read(f):
        im = nib.load(os.path.join(folder, f))
        p = os.path.join(folder, 'tmp.nii.gz')
        nib.save(nib.Nifti1Image(np.asarray(im.dataobj), im.affine), p)
        return sitk.ReadImage(p, sitk.sitkFloat32)
    t1, lab, fix = read('T1.mgz'), read('aparc+aseg.mgz'), sitk.ReadImage(tmp, sitk.sitkFloat32)
    moving = t1 * sitk.Cast(lab > 0, sitk.sitkFloat32)
    r = sitk.ImageRegistrationMethod()
    r.SetMetricAsMattesMutualInformation(48)
    r.SetMetricSamplingStrategy(r.REGULAR)
    r.SetMetricSamplingPercentage(0.25, 1)
    r.SetInterpolator(sitk.sitkLinear)
    r.SetShrinkFactorsPerLevel([4, 2, 1])
    r.SetSmoothingSigmasPerLevel([3, 1.5, 0.5])
    r.SetOptimizerAsRegularStepGradientDescent(1.0, 1e-4, 200)
    r.SetOptimizerScalesFromPhysicalShift()
    single = lambda t: t.GetNthTransform(0) if isinstance(t, sitk.CompositeTransform) else t   # noqa: E731
    r.SetInitialTransform(sitk.CenteredTransformInitializer(fix, moving, sitk.Euler3DTransform(), sitk.CenteredTransformInitializerFilter.MOMENTS))
    e = sitk.Euler3DTransform(single(r.Execute(fix, moving)))
    a = sitk.AffineTransform(3)
    a.SetMatrix(e.GetMatrix())
    a.SetTranslation(e.GetTranslation())
    a.SetCenter(e.GetCenter())
    r.SetInitialTransform(a)
    a = sitk.AffineTransform(single(r.Execute(fix, moving)))
    sitk.WriteTransform(a, os.path.join(folder, 'affine.tfm'))
    sitk.WriteImage(t1, os.path.join(folder, 't1.nii.gz'))
    sitk.WriteImage(lab, os.path.join(folder, 'labels.nii.gz'))
    sitk.WriteImage(sitk.Resample(lab, fix, a, sitk.sitkNearestNeighbor, 0.0), out)


def laid(data, scans):
    """The model, and the labels of every scan in its volume."""
    import nibabel as nib
    folders = fetch(scans)
    g, L, names, tissue, parts = model(data)
    A = np.eye(4)
    A[:3, 3] = [-(LO[0] + SHAPE[0] - 0.5), LO[2] + 0.5, LO[1] + 0.5]
    tmp = os.path.join(scans, 'model_t1.nii.gz')
    if not os.path.exists(tmp):         # scans stay where they were first laid, so that scores can be compared
        nib.save(nib.Nifti1Image(ras(t1_like(L, names, tissue)), A), tmp)
    with ProcessPoolExecutor(5) as pool:
        list(pool.map(register, folders, [tmp] * len(folders)))
    subs = [viewer(np.asarray(nib.load(os.path.join(f, 'labels_on_model.nii.gz')).dataobj)).astype(np.int16) for f in folders]
    return folders, g, L, names, parts, subs


def score(data, scans):
    _, _, L, names, _, subs = laid(data, scans)
    pick = lambda pat: np.isin(L, [i for i, n in enumerate(names) if n and re.match(pat, n, re.I)])   # noqa: E731
    dice = lambda a, b: 2 * (a & b).sum() / (a.sum() + b.sum())                                      # noqa: E731
    print('ml in the model; mean and SD of the scans; overlap (Dice) with them, and of them with each other; mm by which the centre is off (left, up, forward)')
    for name, pat, left, right in DEEP + MORE:
        for side, ids in (('Left', left), ('Right', right)):
            m, s = pick(pat % side), [np.isin(x, ids) for x in subs]
            v = np.array([x.sum() for x in s]) / 1000
            if not m.any():
                print('%-32s missing; %.2f' % (side + ' ' + name, v.mean()))
                continue
            c = np.array(ndi.center_of_mass(m)) - np.mean([ndi.center_of_mass(x) for x in s], 0)
            print('%-32s %6.1f  %6.1f +- %-5.1f %5.2f %5.2f   %s' % (side + ' ' + name, m.sum() / 1000, v.mean(), v.std(), np.mean([dice(m, x) for x in s]),
                                                                np.mean([dice(a, b) for a, b in zip(s, s[1:])]), c.round(1)))


def average(masks):
    """The shape between those of the masks, at the mean of their volumes, as a signed distance."""
    with ThreadPoolExecutor(6) as pool:
        d = np.mean(list(pool.map(sd, masks)), 0)
    n = int(np.mean([m.sum() for m in masks]))
    return d - np.partition(d.ravel(), n)[n]


def fit_warp(g, L, names, parts, subs):
    pick = lambda pat: np.isin(L, [i for i, n in enumerate(names) if n and re.match(pat, n, re.I)])   # noqa: E731
    X, Y, Z = np.meshgrid(*[LO[d] + np.arange(SHAPE[d]) + 0.5 for d in range(3)], indexing='ij', sparse=True)
    mirror = lambda a: a[::-1]                                                                       # noqa: E731
    M, T, W, slab_at = [], [], [], None
    for name, pat, left, right in DEEP:
        a, b = pick(pat % 'left'), pick(pat % 'right')
        if name == 'caudate':           # FreeSurfer leaves out its tail
            tail = (Z < -14) | ((Y < 20) & (Z < 6))
            a, b = a & ~tail, b & ~tail
        t = average([np.isin(s, left)[BOX] for s in subs] + [mirror(np.isin(s, right))[BOX] for s in subs])
        m = (sd(a[BOX]) + sd(mirror(b)[BOX])) / 2
        M += [m, mirror(m)]
        T += [t, mirror(t)]
        W += [1, 1]
    v3 = pick('third ventricle')
    M.append((sd(v3[BOX]) + sd(mirror(v3)[BOX])) / 2)
    T.append(average([x[BOX] for s in subs for x in (s == 14, mirror(s == 14))]))
    W.append(0.5)

    def slab(m):
        return np.repeat((m[77:83].mean(0) > 0.5)[None], SHAPE[0], 0)[BOX]
    slab_at = len(M)
    M.append(sd(slab(pick('corpus callosum'))))
    T.append(average([slab(np.isin(s, (251, 252, 253, 254, 255))) for s in subs]))
    W.append(1)
    # What stays where it is, and from it a rise to full freedom over 8 mm.
    still = np.zeros(SHAPE, bool)
    for name, m, v, f in parts:
        k = m['kind']
        if (k == 'bone' and m['group'] != 'Cervical spine') or (k == 'dura' and 'Falx' not in name) or (k == 'nerve' and FIXED_NERVE.search(m['group'])) \
                or (k == 'artery' and FIXED_ARTERY.search(name)):
            still[tuple(BB.surface_voxels(v, f, g).T)] = True
    still |= mirror(still)
    still |= ~ndi.binary_closing(np.pad(L > 0, 12), iterations=10)[12:-12, 12:-12, 12:-12]
    stem = pick('.*(pons|medulla|cerebellar|midbrain)')
    still |= stem | mirror(stem)
    free = np.clip((ndi.distance_transform_edt(~still) - 1) / 7, 0, 1)
    half = lambda a: a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2, a.shape[2] // 2, 2).mean((1, 3, 5)).astype(np.float32)   # noqa: E731
    M, T, free = [half(a) for a in M], [half(a) for a in T], half((free * free * (3 - 2 * free))[BOX])
    sh = free.shape
    ix = np.stack(np.meshgrid(*[np.arange(s) for s in sh], indexing='ij')).astype(np.float32)
    at = lambda a, p: ndi.map_coordinates(a, p, order=1, mode='nearest')                             # noqa: E731
    near = [w * np.exp(-(t / 4) ** 2) for w, t in zip(W, T)]
    near[slab_at] = near[slab_at] * (np.abs(ix[0] - (sh[0] - 1) / 2) < 2)
    u = np.zeros((3,) + sh, np.float32)          # from the scans' space to the model's, in voxels
    for it in range(240):
        F = np.zeros_like(u)
        for a, t, w in zip(M, T, near):
            q = at(a, ix + u)
            n = np.stack(np.gradient(q))
            F -= w * (q - t) * n / ((n ** 2).sum(0) + 0.15 * (q - t) ** 2 + 0.3)
        F = np.stack([ndi.gaussian_filter(c, max(1.2, 3 - it / 50)) for c in F]) * free
        F *= min(1.2, 0.5 / max(np.sqrt((F ** 2).sum(0)).max(), 1e-6))
        u = np.stack([at(c, ix + F) for c in u]) + F
        u = np.stack([ndi.gaussian_filter(c, STIFF) for c in u]) * np.clip(free * 4, 0, 1)
        r = u[:, ::-1].copy()
        r[0] *= -1
        u = (u + r) / 2
    w = np.zeros_like(u)                         # and the other way
    for _ in range(60):
        w = 0.5 * w - 0.5 * np.stack([at(c, ix + w) for c in u])
    for ax in range(3):                          # nothing at the edge of the volume
        k = np.arange(sh[ax])
        w = w * np.clip(np.minimum(k, k[::-1]) / 4, 0, 1).reshape([-1 if d == ax else 1 for d in range(3)])
    J = np.linalg.det(np.moveaxis(np.stack([np.stack(np.gradient(c)) for c in w]), (0, 1), (3, 4)) + np.eye(3))
    print('moves by up to %.1f mm; volume changes %.2f to %.2f times' % (2 * np.sqrt((w ** 2).sum(0)).max(), J.min(), J.max()))
    assert J.min() > 0.1, 'the movement folds space over: raise STIFF'
    return w * 2


def arbor(folder, L, names, tmp):
    """The white matter of one scan's cerebellum, brought onto the model's."""
    import SimpleITK as sitk
    fix = sitk.ReadImage(tmp)[:, :, :90]

    def image(a, like):
        o = sitk.GetImageFromArray(a.astype(np.float32))
        o.CopyInformation(like)
        return o
    here = ras(np.isin(L, [i for i, n in enumerate(names) if 'cerebellar' in n])).transpose(2, 1, 0)[:90]
    f = image(sd(here, 10), fix)
    first, lab = sitk.ReadTransform(os.path.join(folder, 'affine.tfm')), sitk.ReadImage(os.path.join(folder, 'labels.nii.gz'))
    first = sitk.AffineTransform(first.GetNthTransform(0) if isinstance(first, sitk.CompositeTransform) else first)
    there = sitk.Resample(image(np.isin(sitk.GetArrayFromImage(lab), (7, 8, 46, 47)), lab), f, first, sitk.sitkLinear)
    m = image(sd(sitk.GetArrayFromImage(there) > 0.5, 10), f)
    r = sitk.ImageRegistrationMethod()
    r.SetMetricAsMeanSquares()
    r.SetInterpolator(sitk.sitkLinear)
    r.SetOptimizerAsRegularStepGradientDescent(1, 1e-4, 150)
    r.SetOptimizerScalesFromPhysicalShift()
    r.SetShrinkFactorsPerLevel([2])
    r.SetSmoothingSigmasPerLevel([1])
    b = sitk.AffineTransform(3)
    b.SetCenter([0, -40, -19])
    r.SetInitialTransform(b)
    b = r.Execute(f, m)
    b = sitk.AffineTransform(b.GetNthTransform(0) if isinstance(b, sitk.CompositeTransform) else b)
    F, M = sitk.GetArrayFromImage(f), sitk.GetArrayFromImage(sitk.Resample(m, f, b, sitk.sitkLinear, 10.0))
    ix = np.stack(np.meshgrid(*[np.arange(q) for q in F.shape], indexing='ij')).astype(np.float32)
    u, w = np.zeros_like(ix), np.exp(-(F / 5) ** 2)
    for _ in range(60):
        q = ndi.map_coordinates(M, ix + u, order=1, mode='nearest')
        n = np.stack(np.gradient(q))
        d = q - F
        u += np.stack([ndi.gaussian_filter(c, 2.5) for c in -d * n / ((n ** 2).sum(0) + 0.3 * d * d + 0.2) * w])
        u = np.stack([ndi.gaussian_filter(c, 0.8) for c in u])
    field = sitk.GetImageFromArray(np.stack([-u[2], -u[1], u[0]], -1).astype(np.float64), isVector=True)
    field.CopyInformation(f)
    t = sitk.CompositeTransform(3)
    for x in (first, b, sitk.DisplacementFieldTransform(sitk.Cast(field, sitk.sitkVectorFloat64))):
        t.AddTransform(x)
    fine = sitk.Image([280, 190, 200], sitk.sitkFloat32)     # 0.5 mm; ITK's X and Y run to the right and back
    fine.SetSpacing([0.5] * 3)
    fine.SetOrigin([70, 90, -50])
    fine.SetDirection(fix.GetDirection())
    t1 = sitk.GetArrayFromImage(sitk.Resample(sitk.ReadImage(os.path.join(folder, 't1.nii.gz')), fine, t, sitk.sitkBSpline))
    own = np.isin(sitk.GetArrayFromImage(sitk.Resample(lab, fine, t, sitk.sitkNearestNeighbor)), (7, 8, 46, 47))
    white = (ndi.gaussian_filter(t1, 0.5) > WHITE) & own
    cc, _ = ndi.label(white)
    n = np.bincount(cc.ravel())
    n[0] = 0
    white = cc == n.argmax()
    low = sitk.GetArrayFromImage(sitk.Resample(image(here, fix), fine, sitk.Transform(), sitk.sitkNearestNeighbor)) > 0
    print('cerebellum: overlap with the model %.2f, %.0f%% white matter' % (2 * (own & low).sum() / (own.sum() + low.sum()), 100 * white.sum() / own.sum()))
    return np.flip(white.transpose(2, 0, 1), 0), np.array([70 - 0.5 * 279, -50, -90.0])


def fit(data, scans):
    if json.load(open(os.path.join(data, 'atlas.json'))).get('deep'):
        sys.exit('That atlas has been fitted already: give one that has only been through build_data.py.')
    folders, g, L, names, parts, subs = laid(data, scans)
    warp = fit_warp(g, L, names, parts, subs)
    q = lambda a: np.clip(np.round(a * 12), -127, 127).astype(np.int8)          # noqa: E731
    nuc = {n: q(average([np.isin(s, a)[NUC] for s in subs] + [np.isin(s, b)[::-1][NUC] for s in subs]))
           for n, _, a, b in DEEP + MORE if n in ('hippocampus', 'amygdala', 'accumbens')}
    tree, tree_lo = arbor(next(f for f in folders if f.endswith(ARBOR)), L, names, os.path.join(scans, 'model_t1.nii.gz'))
    np.savez_compressed(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scan_fit.npz'),
                        warp=np.round(warp * 100).astype(np.int16), warp_lo=LO + [b.start + 1 for b in BOX], warp_h=2.0,
                        nuc_lo=LO + [b.start + 0.5 for b in NUC], nuc_h=1.0,
                        arbor=np.packbits(tree), arbor_shape=tree.shape, arbor_lo=tree_lo, arbor_h=0.5, **nuc)


def stem(data, scans):
    import SimpleITK as sitk
    lo, n, h = np.array([-36.0, -46, -46]), (144, 164, 136), 0.5
    ref = sitk.Image(n[0], n[2], n[1], sitk.sitkFloat32)
    ref.SetSpacing([h] * 3)
    ref.SetOrigin([lo[0] + h / 2, -(lo[2] + n[2] * h) + h / 2, lo[1] + h / 2])

    def on(image, a):
        return sitk.GetArrayFromImage(sitk.Resample(image, ref, a, sitk.sitkLinear, 0.0))[:, ::-1].transpose(2, 0, 1)
    total, fourth = np.zeros(n), np.zeros(n)
    folders = sorted(f for f in glob.glob(os.path.join(scans, 'ds*')) if os.path.exists(os.path.join(f, 'affine.tfm')))
    for f in folders:
        a = sitk.ReadTransform(os.path.join(f, 'affine.tfm'))
        t1 = on(sitk.ReadImage(os.path.join(f, 't1.nii.gz'), sitk.sitkFloat32), a)
        labels = sitk.ReadImage(os.path.join(f, 'labels.nii.gz'), sitk.sitkFloat32)
        fourth += on(sitk.Cast(labels == 15, sitk.sitkFloat32), a) / len(folders)
        total += t1 / np.median(t1[on(sitk.Cast(labels == 16, sitk.sitkFloat32), a) > 0.95])
    m, fourth = (((k + k[::-1]) / 2).reshape(72, 2, 82, 2, 68, 2).mean((1, 3, 5)) for k in (total / len(folders), fourth))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stem_fit.npz')
    np.savez_compressed(out, t1=np.clip(m * 200, 0, 255).astype(np.uint8), v4=np.round(fourth * 200).astype(np.uint8), lo=lo, h=1.0)
    print('%s: %d scans' % (out, len(folders)))


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in ('score', 'fit', 'stem'):
        sys.exit(__doc__)
    {'score': score, 'fit': fit, 'stem': stem}[sys.argv[1]](sys.argv[2], sys.argv[3])
