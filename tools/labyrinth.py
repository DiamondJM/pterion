"""The bony labyrinth: cochlea, vestibule and semicircular canals, set into each temporal bone.

BodyParts3D's temporal bone is solid where the inner ear should be. This module puts a real one
there, taken from a CT of a human temporal bone and fitted to this skull.

Sources, both CC BY 4.0:

- The shape: specimen 1 of "Human Inner Ear Anatomy: Labeled Volume CT Data of Inner Ear Fluid
  Space and Anatomical Landmarks" (University of Wuerzburg, doi:10.5281/zenodo.8277159). It is a
  cadaveric right temporal bone scanned at 0.099 mm, with the fluid space of the bony labyrinth
  labelled as cochlea, vestibule and semicircular canals.
- The way it sits against the internal acoustic canal: the OpenEar library, specimen ZETA
  (Sieber et al. 2019, Sci Data 6:41, doi:10.5281/zenodo.1473724), a right temporal bone whose
  cochlear scalae, stapes and cochleovestibular nerve were segmented from CBCT and micro-slicing.

How it is fitted (make() below; run once, it writes tools/labyrinth.obj, which is kept):

1.  Orientation. The three semicircular canals are each fitted with a plane. The specimen is
    turned so that their normals match the mean canal orientations measured on 44 labyrinths by
    Della Santina et al. (JARO 2005;6:191, Table 1A) in Reid's stereotaxic frame, which is set
    up here from this skull's external acoustic meatus and infraorbital rims. The fit is within
    2 to 4 degrees for each canal.
2.  Position, first guess. The canals' centroids are placed where Della Santina et al. measured
    them relative to the meatus (their Table 4, lateral distances scaled to this skull's
    interaural width). The three residuals are under 0.7 mm.
3.  Position, final. The OpenEar cochlea is registered onto the placed cochlea (0.3 to 0.4 mm
    RMS, its stapes footplate 0.2 mm from the oval window). Its cochleovestibular nerve then
    shows where that specimen's internal acoustic canal reaches the labyrinth. That fundus lies
    4.6 mm from the fundus of the canal bored in this skull (tools/facial.py), along an axis
    within about 6 degrees of ours, so the labyrinth is moved those 4.6 mm onto our fundus. The
    canal, which is this skull's own, decides.

Checks that nothing was fitted to: after the move every part of the labyrinth lies inside the
temporal bone under at least 0.5 mm of bone; OpenEar's external acoustic canal lands within about
1 mm of this skull's bony meatus; and OpenEar's facial nerve runs inside the bone throughout and
leaves it 1.7 mm from the stylomastoid foramen tools/facial.py places from the bone's own shape.
The facial nerve's new course in tools/facial.py follows that specimen's, kept at least 1 mm
(centre to fluid) from the labyrinth.

At build time (tools/build_data.py) each temporal bone gets the labyrinth's outer surface as an
inner shell, so the bone is hollow there, and the three parts fill the hollow. The left side is
the right mirrored 1.3 mm off the midline, as the left temporal bone is.

All positions are in viewer millimetres (X = patient left, Y = up, Z = anterior).
"""
import os

OBJ = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'labyrinth.obj')
MIRROR = 1.3        # x_left = -x_right - MIRROR, as in tools/facial.py
BONES = {'FJ6478': 'R', 'FJ6391': 'L'}
NAMES = {'cochlea': 'cochlea', 'vestibule': 'vestibule', 'canals': 'semicircular canals'}

# Landmarks measured on this skull for Reid's frame.
EAC_RIGHT = (-55.0, -26.5, 0.5)     # centre of the lateral opening of the right bony meatus
EAC_LEFT = (53.7, -26.5, 0.5)
ORBITALE_RIGHT = (-35.0, -29.3, 62.5)   # top edge of the lowest point of the right infraorbital rim

# Della Santina et al. 2005, right labyrinth, Reid's frame (+X anterior, +Y left, +Z superior).
CANAL_NORMALS = {'A': (-0.58905, -0.78928, -0.17334), 'H': (-0.32891, 0.03566, 0.94369),
                 'P': (-0.69248, 0.66561, -0.27826)}
CANAL_CENTROIDS = {'A': (-4.9, -38.4, 11.6), 'H': (-5.0, -40.9, 8.0), 'P': (-8.3, -38.7, 7.2)}
REID_HALF_WIDTH = 50.2  # mm, their mean half distance between the two meatuses


# ---------------------------------------------------------------- build time (no numpy)

_cache = None


