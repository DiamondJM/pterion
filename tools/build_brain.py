#!/usr/bin/env python3
"""Fit the parts of the brain together, hollow out the ventricles, and clear the vessels that run
through brain tissue.

Usage:  python3 tools/build_brain.py source-meshes data      (after tools/build_data.py and build_deep.py)

Needs numpy, scipy and pyfqmr. Rewrites the brain and ventricle parts in data/atlas.bin and
data/atlas.json in place and leaves every other part as it is. It always starts again from the
BodyParts3D meshes, so it can be run more than once.

The dataset's gyri, white matter, deep nuclei and ventricles were modelled separately. They
overlap in places and leave gaps of a millimetre or more elsewhere: on a cut there is empty space
between cortex and white matter, round the internal capsule, the lentiform nucleus and the
thalamus, and the caudate and the lateral ventricle overlap by a third of the caudate. This
script puts every part in one labelled volume (0.5 mm voxels) and works on that:

1.  Overlaps. Where two parts claim a voxel the more specific one keeps it (PRIORITY): deep
    nuclei over the commissures over cortex over the cerebral white matter, as the viewer's cut
    colours already layered them. Parts of equal priority split their overlap down the middle;
    that is what sets the wall between the caudate and the lateral ventricle, which on the MNI
    ICBM152 template lies between the two meshes.
2.  Vessels. The arteries of the surface are first led through the fissures and sulci (tools/courses.py): they
    came through the opercula and the white matter of the temporal lobe. Round those of the middle cerebral
    artery the fold they lie in opens by half a millimetre, unless they are within CONVEX of the dura of the
    vault, where build_layers.py sees to them; and where that reaches white matter, cortex goes in between
    (`lined`), so that pia covers the wall of every such space.
    The vessel meshes come from another model and run through brain tissue in places:
    the pericallosal arteries lie in the bottom edge of the cingulate gyrus, the internal
    cerebral veins in the top of the thalami. Each vessel in CARVE, with half a millimetre round
    it, is taken out of the brain, which leaves it in a groove of open space (the callosal
    sulcus, the velum interpositum): none of them lies more than 3 mm deep. Perforating arteries,
    which do run inside the brain, are left in it. Every other cisternal vessel, the cranial
    nerves, the falx and the tentorium are barriers: brain does not grow over or towards them.
3.  Gaps. Each empty voxel is assigned to its nearest part A. A line from A's nearest point
    through the voxel is followed until it reaches another part B. If A and B are a pair that
    touch in a real brain (RULES) and the gap between them is narrow enough, the voxel is filled:
    with whichever of the two is nearer, or with the white matter where cortex meets white
    matter (the gyri in this dataset are thicker than real cortex, the white matter cores
    thinner), and never with a ventricle (ventricles keep their size; their walls come to meet
    them). Sulci (cortex against cortex), cisterns and fissures are left open. This runs twice,
    and then any closed pocket of empty space that is not a sulcus is filled. Where the two
    lateral ventricles meet through holes in the dataset's septum pellucidum, septum fills in.
    The space the choroid plexus and the vessels on the ventricle walls leave (VENTRICULAR) becomes
    ventricle, so each ventricle is one closed body that meets its walls.
4.  Scans. What ten T1-weighted MRI scans show and the dataset does not (`by_scans`; see tools/scan_fit.py).
    The hippocampus takes its measured size, mostly from the temporal horn, which is a slit in life. The nucleus
    accumbens joins caudate and putamen below. The gyri, which held their own white matter, keep a ribbon of
    cortex as thick as was measured in each (THICK), along every face that looks on to a sulcus or another gyrus;
    what lies deeper joins the white matter. The claustrum is a sheet between insula and putamen. The cerebellum
    gets its white matter, which branches into the folia (the arbor vitae), from one of the scans.
5.  Surfaces. The volume becomes one set of surfaces, each face lying between two labels, so
    neighbouring parts share their vertices exactly. The surfaces are smoothed, then thinned
    one shared patch at a time with the edges where three parts meet held still, so the parts
    still fit after thinning.

The ventricles stay as their own parts, now with walls that coincide with the brain around them;
the viewer does not fill their cut faces (see TISSUE in src/main.js), so a cut through them opens
into an empty cavity. The small parts listed in NESTED (hypothalamic nuclei, red nucleus,
substantia nigra, colliculi and the like, the pituitary, the choroid plexus) are left as they were.

Viewer space: X = patient left, Y = superior, Z = anterior, mm.
"""
import json
import os
import re
import struct
import sys
import time

import numpy as np
try:
    from scipy import ndimage as ndi
    from scipy.spatial import cKDTree
except ImportError:   # build_layers.py uses some of what is here, and needs only numpy
    ndi = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import build_data as B  # noqa: E402
import build_deep as D  # noqa: E402  where MRI of real people has the deep structures
if ndi:
    import courses  # noqa: E402

VOXEL = 0.5        # mm
CARVE_MARGIN = 1   # voxels of clearance round a carved vessel
CARVE_DEPTH = 3.0  # mm: a vessel deeper in the brain than this is not carved out (a perforator)
REACH = 6.0        # mm: an empty voxel further than this from tissue is never filled
MAX_VERTS = 64000  # per part: indices are Uint16
SMOOTH_SIGMA = 0.75  # mm: the reach of the label smoothing (step 3, end)
SMOOTH_KEEP = 0.75   # a part left with less than this share of its voxels keeps them all

# ---------------------------------------------------------------- which part is what

# Parts kept as they are: small structures nested in or hanging off a larger one.
NESTED = re.compile(
    r'hypothalam(ic|us) nucleus|nucleus of hypothalamus|preoptic|supraoptic|suprachiasmatic|'
    r'periventricular nucleus|red nucleus|substantia nigra|colliculus|mammill|pituitary|pineal|'
    r'habenula|stria medullaris|tuber cinereum|posterior commissure|choroid plexus|spinal cord', re.I)


def classify(name, kind):
    """Class of a brain or ventricle part, or None for one left as it is."""
    n = name.lower()
    if NESTED.search(n):
        return None
    if kind == 'ventricle':
        return 'V'
    for pat, c in (('cerebral white matter', 'WM'), ('corpus callosum', 'CC'),
                   ('internal capsule|anterior commissure', 'W'), ('fornix|septum', 'W4'),
                   ('hippocampus|amygdala', 'L'),
                   ('caudate|putamen|pallidus|thalamus|subthalamic|geniculate', 'N'),
                   ('midbrain|pons|medulla', 'B'), ('cerebell', 'Cb')):
        if re.search(pat, n):
            return c
    return 'C'  # a gyrus


CLASSES = ['WM', 'CC', 'W', 'W4', 'C', 'L', 'N', 'B', 'Cb', 'V', 'X']   # X: vessel, nerve or dura
PRIORITY = {'WM': 1, 'C': 2, 'CC': 3, 'W': 3, 'W4': 4, 'L': 4, 'N': 4, 'B': 4, 'Cb': 4, 'V': 4}

# Pairs of classes that touch in a real brain: the widest gap (mm) closed between them, and who
# fills it. near: the nearer part; white: the white matter; notV: the part that is not a
# ventricle; wm: the cerebral white matter of that side (for cortex against a deep nucleus).
WHITE = ['WM', 'CC', 'W', 'W4']
RULES = [
    (['WM', 'W'], ['WM', 'W', 'CC', 'W4'], 10, 'near'), ('CC', 'W4', 10, 'near'), ('W4', 'W4', 4, 'near'),
    (['WM', 'W'], 'C', 9, 'white'), ('W4', 'C', 6, 'white'), ('CC', 'C', 6, 'near'),
    (['WM', 'W', 'W4'], 'L', 6, 'near'), (['WM', 'W', 'CC'], 'N', 10, 'near'), ('W4', 'N', 4, 'near'),
    (['WM', 'W'], 'B', 6, 'near'), (WHITE, 'V', 10, 'notV'),
    ('N', 'N', 6, 'near'), ('N', 'B', 6, 'near'), ('N', 'V', 10, 'notV'),
    ('L', 'V', 8, 'notV'), ('L', 'C', 4, 'near'),
    ('B', 'B', 1.5, 'near'), ('B', 'V', 8, 'notV'), ('B', 'Cb', 3, 'near'),
    ('Cb', 'V', 6, 'notV'), ('Cb', 'Cb', 3, 'near'),
]
# Particular parts that meet across white matter the dataset leaves out: the extreme and
# external capsules between insula and putamen, the sublenticular white matter over the amygdala.
PAIR_RULES = [
    ('{s} insula', '{s} putamen', 8, 'wm'),
    ('{s} amygdala', '{s} putamen', 5, 'wm'),
    ('{s} amygdala', '{s} globus pallidus', 5, 'wm'),
]

# Vessels taken out of the brain (see the docstring), by group, then by name.
CARVE_GROUPS = {'Circle of Willis', 'Internal carotid artery', 'Anterior cerebral artery',
                'Posterior cerebral artery', 'Vertebrobasilar system', 'Deep cerebral veins'}
CARVE_NAMES = re.compile(r'(sphenoid|insular) part of .*middle cerebral|inferior sagittal sinus|straight sinus', re.I)
BARRIER_GROUPS = {'Middle cerebral artery', 'Cortical veins'}
# The small veins and arteries on the surface of the brainstem lie on it without grooving it: barriers, not carved.
SURFACE_VEINS = re.compile(r'(medullary|pontine|pontomesencephalic|mesencephalic|lateral recess) vein|pontine artery', re.I)
# Vessels that lie in a ventricle or under its lining, and the choroid plexus: the space they leave
# becomes ventricle (step 3), so the ventricle meets its wall rather than a gutter with no wall.
VENTRICULAR = re.compile(r'choroid plexus|choroid vein|choroidal artery|septum pellucidum|vein of .*caudate|'
                         r'thalamostriate', re.I)
VENT_REACH = 4.0   # mm a ventricle reaches along such a vessel's channel
# Mean thickness of the cortex of each gyrus (mm) in ten people, by FreeSurfer; and how much larger this brain is.
THICK = [('superior frontal', 2.66), ('middle frontal', 2.38), ('inferior frontal', 2.54), ('precentral', 2.57),
         ('orbital', 2.55), ('straight', 2.34), ('postcentral', 2.14), ('precuneus', 2.39), ('superior parietal', 2.21),
         ('angular', 2.43), ('supramarginal', 2.53), ('superior temporal', 2.82), ('middle temporal', 2.72),
         ('inferior temporal', 2.65), ('fusiform', 2.61), ('parahippocampal', 2.80), ('cuneus', 1.89), ('lingual', 1.95),
         ('occipital', 2.11), ('cingulate', 2.35), ('insula', 2.83)]
LARGER = 1.08
CONVEX = 6.0          # mm from the dura of the vault: an artery nearer to it than this lies on the outside of the brain
LINING = 2.6          # mm of cortex between the space of an artery and the white matter
POLE = 12.0           # mm from the middle cerebral artery, within which bare white matter in the fissure gets cortex
PERFORATED = 21.0     # mm from the midline, further out than this
CLAUSTRUM = 0.9       # mm thick
SLIT = 1.2            # mm: how far the temporal horn stands off the hippocampus and the plexus in it
HORN = (24.0, -16.0)  # it is what of the lateral ventricle lies below this height and in front of this
CAPSULES = 6.5        # mm: it is looked for where insula and putamen are no further apart than this
# Parts the dataset has not got: id, name, group, tissue, class
ADDED = [('SCN-%s-%s' % (k, s[0]), n % s, g, t, c) for s in ('Left', 'Right') for k, n, g, t, c in (
    ('ACC', '%s nucleus accumbens', 'Basal ganglia', 'nucleus', 'N'), ('CLA', '%s claustrum', 'Basal ganglia', 'nucleus', 'N'),
    ('CWM', '%s cerebellar white matter', 'Cerebellum', 'white', 'Cb'))]

PERFORATOR = re.compile(r'central branch|striate|thalamoperforat|thalamogeniculate|thalamotuberal|'
                        r'hypothalamic branch|mammillary artery|perforat', re.I)
NOT_BRAIN = re.compile(r'meningeal|cavernous|clivus|tentorial|petrous|caroticotympanic|neck part|'
                       r'extracranial|cervical|ophthalmic', re.I)


# ---------------------------------------------------------------- input and output

def read_atlas(data):
    meta = json.load(open(os.path.join(data, 'atlas.json')))
    buf = open(os.path.join(data, 'atlas.bin'), 'rb').read()
    return meta, buf


def atlas_mesh(m, buf, mirror=False):
    v = np.frombuffer(buf, '<f4', m['vCount'] * 3, m['vOff']).reshape(-1, 3).astype(np.float64)
    f = np.frombuffer(buf, '<u2', m['iCount'], m['iOff']).reshape(-1, 3).astype(np.int64)
    if mirror:
        v = v * [-1, 1, 1]
        f = f[:, [0, 2, 1]]
    return v, f


def to_viewer(verts):
    ox, oy, oz = B.ORIGIN
    v = np.asarray(verts, np.float64)
    return D.moved(np.stack([v[:, 0] - ox, v[:, 2] - oz, -(v[:, 1] - oy)], 1))


def rewritten(meta, buf, replace):
    """The atlas's geometry again, with that of the parts in replace (id -> (verts, faces))."""
    blob = bytearray()
    for m in meta['parts']:
        while len(blob) % 4:
            blob.append(0)
        if m['id'] in replace:
            v, f = replace[m['id']]
            vb = np.asarray(v, '<f4').tobytes()
            ib = np.asarray(f, '<u2').tobytes()
            m['vCount'], m['iCount'] = len(v), 3 * len(f)
        else:
            vb = buf[m['vOff']:m['vOff'] + 12 * m['vCount']]
            ib = buf[m['iOff']:m['iOff'] + 2 * m['iCount']]
        m['vOff'] = len(blob)
        blob += vb
        m['iOff'] = len(blob)
        blob += ib
    return bytes(blob)