def load():
    """{'cochlea' | 'vestibule' | 'canals' | 'shell': (verts, faces)}, right side, viewer mm."""
    global _cache
    if _cache is None:
        out, cur, verts = {}, None, []
        with open(OBJ) as f:
            for line in f:
                if line.startswith('v '):
                    verts.append(tuple(float(c) for c in line.split()[1:4]))
                elif line.startswith('o '):
                    cur = line.split()[1]
                    out[cur] = []
                elif line.startswith('f '):
                    out[cur].append(tuple(int(c) - 1 for c in line.split()[1:4]))
        _cache = {}
        for name, faces in out.items():
            used = sorted({i for f in faces for i in f})
            at = {v: k for k, v in enumerate(used)}
            _cache[name] = ([verts[i] for i in used], [tuple(at[i] for i in f) for f in faces])
    return _cache


def _side(verts, faces, side):
    """Viewer-space mesh -> BodyParts3D coordinates, mirrored for the left side."""
    from build_data import ORIGIN
    ox, oy, oz = ORIGIN
    if side == 'L':
        verts = [(-x - MIRROR, y, z) for x, y, z in verts]
        faces = [(a, c, b) for a, b, c in faces]
    return [(x + ox, oy - z, y + oz) for x, y, z in verts], list(faces)


def shell(fj):
    """The hollow's wall for a temporal bone, facing into the hollow; None for any other bone."""
    if fj not in BONES:
        return None
    return _side(*load()['shell'], BONES[fj])


def parts():
    """The three parts on each side, as tools/build_data.py's part dicts."""
    out = []
    for side, word in (('R', 'Right'), ('L', 'Left')):
        for key in ('cochlea', 'vestibule', 'canals'):
            v, f = _side(*load()[key], side)
            out.append(dict(fj='LAB-%s-%s' % (key, side), name='%s %s' % (word, NAMES[key]), kind='nerve',
                            tissue='labyrinth', group='CN VIII Vestibulocochlear', mirror=False, major=True,
                            verts=v, faces=f))
    return out


# ---------------------------------------------------------------- make (run once)