def write_atlas(data, meta, buf, replace):
    blob = rewritten(meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'wb') as f:
        f.write(blob)
    with open(os.path.join(data, 'atlas.json'), 'w') as f:
        json.dump(meta, f, separators=(',', ':'))
    return len(blob)


# ---------------------------------------------------------------- voxels

class Grid:
    def __init__(self, lo, hi, h):
        self.h = h
        self.lo = np.floor(np.asarray(lo, float) / h) * h
        self.shape = tuple(int(np.ceil((hi[i] - self.lo[i]) / h)) for i in range(3))


def weld(verts, faces, tol=1e-4):
    """Merge coincident vertices (the dataset repeats them along seams) and drop degenerate faces."""
    q = np.round(verts / tol).astype(np.int64)
    _, idx, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    f = inv.reshape(-1)[faces]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    return verts[idx], f


def surface_voxels(verts, faces, g):
    """Every voxel a triangle passes through, by sampling each triangle finer than a voxel."""
    A, Bv, C = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    L = np.maximum.reduce([np.linalg.norm(Bv - A, axis=1), np.linalg.norm(C - Bv, axis=1),
                           np.linalg.norm(A - C, axis=1)])
    n = np.clip(np.ceil(L / (g.h * 0.4)).astype(int), 1, 200)
    out = []
    for k in np.unique(n):
        sel = n == k
        a, b, c = A[sel], Bv[sel], C[sel]
        u, w = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing='ij')
        m = (u + w) <= k
        u, w = u[m] / k, w[m] / k
        pts = a[:, None] + (b - a)[:, None] * u[None, :, None] + (c - a)[:, None] * w[None, :, None]
        out.append(np.floor((pts.reshape(-1, 3) - g.lo) / g.h).astype(np.int64))
    ijk = np.concatenate(out)
    return ijk[np.all((ijk >= 0) & (ijk < g.shape), axis=1)]


def crossing_parity(verts, faces, g, lo, shape):
    """Inside of a closed mesh, by the parity of surface crossings along x, in a sub-box."""
    nx, ny, nz = shape
    P = (verts - (g.lo + lo * g.h)) / g.h - 0.5
    P[:, 1] += 1.234567e-4  # keep sample columns off vertices and edges
    P[:, 2] += 2.345671e-4
    A, Bv, C = P[faces[:, 0]], P[faces[:, 1]], P[faces[:, 2]]
    ymin = np.ceil(np.minimum(np.minimum(A[:, 1], Bv[:, 1]), C[:, 1])).astype(int)
    ymax = np.floor(np.maximum(np.maximum(A[:, 1], Bv[:, 1]), C[:, 1])).astype(int)
    zmin = np.ceil(np.minimum(np.minimum(A[:, 2], Bv[:, 2]), C[:, 2])).astype(int)
    zmax = np.floor(np.maximum(np.maximum(A[:, 2], Bv[:, 2]), C[:, 2])).astype(int)
    ny_, nz_ = np.maximum(ymax - ymin + 1, 0), np.maximum(zmax - zmin + 1, 0)
    cnt = ny_ * nz_
    keep = np.nonzero(cnt > 0)[0]
    tri = np.repeat(keep, cnt[keep])
    local = np.arange(len(tri)) - np.repeat(np.cumsum(cnt[keep]) - cnt[keep], cnt[keep])
    jj = ymin[tri] + local // nz_[tri]
    kk = zmin[tri] + local % nz_[tri]
    a, b, c = A[tri], Bv[tri], C[tri]

    def edge(p, q):
        return (q[:, 1] - p[:, 1]) * (kk - p[:, 2]) - (q[:, 2] - p[:, 2]) * (jj - p[:, 1])
    e0, e1, e2 = edge(a, b), edge(b, c), edge(c, a)
    area = e0 + e1 + e2
    ins = (((e0 >= 0) & (e1 >= 0) & (e2 >= 0)) | ((e0 <= 0) & (e1 <= 0) & (e2 <= 0))) & (area != 0)
    tri, jj, kk, e0, e1, e2, area = tri[ins], jj[ins], kk[ins], e0[ins], e1[ins], e2[ins], area[ins]
    x = (A[tri, 0] * e1 + Bv[tri, 0] * e2 + C[tri, 0] * e0) / area
    ok = (jj >= 0) & (jj < ny) & (kk >= 0) & (kk < nz)
    ii = np.clip(np.ceil(x[ok]).astype(int), 0, nx)
    count = np.zeros((nx + 1, ny, nz), np.uint8)
    np.add.at(count, (ii, jj[ok], kk[ok]), 1)
    return (np.cumsum(count, axis=0, dtype=np.uint8)[:nx] & 1).astype(bool)


def solid(verts, faces, g):
    """(lo corner, boolean sub-volume) of the voxels inside or on a mesh."""
    v, f = weld(verts, faces)
    s = surface_voxels(v, f, g)
    if not len(s):
        return None
    lo = np.maximum(s.min(0) - 1, 0)
    hi = np.minimum(s.max(0) + 2, g.shape)
    m = crossing_parity(v, f, g, lo, tuple(hi - lo))
    m[tuple((s - lo).T)] = True
    return lo, m


def paint(vol, lo, m, value):
    sl = tuple(slice(lo[d], lo[d] + m.shape[d]) for d in range(3))
    vol[sl][m] = value


# ---------------------------------------------------------------- growing into the gaps

def rule_tables():
    ci = {c: i for i, c in enumerate(CLASSES)}
    gap = np.zeros((len(CLASSES),) * 2, np.float32)
    how = np.zeros((len(CLASSES),) * 2, np.int8)
    code = {'near': 1, 'white': 2, 'notV': 3, 'wm': 4}
    for a, b, g, r in RULES:
        for x in (a if isinstance(a, list) else [a]):
            for y in (b if isinstance(b, list) else [b]):
                for p, q in ((x, y), (y, x)):
                    gap[ci[p], ci[q]] = g
                    how[ci[p], ci[q]] = code[r]
    return ci, gap, how, code


def grow(L, cls, names, h, forced=None):
    """One pass of step 3 of the docstring. Returns the new volume and the nearest-label map."""
    ci, GAP, HOW, code = rule_tables()
    lab_cls = np.array([-1] + [ci[c] for c in cls], np.int8)
    white = [ci[c] for c in WHITE]
    empty = L == 0
    d, ind = ndi.distance_transform_edt(empty, sampling=h, return_indices=True)
    P1 = L[ind[0], ind[1], ind[2]]
    wm = np.isin(L, [i + 1 for i, c in enumerate(cls) if c == 'WM'])
    iwm = ndi.distance_transform_edt(~wm, sampling=h, return_distances=False, return_indices=True)
    WM1 = L[iwm[0], iwm[1], iwm[2]]
    del iwm
    cand = np.nonzero(empty & (d <= REACH))
    n = len(cand[0])
    X = np.stack(cand, 1).astype(np.float32)
    away = X - np.stack([ind[k][cand] for k in range(3)], 1).astype(np.float32)
    del ind
    away /= np.maximum(np.linalg.norm(away, axis=1, keepdims=True), 1e-6)
    p1, d1 = P1[cand], d[cand]
    partner = np.zeros(n, np.int16)
    beyond = np.full(n, np.inf, np.float32)
    open_ = np.zeros(n, bool)
    active = np.ones(n, bool)
    s = 0.5
    while active.any() and s * h <= REACH + 0.01:
        a = np.nonzero(active)[0]
        q = np.rint(X[a] + away[a] * s).astype(np.int64)
        inb = np.all((q >= 0) & (q < np.array(L.shape)), 1)
        open_[a[~inb]] = True
        active[a[~inb]] = False
        a, q = a[inb], q[inb]
        lab = P1[q[:, 0], q[:, 1], q[:, 2]]
        far = d[q[:, 0], q[:, 1], q[:, 2]] > REACH
        open_[a[far]] = True
        active[a[far]] = False
        hit = (~far) & (lab != p1[a])
        partner[a[hit]] = lab[hit]
        beyond[a[hit]] = s * h
        active[a[hit]] = False
        s += 0.5
    width = 2 * (d1 + beyond)
    ca = lab_cls[p1]
    cb = np.where(partner > 0, lab_cls[partner], 0)
    g, r = GAP[ca, cb].copy(), HOW[ca, cb].copy()
    # particular pairs
    index = {nm.lower(): i + 1 for i, nm in enumerate(names)}
    for side in ('left', 'right'):
        for x, y, gg, rr in PAIR_RULES:
            i, j = index.get(x.format(s=side)), index.get(y.format(s=side))
            if i and j:
                m = ((p1 == i) & (partner == j)) | ((p1 == j) & (partner == i))
                g[m], r[m] = gg, code[rr]
    ok = (partner > 0) & ~open_ & (r > 0) & (width <= g)
    new = np.zeros(n, np.int16)
    m = ok & (r == 1)
    new[m] = p1[m]
    m = ok & (r == 2)
    new[m] = np.where(np.isin(ca[m], white), p1[m], partner[m])
    m = ok & (r == 3)
    new[m] = np.where(ca[m] == ci['V'], partner[m], p1[m])
    m = ok & (r == 4)
    new[m] = WM1[tuple(c[m] for c in cand)]
    if forced is not None:
        fm = forced[cand]
        new[fm] = p1[fm]
    out = L.copy()
    out[cand] = np.where(new > 0, new, out[cand])
    if forced is not None:
        rest = forced & (out == 0)
        out[rest] = P1[rest]
    print('  grow: %d empty voxels within reach, %d filled' % (n, (new > 0).sum()))
    return out, P1


def fill_pockets(L, cls, P1):
    """Fill closed pockets of empty space, except those walled almost entirely by cortex (sulci)."""
    ci = {c: i for i, c in enumerate(CLASSES)}
    lab_cls = np.array([-1] + [ci[c] for c in cls], np.int8)
    lab, nl = ndi.label(L == 0)
    faces = [lab[0], lab[-1], lab[:, 0], lab[:, -1], lab[:, :, 0], lab[:, :, -1]]
    pocket = np.ones(nl + 1, bool)
    pocket[0] = False
    pocket[np.unique(np.concatenate([f.ravel() for f in faces]))] = False
    pm = pocket[lab]
    del lab
    plab, n = ndi.label(pm)
    walls = np.zeros((n + 1, 2), np.int64)   # contacts with cortex, with anything else
    for ax in range(3):
        for sh in (1, -1):
            nbr = np.roll(L, sh, axis=ax)
            m = (plab > 0) & (nbr > 0)
            np.add.at(walls, (plab[m], (lab_cls[nbr[m]] != ci['C']).astype(int)), 1)
    sulcus = walls[:, 1] < 0.25 * walls.sum(1)
    sulcus[0] = True
    pm &= ~sulcus[plab]
    out = L.copy()
    out[pm] = P1[pm]
    print('  pockets: %d, %d left open as sulci, %d voxels filled' % (n, sulcus[1:].sum(), pm.sum()))
    return out


def close_gaps(L, cls, names, h, contested):
    L, P1 = grow(L, cls, names, h, forced=contested)
    L, P1 = grow(L, cls, names, h)
    return fill_pockets(L, cls, P1)


def tidy(L, nlab, min_voxels=64):
    """Give stray specks of a label (pieces cut off from its body) to the label round them."""
    moved = 0
    objs = ndi.find_objects(L, max_label=nlab)
    for i, sl in enumerate(objs):
        if sl is None:
            continue
        sl = tuple(slice(max(s.start - 1, 0), s.stop + 1) for s in sl)
        sub = L[sl]
        m = sub == i + 1
        lab, n = ndi.label(m, structure=np.ones((3, 3, 3)))
        if n < 2:
            continue
        size = np.bincount(lab.ravel())
        size[0] = 0
        small = (size < min_voxels) & (np.arange(n + 1) != size.argmax())
        small[0] = False
        sm = small[lab]
        if not sm.any():
            continue
        # Each speck by what is round it: taken together, one far from the rest went to a part nowhere near it.
        for j, at in enumerate(ndi.find_objects(lab)):
            if not small[j + 1]:
                continue
            at = tuple(slice(max(x.start - 1, 0), x.stop + 1) for x in at)
            speck = lab[at] == j + 1
            vals = sub[at][ndi.binary_dilation(speck) & ~m[at]]
            sub[at][speck] = np.bincount(vals).argmax() if len(vals) else 0
        moved += sm.sum()
    print('  tidy: %d stray voxels reassigned' % moved)
    return L


# ---------------------------------------------------------------- the arteries of the surface

def led(meta, buf, whole, cls, g):
    """The arteries on their way through the fissures and sulci. Changes meta, and returns the geometry that goes
    with it. One that differs on the left becomes a part of its own there."""
    dura = np.zeros(g.shape, bool)
    for m in meta['parts']:
        if m['kind'] == 'dura':
            for mirror in (False, True) if m.get('mirrorName') else (False,):
                got = solid(*atlas_mesh(m, buf, mirror), g)
                if got:
                    paint(dura, got[0], got[1], True)
    new, _ = courses.lead(meta['parts'], lambda m, mirror: atlas_mesh(m, buf, mirror), whole, cls, g, dura)
    parts, replace = [], {}
    for m in meta['parts']:
        i = m['id']
        parts.append(m)
        if (i, False) not in new and (i, True) not in new:
            continue
        replace[i] = new.get((i, False)) or atlas_mesh(m, buf)
        if m.get('mirrorName'):
            other = {k: x for k, x in m.items() if k != 'mirrorName'}
            other['id'], other['name'] = i + '-L', m.pop('mirrorName')
            replace[i + '-L'] = new.get((i, True)) or atlas_mesh(m, buf, True)
            parts.append(other)
    meta['parts'], meta['led'] = parts, 1
    return rewritten(meta, buf, replace)