def make(h5, openear, out=OBJ):
    """Fit the Wuerzburg specimen to this skull and write `out`. Needs numpy, scipy, h5py and pyfqmr.

    h5:      the dataset's 1.hdf5
    openear: a folder holding OpenEar ZETA's 01_Scala Tympani.ply, 02_Scala Vestibuli.ply,
             04_Incus.ply, 05_Stapes.ply and 08_Cochleovestibular Nerve.ply
    """
    import itertools
    import struct
    import h5py
    import numpy as np
    from scipy.spatial import cKDTree
    import facial
    import build_brain as BB

    rng = np.random.default_rng(1)

    def lps2v(p):  # LPS -> viewer axes (same handedness)
        p = np.asarray(p, float)
        return np.stack([p[..., 0], p[..., 2], -p[..., 1]], -1)

    with h5py.File(h5, 'r') as f:
        lab = f['label/label-0'][...]
        a = f['raw/raw-0'].attrs
        D, O = np.array(a['space directions']), np.array(a['space origin'])
        ow = lps2v([f['landmark/landmark-%d' % i].attrs['xyz_position'] for i in range(3)
                    if f['landmark/landmark-%d' % i].attrs['label'] == 'OvalWindow'][0])
    idx = np.argwhere(lab > 0)
    lo, hi = idx.min(0) - 4, idx.max(0) + 5
    L = lab[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    O = O + lo @ D

    def world(ijk):
        return lps2v(O + np.asarray(ijk, float) @ D)
    P = {k: world(np.argwhere(L == v)) for v, k in ((1, 'cochlea'), (2, 'vestibule'), (3, 'canals'))}

    # 1. The canals' planes.
    q, planes = P['canals'], []
    for _ in range(3):
        best = None
        for _ in range(4000):
            s = q[rng.choice(len(q), 3, replace=False)]
            n = np.cross(s[1] - s[0], s[2] - s[0])
            if np.linalg.norm(n) < 1e-9:
                continue
            inl = np.abs((q - s[0]) @ (n / np.linalg.norm(n))) < 0.35
            if best is None or inl.sum() > best.sum():
                best = inl
        r = q[best]
        c = r.mean(0)
        planes.append((np.linalg.eigh(np.cov((r - c).T))[1][:, 0], c))
        q = q[~best]
    h = max(range(3), key=lambda i: abs(planes[i][0][1]))          # lateral: the level one
    rest = [i for i in range(3) if i != h]
    an = max(rest, key=lambda i: planes[i][1][1])                    # anterior: the higher
    spec = {'H': planes[h], 'A': planes[an], 'P': planes[[i for i in rest if i != an][0]]}

    # Reid's frame on this skull.
    er, el, orb = (np.array(p) for p in (EAC_RIGHT, EAC_LEFT, ORBITALE_RIGHT))
    ant = orb - er
    ant[0] = 0
    ant /= np.linalg.norm(ant)
    left = np.array([1.0, 0, 0])
    sup = np.cross(ant, left)
    sup *= np.sign(sup[1])

    def reid(v):
        return v[0] * ant + v[1] * left + v[2] * sup
    origin, scale = (er + el) / 2, (el[0] - er[0]) / 2 / REID_HALF_WIDTH
    nt = {k: reid(v) for k, v in CANAL_NORMALS.items()}
    ct = {k: origin + reid((v[0], v[1] * scale, v[2])) for k, v in CANAL_CENTROIDS.items()}

    best = None
    for signs in itertools.product((1, -1), repeat=3):
        S = np.array([s * spec[k][0] for s, k in zip(signs, 'AHP')])
        T = np.array([nt[k] for k in 'AHP'])
        U, _, Vt = np.linalg.svd(S.T @ T)
        R = Vt.T @ np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
        err = np.degrees(np.arccos(np.clip(np.sum((S @ R.T) * T, 1), -1, 1)))
        if best is None or err.sum() < best[1].sum():
            best = (R, err)
    R, err = best
    cs = np.array([spec[k][1] for k in 'AHP']) @ R.T
    t = (np.array([ct[k] for k in 'AHP']) - cs).mean(0)
    resid = np.linalg.norm(np.array([ct[k] for k in 'AHP']) - cs - t, axis=1)
    print('canal normals within %s degrees; centroids within %s mm' % (err.round(1), resid.round(2)))

    def place(p):
        return p @ R.T + t
    cochlea = place(P['cochlea'])
    ow = place(ow)

    # 3. OpenEar onto the placed cochlea, for the fundus.
    def ply(path):
        with open(path, 'rb') as fh:
            head = []
            while True:
                head.append(fh.readline().decode('latin1').strip())
                if head[-1] == 'end_header':
                    break
            body = fh.read()
        n = int(next(x for x in head if x.startswith('element vertex')).split()[2])
        props = []
        for x in head[head.index(next(x for x in head if x.startswith('element vertex'))) + 1:]:
            if not x.startswith('property'):
                break
            props.append(x.split()[1])
        size = {'float': 4, 'double': 8, 'uchar': 1, 'int': 4}
        fmt = '<' + ''.join({'float': 'f', 'double': 'd', 'uchar': 'B', 'int': 'i'}[p] for p in props)
        stride = sum(size[p] for p in props)
        return np.array([struct.unpack_from(fmt, body, i * stride)[:3] for i in range(n)])
    st = ply(os.path.join(openear, '01_Scala Tympani.ply'))
    sv = ply(os.path.join(openear, '02_Scala Vestibuli.ply'))
    stapes = ply(os.path.join(openear, '05_Stapes.ply'))
    incus = ply(os.path.join(openear, '04_Incus.ply'))
    nerve = ply(os.path.join(openear, '08_Cochleovestibular Nerve.ply'))
    C = np.concatenate([st, sv[cKDTree(st).query(sv)[0] < 2.5]])
    fp = stapes[cKDTree(incus).query(stapes)[0] > np.percentile(cKDTree(incus).query(stapes)[0], 85)].mean(0)
    W = cochlea[rng.choice(len(cochlea), 6000, replace=False)]
    tree = cKDTree(W)

    def kabsch(A, B):
        ca, cb = A.mean(0), B.mean(0)
        U, _, Vt = np.linalg.svd((A - ca).T @ (B - cb))
        Rk = Vt.T @ np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
        return Rk, cb - ca @ Rk.T

    def turn(axis, ang):
        a = axis / np.linalg.norm(axis)
        K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
        return np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * K @ K
    u, w = fp - C.mean(0), ow - W.mean(0)
    v = np.cross(u, w)
    R0 = turn(v, np.arccos(u @ w / np.linalg.norm(u) / np.linalg.norm(w)))
    best = None
    for k in range(24):
        Rk = turn(w, 2 * np.pi * k / 24) @ R0
        tk = W.mean(0) - C.mean(0) @ Rk.T
        for _ in range(40):
            d, j = tree.query(C @ Rk.T + tk)
            keep = d < np.percentile(d, 85)
            Rk, tk = kabsch(np.concatenate([C[keep], np.repeat(fp[None], 200, 0)]),
                            np.concatenate([W[j[keep]], np.repeat(ow[None], 200, 0)]))
        d1 = tree.query(C @ Rk.T + tk)[0]
        d2 = cKDTree(C @ Rk.T + tk).query(W)[0]
        score = np.sqrt((d1 ** 2).mean()) + np.sqrt((d2 ** 2).mean()) + 0.3 * np.linalg.norm(fp @ Rk.T + tk - ow)
        if best is None or score < best[0]:
            best = (score, Rk, tk, np.sqrt((d1 ** 2).mean()), np.sqrt((d2 ** 2).mean()))
    _, Rk, tk, r1, r2 = best
    print('OpenEar cochlea registered: %.2f / %.2f mm RMS' % (r1, r2))
    nerve = nerve @ Rk.T + tk
    near = cKDTree(np.concatenate([cochlea, place(P['vestibule'])])).query(nerve)[0]
    fundus = nerve[(near >= 1.5) & (near < 3.0)].mean(0)
    shift = np.array(facial.axis_at(facial.FUNDUS_T)) - fundus
    print('fundus moved %.1f mm: %s' % (np.linalg.norm(shift), shift.round(2)))
    t = t + shift

    # Surfaces, on the labels at twice the voxel size.
    pad = [(0, (-s) % 2) for s in L.shape]
    Lp = np.pad(L, pad)
    blocks = Lp.reshape(Lp.shape[0] // 2, 2, Lp.shape[1] // 2, 2, Lp.shape[2] // 2, 2)
    counts = np.stack([(blocks == k).sum((1, 3, 5)) for k in range(4)])
    counts[0] = np.where(counts[1:].sum(0) >= 4, 0, 99)
    L2 = counts.argmax(0).astype(np.uint8)
    L2 = BB.tidy(L2, 3, min_voxels=8)
    # Where two voxels of one label meet only along an edge, the surface would pinch there; give
    # one of the two voxels beside that edge to the label as well, until there are none.
    for _ in range(20):
        n = 0
        for u, w in ((0, 1), (0, 2), (1, 2)):
            P0 = np.moveaxis(L2, (u, w), (0, 1))
            a, b, c, d = P0[:-1, :-1], P0[1:, :-1], P0[:-1, 1:], P0[1:, 1:]
            for x, y, z, q in ((a, b, c, d), (b, a, d, c)):
                pinch = (x == q) & (x != y) & (x != z)
                y[pinch] = x[pinch]
                n += int(pinch.sum())
        if not n:
            break
    ijk, Q, a_, b_ = BB.interfaces(L2)
    lo_, hi_ = np.minimum(a_, b_), np.maximum(a_, b_)
    V = BB.smooth(ijk.astype(float), Q, lo_.astype(np.int64) * 65536 + hi_, 1.0)
    Q = np.where((a_ != lo_)[:, None], Q[:, ::-1], Q)
    T = np.concatenate([Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]])
    pair = np.tile(lo_.astype(np.int64) * 65536 + hi_, 2)
    pts, verts = {}, []

    def vid(p):
        key = tuple(np.round(p, 5))
        if key not in pts:
            pts[key] = len(verts)
            verts.append(p)
        return pts[key]
    faces = {k: [] for k in ('shell', 1, 2, 3)}
    for key in np.unique(pair):
        la, lb = int(key // 65536), int(key % 65536)
        Vp, Tp = BB.thin(V, T[pair == key], 0.4)
        ids = np.array([vid(p) for p in Vp])
        Tg = ids[Tp]
        if la == 0:
            faces['shell'].append(Tg)          # normals from the bone into the hollow
        else:
            faces[la].append(Tg)
        faces[lb].append(Tg[:, ::-1])
    V = place(world(np.array(verts) * 2 - 0.5))   # coarse voxel corners -> fine index -> viewer
    with open(out, 'w') as f:
        f.write('# The bony labyrinth of a right temporal bone, fitted to Pterion\'s skull by\n'
                '# tools/labyrinth.py (see there). Viewer mm: X = patient left, Y = up, Z = anterior.\n'
                '# Shape: Wuerzburg inner ear dataset, specimen 1, doi:10.5281/zenodo.8277159, CC BY 4.0.\n'
                '# Placement against the internal acoustic canal: OpenEar ZETA, doi:10.5281/zenodo.1473724,\n'
                '# CC BY 4.0. Canal orientations: Della Santina et al., JARO 2005;6:191.\n')
        for p in V:
            f.write('v %.3f %.3f %.3f\n' % tuple(p))
        for name, key in (('cochlea', 1), ('vestibule', 2), ('canals', 3), ('shell', 'shell')):
            f.write('o %s\n' % name)
            for a, b, c in np.concatenate(faces[key]):
                f.write('f %d %d %d\n' % (a + 1, b + 1, c + 1))
    print('wrote %s: %d vertices, %s triangles' % (out, len(V), {k: sum(len(x) for x in v) for k, v in faces.items()}))


if __name__ == '__main__':
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    make(sys.argv[1], sys.argv[2], *sys.argv[3:])