def lined(L, names, cls, g, room, fissure):
    """Cortex between the white matter and the space an artery lies in, and on the bare white matter that the dataset
    has on the temporal pole and the limen, where they face the lateral fissure. Changes L."""
    room = room & (L == 0)
    about = (L == 0) & (ndi.distance_transform_edt(~fissure, sampling=g.h) < POLE)
    x = np.abs(g.lo[0] + (np.arange(L.shape[0]) + 0.5) * g.h)
    about[x < PERFORATED] = False       # the anterior perforated substance has no such cortex
    white = np.isin(L, [i + 1 for i, c in enumerate(cls) if c == 'WM'])
    far = ndi.distance_transform_edt(~room, sampling=g.h)
    cortex = np.isin(L, [i + 1 for i, c in enumerate(cls) if c == 'C'])
    d, near = ndi.distance_transform_edt(~cortex, sampling=g.h, return_indices=True)
    m = white & (((far < LINING) & (d < LINING + 1)) | ((ndi.distance_transform_edt(~about, sampling=g.h) < LINING) & (d < POLE)))
    L[m] = L[tuple(n[m] for n in near)]
    print('cortex laid between arteries and white matter: %.1f ml' % (m.sum() * g.h ** 3 / 1000))


# ---------------------------------------------------------------- what the scans show

def by_scans(L, names, cls, g, plexus):
    """Step 4 of the docstring. Changes L; the parts in ADDED are the last of `names`."""
    f = D.fit()
    lab = {n.lower(): i + 1 for i, n in enumerate(names)}
    of = lambda *cs: np.isin(L, [i + 1 for i, c in enumerate(cls) if c in cs])   # noqa: E731
    size = lambda n: (L == lab[n]).sum() * g.h ** 3 / 1000                       # noqa: E731
    shape = np.array(L.shape)

    def nucleus(field, side, into, name):
        """Where the average of the scans has a nucleus, it takes the voxels of the parts in `into`."""
        lo, h = f['nuc_lo'], float(f['nuc_h'])
        hi = lo + h * (np.array(f[field].shape) - 1)
        if side == 'right':
            lo, hi = np.array([-hi[0], lo[1], lo[2]]), np.array([-lo[0], hi[1], hi[2]])
        a, b = np.maximum(((lo - g.lo) / g.h).astype(int), 0), np.minimum(((hi - g.lo) / g.h).astype(int), shape)
        ijk = np.stack(np.meshgrid(*[np.arange(a[d], b[d]) for d in range(3)], indexing='ij'), -1).reshape(-1, 3)
        p = g.lo + (ijk + 0.5) * g.h
        if side == 'right':
            p = p * [-1, 1, 1]
        ijk = ijk[D.trilinear(f[field].astype(np.float32), f['nuc_lo'], float(f['nuc_h']), p, 127) < 0]
        at = tuple(ijk.T)
        old = L[at]
        ok = np.isin(old, [lab[n] for n in into if n in lab])
        L[tuple(c[ok] for c in at)] = lab[name]

    def horn(s):
        """The temporal horn: a slit over the hippocampus, but for the plexus in it. The rest closes."""
        v = np.argwhere(L == lab[s + ' lateral ventricle'])
        q = g.lo + (v + 0.5) * g.h
        v = v[(q[:, 1] < HORN[0]) & (q[:, 2] > HORN[1])]
        lo, hi = np.maximum(v.min(0) - 12, 0), v.max(0) + 13
        box = tuple(slice(a, b) for a, b in zip(lo, hi))
        sub = L[box]
        near = ndi.distance_transform_edt((sub != lab[s + ' hippocampus proper']) & ~plexus[box], sampling=g.h)
        at = tuple((v - lo).T)
        shut = tuple(c[near[at] > SLIT] for c in at)
        sub[shut] = lab[s + ' cerebral white matter']
        print('  %s temporal horn: %.2f ml left, %.2f ml closed' % (s, (len(v) - len(shut[0])) * g.h ** 3 / 1000, len(shut[0]) * g.h ** 3 / 1000))

    for s in ('left', 'right'):
        ctx = [s + ' ' + n for n in ('parahippocampal gyrus', 'fusiform gyrus', 'lateral ventricle', 'cerebral white matter')]
        nucleus('hippocampus', s, ctx, s + ' hippocampus proper')
        nucleus('accumbens', s, [s + ' ' + n for n in ('caudate nucleus', 'putamen', 'cerebral white matter', 'internal capsule')]
                + ['anterior commissure', 'corpus callosum'], s + ' nucleus accumbens')
        # The amygdala is put where the scans have it: what of it lies elsewhere goes to what is there.
        old = L == lab[s + ' amygdala']
        L[old] = lab[s + ' cerebral white matter']
        nucleus('amygdala', s, ctx, s + ' amygdala')
        horn(s)
        print('  %s hippocampus %.1f ml, accumbens %.2f ml' % (s, size(s + ' hippocampus proper'), size(s + ' nucleus accumbens')))

    # The ribbon. A face of a gyrus is pial where open space or another gyrus lies against it.
    C = of('C')
    pial = np.zeros(L.shape, bool)
    for ax in range(3):
        for sh in (1, -1):
            n = np.roll(L, sh, axis=ax)
            pial |= C & ((n == 0) | ((n != L) & np.roll(C, sh, axis=ax)))
    deep = ndi.distance_transform_edt(~pial, sampling=g.h) + g.h / 2
    limit = np.zeros(len(names) + 1, np.float32)
    white = np.zeros(len(names) + 1, np.int16)
    for i, n in enumerate(names):
        if cls[i] == 'C':
            t = [t for k, t in THICK if k in n.lower() and not (k == 'cuneus' and 'precuneus' in n.lower())]
            limit[i + 1] = LARGER * t[0]
            white[i + 1] = lab[n.lower().split()[0] + ' cerebral white matter']
    core = C & (deep > limit[L])
    print('  cortex %.0f ml, of which %.0f ml is white matter' % (C.sum() * g.h ** 3 / 1000, core.sum() * g.h ** 3 / 1000))
    L[core] = white[L[core]]

    # The claustrum, half way between the insula's cortex and the putamen.
    for s in ('left', 'right'):
        ins, put = L == lab[s + ' insula'], L == lab[s + ' putamen']
        box = tuple(slice(max(min(a.min(), b.min()) - 4, 0), max(a.max(), b.max()) + 5) for a, b in zip(np.nonzero(ins), np.nonzero(put)))
        di, dp = (ndi.distance_transform_edt(~m[box], sampling=g.h) for m in (ins, put))
        sub = L[box]
        m = (sub == lab[s + ' cerebral white matter']) & (di + dp < CAPSULES) & (np.abs(di - dp) < CLAUSTRUM) & (di > 0.9) & (dp > 0.9)
        m = ndi.binary_opening(m, iterations=1) | (m & (np.abs(di - dp) < 0.75 * CLAUSTRUM))
        cc, n = ndi.label(m, structure=np.ones((3, 3, 3)))
        if n:
            sub[cc == np.bincount(cc.ravel())[1:].argmax() + 1] = lab[s + ' claustrum']
        print('  %s claustrum %.2f ml' % (s, size(s + ' claustrum')))

    # The white matter of the cerebellum, a millimetre short of its surface but for the peduncles.
    arbor = np.unpackbits(f['arbor'])[:np.prod(f['arbor_shape'])].reshape(f['arbor_shape'])
    cb = of('Cb')
    ijk = np.argwhere(cb)
    p = g.lo + (ijk + 0.5) * g.h
    q = np.rint((p - f['arbor_lo']) / float(f['arbor_h'])).astype(int)
    ok = np.all((q >= 0) & (q < arbor.shape), 1)
    ijk, q = ijk[ok], q[ok]
    ijk = ijk[arbor[tuple(q.T)] > 0]
    skin = ndi.binary_dilation((L == 0) | of('V'), iterations=2)
    ijk = ijk[~skin[tuple(ijk.T)]]
    for s in ('left', 'right'):
        m = np.zeros(L.shape, bool)
        k = ijk[L[tuple(ijk.T)] == lab[s + ' cerebellar hemisphere']]
        m[tuple(k.T)] = True
        L[m] = lab[s + ' cerebellar white matter']
        print('  %s cerebellar white matter %.1f ml' % (s, m.sum() * g.h ** 3 / 1000))
    return L


# ---------------------------------------------------------------- surfaces

def smooth_labels(L, nlab, h, keep_open, sigma=SMOOTH_SIGMA, keep=SMOOTH_KEEP):
    """Each voxel goes to the label most present round it, weighted by a Gaussian of `sigma` mm,
    open space (label 0) included: single-voxel pits and bumps and ragged edges between parts go,
    and shapes larger than a millimetre or so stay. Open space in `keep_open` (the channels of
    vessels, nerves and dura) stays open, and a part that would lose more than 1 - keep of its
    voxels (a thin one) keeps all it had."""
    s = sigma / h
    pad = int(np.ceil(3 * s)) + 1
    best = ndi.gaussian_filter((L == 0).astype(np.float32), s, mode='nearest')
    out = np.zeros_like(L)
    for i, sl in enumerate(ndi.find_objects(L, max_label=nlab)):
        if sl is None:
            continue
        sl = tuple(slice(max(a.start - pad, 0), a.stop + pad) for a in sl)
        score = ndi.gaussian_filter((L[sl] == i + 1).astype(np.float32), s, mode='constant')
        b, o = best[sl], out[sl]
        win = score > b
        b[win] = score[win]
        o[win] = i + 1
    del best
    out[keep_open & (L == 0)] = 0
    before = np.bincount(L.ravel(), minlength=nlab + 1)
    after = np.bincount(out.ravel(), minlength=nlab + 1)
    thin = [i for i in range(1, nlab + 1) if before[i] and after[i] < keep * before[i]]
    for i in thin:
        out[L == i] = i
    changed = (out != L).sum()
    return out, changed, thin


def interfaces(L):
    """Faces between 6-neighbouring voxels of different label, as quads on the voxel-corner
    lattice. a is the label on the low side, b on the high side; each quad's winding gives a
    normal from a to b."""
    P = np.pad(L, 1)
    NY, NZ = L.shape[1] + 3, L.shape[2] + 3

    def cid(i, j, k):
        return (i * NY + j) * NZ + k
    qs, As, Bs = [], [], []
    for ax in range(3):
        lo_ = tuple(slice(0, -1) if d == ax else slice(None) for d in range(3))
        hi_ = tuple(slice(1, None) if d == ax else slice(None) for d in range(3))
        A, Bv = P[lo_], P[hi_]
        i, j, k = np.nonzero(A != Bv)
        if ax == 0:
            c = [cid(i + 1, j, k), cid(i + 1, j + 1, k), cid(i + 1, j + 1, k + 1), cid(i + 1, j, k + 1)]
        elif ax == 1:
            c = [cid(i, j + 1, k), cid(i, j + 1, k + 1), cid(i + 1, j + 1, k + 1), cid(i + 1, j + 1, k)]
        else:
            c = [cid(i, j, k + 1), cid(i + 1, j, k + 1), cid(i + 1, j + 1, k + 1), cid(i, j + 1, k + 1)]
        qs.append(np.stack(c, 1))
        As.append(A[i, j, k])
        Bs.append(Bv[i, j, k])
    Q = np.concatenate(qs)
    used, inv = np.unique(Q, return_inverse=True)
    ijk = np.stack([used // (NY * NZ), (used // NZ) % NY, used % NZ], 1)
    return ijk - 1, inv.reshape(Q.shape), np.concatenate(As), np.concatenate(Bs)


def smooth(V, Q, pair, h, iters=30, lam=0.5, mu=-0.53, clamp=1.0):
    """Taubin smoothing of the whole set of interfaces at once; a vertex moves at most clamp * h
    along each axis from its lattice point, so the surfaces keep the shape of the voxels.

    Lines where three or more parts meet (the lip of a sulcus between two gyri, say) are smoothed
    as lines, along themselves only: pulled by the surfaces on either side as well, they would
    keep the voxels' staircase. Where such lines branch, the point listens to all its branches."""
    e = np.concatenate([Q[:, [0, 1]], Q[:, [1, 2]], Q[:, [2, 3]], Q[:, [3, 0]]])
    e = np.sort(e, 1)
    pk = np.tile(pair, 4)
    ek = e[:, 0].astype(np.int64) * len(V) + e[:, 1]
    trip = np.unique(np.stack([ek, pk], 1), axis=0)                 # edge, pair: once each
    keys, kinds = np.unique(trip[:, 0], return_counts=True)
    edges = np.stack([keys // len(V), keys % len(V)], 1)
    seam = kinds >= 2                                               # an edge where patches meet
    on_seam = np.zeros(len(V), bool)
    on_seam[edges[seam].ravel()] = True
    # a seam vertex listens only to its seam neighbours; any other vertex to all its neighbours
    u, v = edges[:, 0], edges[:, 1]
    u_hears = seam | ~on_seam[u]
    v_hears = seam | ~on_seam[v]
    src = np.concatenate([u[u_hears], v[v_hears]])
    dst = np.concatenate([v[u_hears], u[v_hears]])
    deg = np.bincount(src, minlength=len(V)).astype(np.float64)[:, None]
    still = deg[:, 0] == 0
    deg[still] = 1
    V0, V = V, V.copy()
    for _ in range(iters):
        for f in (lam, mu):
            S = np.zeros_like(V)
            np.add.at(S, src, V[dst])
            step = f * (S / deg - V)
            step[still] = 0
            V = V + step
        V = V0 + np.clip(V - V0, -clamp * h, clamp * h)
    return V


def thin(V, T, ratio):
    """Decimate an open patch, keeping its border vertices where they are."""
    import pyfqmr
    used, inv = np.unique(T, return_inverse=True)
    Tl, Vl = inv.reshape(T.shape), V[used]
    target = max(8, int(len(Tl) * ratio))
    if target >= len(Tl):
        return Vl, Tl
    s = pyfqmr.Simplify()
    s.setMesh(Vl, Tl)
    s.simplify_mesh(target_count=target, aggressiveness=5, preserve_border=True, verbose=False,
                    max_iterations=200)
    Vo, To, _ = s.getMesh()
    return Vo.astype(np.float64), To.astype(np.int64)


def meshes(L, nlab, g, open_between=(), ratio=0.17, fine=(), fine_ratio=0.5):
    """One closed mesh per label, all sharing their common surfaces. Labels in open_between get
    no surface where they meet each other (one ventricle opening into the next)."""
    t = time.time()
    ijk, Q, a, b = interfaces(L)
    V = g.lo + ijk * g.h
    print('  %d faces, %d vertices' % (len(Q), len(V)))
    lo_, hi_ = np.minimum(a, b), np.maximum(a, b)
    V = smooth(V, Q, lo_.astype(np.int64) * 65536 + hi_, g.h)
    print('  smoothed (%.0fs)' % (time.time() - t))
    Q = np.where((a != lo_)[:, None], Q[:, ::-1], Q)          # normals from lo_ to hi_
    T = np.concatenate([Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]])
    pair = np.tile(lo_.astype(np.int64) * 65536 + hi_, 2)
    order = np.argsort(pair, kind='stable')
    keys, starts = np.unique(pair[order], return_index=True)
    ends = np.append(starts[1:], len(order))
    tris = np.bincount(np.concatenate([lo_, hi_]), minlength=nlab + 1) * 2
    per = np.ones(nlab + 1)
    while True:
        cap = 1.9 * MAX_VERTS / np.maximum(tris, 1) * per
        rate = np.minimum(ratio, cap)
        pts = {}            # rounded position -> global vertex id, for patch borders
        verts = []
        faces = {i: [] for i in range(1, nlab + 1)}

        def vid(p):
            key = tuple(np.round(p, 5))
            if key not in pts:
                pts[key] = len(verts)
                verts.append(p)
            return pts[key]
        for k, s0, e0 in zip(keys, starts, ends):
            la, lb = int(k // 65536), int(k % 65536)
            if la in open_between and lb in open_between:
                continue
            r = min(rate[la] if la else 1, rate[lb])
            if la in fine or lb in fine:   # seen through: thinned less, as far as the parts have room
                r = min(fine_ratio, cap[la] if la else 1, cap[lb])
            Vp, Tp = thin(V, T[order[s0:e0]], r)
            ids = np.array([vid(p) for p in Vp])
            Tg = ids[Tp]
            if la:
                faces[la].append(Tg)
            faces[lb].append(Tg[:, ::-1])
        verts = np.array(verts)
        out, worst = {}, 0
        for i in range(1, nlab + 1):
            f = np.concatenate(faces[i]) if faces[i] else np.zeros((0, 3), np.int64)
            used, inv = np.unique(f, return_inverse=True)
            out[i] = (verts[used], inv.reshape(f.shape))
            if len(used) > MAX_VERTS:
                per[i] *= 0.8 * MAX_VERTS / len(used)
                worst = max(worst, len(used))
        if not worst:
            break
        print('  a part had %d vertices; thinning harder' % worst)
    print('  %d vertices, %d triangles in all (%.0fs)'
          % (sum(len(v) for v, _ in out.values()), sum(len(f) for _, f in out.values()), time.time() - t))
    return out


# ---------------------------------------------------------------- main

def main():
    raw, data = sys.argv[1], sys.argv[2]
    t0 = time.time()
    meta, buf = read_atlas(data)
    if not meta.get('deep'):
        sys.exit('Run tools/build_deep.py on this atlas first.')
    ours = {a[0] for a in ADDED}
    meta['parts'] = [m for m in meta['parts'] if m['id'] not in ours]
    entry = {m['id']: m for m in meta['parts']}

    # Brain and ventricles as build_data.py made them, before anything here touched them.
    src = [p for p in B.cns_parts(raw) if p['kind'] in ('brain', 'ventricle', 'dura')]
    B.tuck_under_dura(src)
    parts = []
    for p in src:
        if p['kind'] == 'dura' or p['fj'] not in entry:
            continue
        c = classify(p['name'], p['kind'])
        if c:
            parts.append(dict(id=p['fj'], name=p['name'], cls=c, verts=to_viewer(p['verts']),
                              faces=np.asarray(p['faces'], np.int64)))
    print('%d brain and ventricle parts to fit (%.0fs)' % (len(parts), time.time() - t0))

    allv = np.concatenate([p['verts'] for p in parts])
    g = Grid(allv.min(0) - 4, allv.max(0) + 4, VOXEL)
    print('grid %s at %.1f mm' % (g.shape, g.h))
    names = [p['name'] for p in parts]
    cls = [p['cls'] for p in parts]

    # 1. Overlaps.
    L = np.zeros(g.shape, np.int16)
    P = np.zeros(g.shape, np.int8)
    contested = np.zeros(g.shape, bool)
    for i in sorted(range(len(parts)), key=lambda i: PRIORITY[cls[i]]):
        lo, m = solid(parts[i]['verts'], parts[i]['faces'], g)
        sl = tuple(slice(lo[d], lo[d] + m.shape[d]) for d in range(3))
        Ls, Ps, Cs = L[sl], P[sl], contested[sl]
        pr = PRIORITY[cls[i]]
        win = m & (pr > Ps)
        tie = m & (pr == Ps) & (Ls != 0)
        Ls[win], Ps[win], Cs[win] = i + 1, pr, False
        Cs[tie] = True
    del P
    L[contested] = 0
    print('labelled; %d voxels claimed by two parts (%.0fs)' % (contested.sum(), time.time() - t0))

    # The brainstem as the scans have it (tools/build_stem.py).
    if not meta.get('stem'):
        sys.exit('Run tools/build_stem.py on this atlas first.')
    import build_stem
    stem = build_stem.Stem(meta['parts'], lambda m, mirror: atlas_mesh(m, buf, mirror))
    build_stem.shaped(stem, L, names, cls, g)

    # 2. Vessels, nerves and dura.
    if not meta.get('led'):
        whole = close_gaps(L.copy(), cls, names, g.h, contested)     # the brain before any vessel has cut into it
        buf = led(meta, buf, whole, cls, g)
        del whole
        print('arteries led through the sulci (%.0fs)' % (time.time() - t0))
    vault = cKDTree(atlas_mesh(next(m for m in meta['parts'] if m['id'] == B.DURA_SAC), buf)[0])
    carve = np.zeros(g.shape, bool)
    barrier = np.zeros(g.shape, bool)
    ventricular = np.zeros(g.shape, bool)
    plexus = np.zeros(g.shape, bool)
    fissure = np.zeros(g.shape, bool)      # the middle cerebral artery in the fissure and the sulci
    cortical = np.zeros(g.shape, bool)     # every artery that has cortex about it
    lo_w, hi_w = g.lo, g.lo + np.array(g.shape) * g.h
    ncarve = 0
    for m in meta['parts']:
        kind, group, name = m['kind'], m['group'], m['name']
        sides = [(m['id'], name, False)] + ([(m['id'] + '-L', m['mirrorName'], True)] if m.get('mirrorName') else [])
        if kind in ('artery', 'vein'):
            if NOT_BRAIN.search(name) or PERFORATOR.search(name):
                continue
            if SURFACE_VEINS.search(name):
                target = barrier
            elif group in CARVE_GROUPS or CARVE_NAMES.search(name):
                target = carve
            elif group in BARRIER_GROUPS:
                target = barrier
            else:
                continue
        elif kind == 'nerve':
            target = barrier
        elif kind == 'dura' and re.search(r'falx|tentorium', name, re.I):
            target = barrier
        elif kind == 'ventricle' and re.search(r'choroid plexus', name, re.I):
            target = barrier
        else:
            continue
        for _, nm, mirror in sides:
            v, f = atlas_mesh(m, buf, mirror)
            if np.any(v.max(0) < lo_w) or np.any(v.min(0) > hi_w):
                continue
            got = solid(v, f, g)
            if got:
                paint(target, got[0], got[1], True)
                if kind == 'artery' and group in courses.GROUPS:
                    paint(cortical, got[0], got[1], True)
                    if group == 'Middle cerebral artery':
                        at = np.argwhere(got[1])
                        at = at[vault.query(g.lo + (at + got[0] + 0.5) * g.h)[0] > CONVEX] + got[0]
                        fissure[tuple(at.T)] = True
                if re.search('choroid plexus', nm, re.I):
                    paint(plexus, got[0], got[1], True)
                if VENTRICULAR.search(nm):
                    paint(ventricular, got[0], got[1], True)
                ncarve += target is carve
                if os.environ.get('BRAIN_DEBUG'):
                    sl = tuple(slice(got[0][d], got[0][d] + got[1].shape[d]) for d in range(3))
                    inside = (got[1] & (L[sl] > 0)).sum()
                    if inside > 500:
                        print('    %-6s %-55s %6d voxels in tissue' % ('carve' if target is carve else 'bar', nm[:55], inside))
    X = len(parts) + 1
    cls_x = cls + ['X']
    # Depth is measured in the brain with its gaps closed, so a vessel beside a gap that is about
    # to be filled is not mistaken for one on the surface.
    trial = L.copy()
    trial[(carve | barrier) & (L == 0)] = X
    trial = close_gaps(trial, cls_x, names, g.h, contested)
    depth, near = ndi.distance_transform_edt((trial > 0) & (trial != X), sampling=g.h, return_indices=True)
    del trial
    deep = carve & (depth > CARVE_DEPTH)
    carve &= ~deep
    barrier |= deep & (L == 0)
    core = carve & (depth > 0)
    carve = ndi.binary_dilation(carve, iterations=CARVE_MARGIN) & (depth <= CARVE_DEPTH + g.h)
    # A vessel under the surface would be left in a tunnel: cut a slit from it to the open space
    # nearest to it, so it lies in a groove, as a vessel in a sulcus or a fissure does.
    a = np.argwhere(core).astype(np.float32)
    b = np.stack([near[k][core] for k in range(3)], 1).astype(np.float32)
    del near
    steps = int(np.ceil(CARVE_DEPTH / g.h)) * 2 + 1
    for t in np.linspace(0, 1, steps):
        q = np.rint(a + (b - a) * t).astype(np.int64)
        carve[q[:, 0], q[:, 1], q[:, 2]] = True
    del depth
    carve |= ndi.binary_dilation(fissure, iterations=CARVE_MARGIN)
    vent_labels = [i + 1 for i, c in enumerate(cls) if c == 'V']
    carve &= ~np.isin(L, vent_labels)          # a vessel in a ventricle stays in it, not in a tunnel
    taken = (carve & (L > 0)).sum()
    L[carve] = 0
    contested &= ~carve
    L[carve | (barrier & (L == 0))] = X
    print('vessels: %d carved, %d tissue voxels cleared, %d left deeper than %g mm (%.0fs)'
          % (ncarve, taken, deep.sum(), CARVE_DEPTH, time.time() - t0))

    # 3. Gaps.
    L = close_gaps(L, cls_x, names, g.h, contested)
    L[L == X] = 0
    L = tidy(L, len(parts))
    print('gaps closed (%.0fs)' % (time.time() - t0))

    # The channels of the plexus and of the vessels on the ventricle walls become ventricle, as far
    # as VENT_REACH from it, each voxel joining the ventricle it touches first.
    ventricular = ndi.binary_dilation(ventricular, iterations=CARVE_MARGIN + 1)
    box = tuple(slice(max(a.min() - 2, 0), a.max() + 3) for a in np.nonzero(ventricular))
    Lb, free = L[box], ventricular[box] & (L[box] == 0)
    grown = 0
    for _ in range(int(round(VENT_REACH / g.h))):
        step = 0
        for v in vent_labels:
            add = free & ndi.binary_dilation(Lb == v)
            Lb[add] = v
            free &= ~add
            step += add.sum()
        grown += step
        if not step:
            break
    del ventricular, free
    print('ventricles: %d voxels along the plexus and the vessels on their walls' % grown)
    # The dataset's septum pellucidum has holes, where the two lateral ventricles meet head on. With
    # no surface between ventricles (step 4) a hole would show; close it with septum, 1 mm a side.
    lv = [names.index(n) + 1 for n in ('Left lateral ventricle', 'Right lateral ventricle')]
    sep = names.index('Septum of telencephalon') + 1
    near = [ndi.binary_dilation(L == i, iterations=2) for i in lv]
    wall = ((L == lv[0]) & near[1]) | ((L == lv[1]) & near[0])
    L[wall] = sep
    print('septum: %d voxels where the lateral ventricles met' % wall.sum())

    for i, n, _, _, c in ADDED:
        parts.append(dict(id=i, name=n, cls=c))
        names.append(n)
        cls.append(c)
    lined(L, names, cls, g, carve & ndi.binary_dilation(cortical, iterations=CARVE_MARGIN + 1), fissure)
    build_stem.shaped(stem, L, names, cls, g, carve | barrier)      # what has closed about it since
    L = by_scans(L, names, cls, g, plexus)
    L = tidy(L, len(parts))
    print('fitted to the scans (%.0fs)' % (time.time() - t0))

    L, changed, thin = smooth_labels(L, len(parts), g.h, carve | barrier)
    L = tidy(L, len(parts))
    print('smoothed: %d voxels changed; kept as they were: %s (%.0fs)'
          % (changed, ', '.join(names[i - 1] for i in thin) or 'none', time.time() - t0))

    if os.environ.get('BRAIN_DEBUG'):
        np.savez_compressed(os.environ['BRAIN_DEBUG'], L=L, lo=g.lo, h=g.h, cls=np.array(cls), names=np.array(names))

    # 5. Surfaces.
    vents = {i + 1 for i, c in enumerate(cls) if c == 'V'}
    out = meshes(L, len(parts), g, open_between=vents, fine=vents)
    replace = {}
    for i, p in enumerate(parts):
        v, f = out[i + 1]
        if not len(f):
            print('  %s is empty after fitting; kept as it was' % p['name'])
            continue
        replace[p['id']] = (v, f)
    for i, n, group, tissue, _ in ADDED:
        if i in replace:
            meta['parts'].append(dict(id=i, kind='brain', group=group, vOff=0, vCount=0, iOff=0, iCount=0, name=n, tissue=tissue))
    size = write_atlas(data, meta, buf, replace)
    print('%d parts rewritten, atlas %.1f MB (%.0fs)' % (len(replace), size / 1e6, time.time() - t0))


if __name__ == '__main__':
    main()
