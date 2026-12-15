"""The evaluator's own picture of the head.

The evaluator does not ask the viewer anything. It reads the same mesh files the viewer is
built from (data/atlas.json, data/atlas.bin) and works out for itself, on the grid the cuts
are stored in, where the bone is and which bone it is. That takes a few seconds, so the result
is kept in arena/.cache and reused until the atlas files change.

Viewer space: X = patient left, Y = superior, Z = anterior, millimetres.
Arrays over the grid are indexed [z, y, x], which is the order the viewer stores its volume in.
"""
import hashlib
import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(ROOT, 'arena', '.cache')
JITTER = (0.013, 0.007)  # mm: keeps the test lines off the edges between triangles


class Atlas:
    def __init__(self):
        with open(os.path.join(DATA, 'atlas.json')) as f:
            self.meta = json.load(f)
        self.buf = np.fromfile(os.path.join(DATA, 'atlas.bin'), dtype=np.uint8)
        self.parts = self.meta['parts']
        self.by_name = {}
        for p in self.parts:
            self.by_name.setdefault(p['name'], []).append(p)

    def mesh(self, part):
        """Vertices (n, 3) float64 and triangles (m, 3) of one part."""
        v = np.frombuffer(self.buf, dtype='<f4', count=part['vCount'] * 3, offset=part['vOff']).reshape(-1, 3)
        f = np.frombuffer(self.buf, dtype='<u2', count=part['iCount'], offset=part['iOff']).reshape(-1, 3)
        return v.astype(np.float64), f.astype(np.int64)

    def named(self, name):
        """All meshes with this name, merged."""
        vs, fs, base = [], [], 0
        for p in self.by_name[name]:
            v, f = self.mesh(p)
            vs.append(v); fs.append(f + base); base += len(v)
        return np.vstack(vs), np.vstack(fs)

    def stamp(self):
        h = hashlib.sha256()
        for n in ('atlas.json', 'atlas.bin'):
            st = os.stat(os.path.join(DATA, n))
            h.update(('%s %d %d' % (n, st.st_size, int(st.st_mtime))).encode())
        return h.hexdigest()[:16]


class Grid:
    """The grid the viewer keeps its cuts on: `size` cells of `voxel` mm from the corner `origin`."""

    def __init__(self, size, origin, voxel):
        self.nx, self.ny, self.nz = (int(v) for v in size)
        self.origin = np.asarray(origin, dtype=np.float64)
        self.voxel = float(voxel)
        self.shape = (self.nz, self.ny, self.nx)

    def key(self):
        return '%d-%d-%d-%s-%.3f' % (self.nx, self.ny, self.nz, ','.join('%.3f' % v for v in self.origin), self.voxel)

    def centres(self, idx):
        """World positions of cells given as an (n, 3) array of [z, y, x] indices."""
        return self.origin + (idx[:, ::-1] + 0.5) * self.voxel

    def cell_of(self, pts):
        """[z, y, x] index of the cell holding each point, and whether it is inside the grid."""
        ijk = np.floor((pts - self.origin) / self.voxel).astype(np.int64)
        ok = np.all((ijk >= 0) & (ijk < np.array([self.nx, self.ny, self.nz])), axis=1)
        ijk = np.clip(ijk, 0, np.array([self.nx, self.ny, self.nz]) - 1)
        return ijk[:, 2], ijk[:, 1], ijk[:, 0], ok

    def sample(self, vol, pts, outside=0):
        z, y, x, ok = self.cell_of(pts)
        out = vol[z, y, x]
        if not ok.all():
            out = np.where(ok, out, outside)
        return out


def voxelise(grid, v, f):
    """Cells whose centre is inside a closed mesh: a boolean volume [z, y, x].

    A line along x crosses a closed surface an even number of times and is inside it between an
    odd crossing and the next. Every triangle is tested against the lines that pass through its
    shadow on the y-z plane.
    """
    vox, o = grid.voxel, grid.origin
    inside = np.zeros(grid.shape, dtype=bool)
    tri = v[f]                                            # (m, 3 corners, xyz)
    y, z = tri[:, :, 1] - JITTER[0], tri[:, :, 2] - JITTER[1]
    j0 = np.clip(np.ceil((y.min(1) - o[1]) / vox - 0.5).astype(np.int64), 1, grid.ny - 2)
    j1 = np.clip(np.floor((y.max(1) - o[1]) / vox - 0.5).astype(np.int64), 1, grid.ny - 2)
    k0 = np.clip(np.ceil((z.min(1) - o[2]) / vox - 0.5).astype(np.int64), 1, grid.nz - 2)
    k1 = np.clip(np.floor((z.max(1) - o[2]) / vox - 0.5).astype(np.int64), 1, grid.nz - 2)
    wj, wk = j1 - j0 + 1, k1 - k0 + 1
    keep = (wj > 0) & (wk > 0)
    t_all = np.nonzero(keep)[0]
    cols, xs = [], []
    for part in np.array_split(t_all, max(1, len(t_all) // 200000)):
        if not len(part):
            continue
        n = wj[part] * wk[part]
        owner = np.repeat(part, n)
        local = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        j = j0[owner] + local % wj[owner]
        k = k0[owner] + local // wj[owner]
        py = o[1] + (j + 0.5) * vox + JITTER[0]
        pz = o[2] + (k + 0.5) * vox + JITTER[1]
        a, b, c = v[f[owner, 0]], v[f[owner, 1]], v[f[owner, 2]]
        d = (b[:, 1] - a[:, 1]) * (c[:, 2] - a[:, 2]) - (c[:, 1] - a[:, 1]) * (b[:, 2] - a[:, 2])
        ok = np.abs(d) > 1e-12
        d = np.where(ok, d, 1.0)
        w1 = ((py - a[:, 1]) * (c[:, 2] - a[:, 2]) - (c[:, 1] - a[:, 1]) * (pz - a[:, 2])) / d
        w2 = ((b[:, 1] - a[:, 1]) * (pz - a[:, 2]) - (py - a[:, 1]) * (b[:, 2] - a[:, 2])) / d
        hit = ok & (w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)
        cols.append((j + k * grid.ny)[hit])
        xs.append((a[:, 0] + w1 * (b[:, 0] - a[:, 0]) + w2 * (c[:, 0] - a[:, 0]))[hit])
    if not cols:
        return inside
    col, x = np.concatenate(cols), np.concatenate(xs)
    order = np.lexsort((x, col))
    col, x = col[order], x[order]
    # A crossing on an edge shared by two triangles is found twice: keep one.
    dup = np.zeros(len(col), dtype=bool)
    dup[1:] = (col[1:] == col[:-1]) & (x[1:] - x[:-1] < 1e-4)
    col, x = col[~dup], x[~dup]
    start = np.ones(len(col), dtype=bool)
    start[1:] = col[1:] != col[:-1]
    first = np.maximum.accumulate(np.where(start, np.arange(len(col)), 0))
    rank = np.arange(len(col)) - first
    count = np.bincount(col, minlength=grid.ny * grid.nz)
    even = count[col] % 2 == 0                            # a column with an odd count is left empty
    enter = even & (rank % 2 == 0)
    e = np.nonzero(enter)[0]
    f0 = (x[e] - o[0]) / vox - 0.5
    f1 = (x[e + 1] - o[0]) / vox - 0.5
    i0, i1 = np.ceil(f0).astype(np.int64), np.floor(f1).astype(np.int64)
    thin = i0 > i1
    mid = np.round((f0 + f1) / 2).astype(np.int64)
    i0, i1 = np.where(thin, mid, i0), np.where(thin, mid, i1)
    i0, i1 = np.clip(i0, 1, grid.nx - 2), np.clip(i1, 1, grid.nx - 2)
    diff = np.zeros((grid.ny * grid.nz, grid.nx + 1), dtype=np.int32)
    np.add.at(diff, (col[e], i0), 1)
    np.add.at(diff, (col[e], i1 + 1), -1)
    return (np.cumsum(diff, axis=1)[:, :grid.nx] > 0).reshape(grid.shape)


def surface(v, f):
    """Centre, area and outward unit normal of every triangle."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1) / 2
    n = n / np.maximum(2 * area, 1e-12)[:, None]
    cen = (a + b + c) / 3
    # Meshes in this atlas wind outward; check, and turn the normals round if this one does not.
    if np.sum(area * np.einsum('ij,ij->i', n, cen - v.mean(0))) < 0:
        n = -n
    return cen, area, n


SKIP_GROUPS = ('Cervical spine', 'Teeth')
SKIP_NAMES = ('Hyoid bone',)


def load(grid):
    """Atlas, bone names and the owner volume (0 = not bone, else index into names + 1)."""
    atlas = Atlas()
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, 'bone-%s-%s.npz' % (atlas.stamp(), hashlib.sha256(grid.key().encode()).hexdigest()[:10]))
    bones = [p for p in atlas.parts if p['kind'] == 'bone' and p['group'] not in SKIP_GROUPS and p['name'] not in SKIP_NAMES]
    names = [p['name'] for p in bones]
    if os.path.exists(path):
        z = np.load(path)
        if list(z['names']) == names:
            return atlas, names, z['owner']
    owner = np.zeros(grid.shape, dtype=np.uint8)
    for i, p in enumerate(bones):
        v, f = atlas.mesh(p)
        inside = voxelise(grid, v, f)
        owner[inside & (owner == 0)] = i + 1
    np.savez_compressed(path, owner=owner, names=np.array(names))
    return atlas, names, owner


# ---------------------------------------------------------------- landmarks
#
# Everything the evaluator measures a craniotomy against is found from the meshes, not typed in
# by hand: the pterion (where the frontal, parietal, temporal and sphenoid bones meet), the end
# of the internal carotid artery (the deep target a pterional approach is made for), the orbit,
# the cranial cavity, and the surface of the brain that lies under the skull.

LANDMARK_VERSION = 6
LOBES = ('Frontal lobe', 'Parietal lobe', 'Temporal lobe', 'Occipital lobe', 'Limbic lobe and insula')


def _nearest(a, b):
    """For each point of a, the distance to the nearest point of b."""
    out = np.empty(len(a))
    for i in range(0, len(a), 400):
        out[i:i + 400] = np.sqrt(((a[i:i + 400, None, :] - b[None, :, :]) ** 2).sum(2).min(1))
    return out


def sphere_dirs(n):
    """n directions spread evenly over the sphere."""
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = np.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)


def march(grid, vols, start, dirs, t0, t1, step):
    """Walk from `start` along `dirs` and report, for each volume, whether the walk met it
    (and for the first volume, how far along)."""
    n = len(dirs)
    met = [np.zeros(n, dtype=bool) for _ in vols]
    first = np.full(n, np.inf)
    for t in np.arange(t0, t1, step):
        p = start + dirs * t
        for k, vol in enumerate(vols):
            hit = grid.sample(vol, p).astype(bool)
            if k == 0:
                first[hit & ~met[0]] = t
            met[k] |= hit
    return met, first


def landmarks(grid, atlas, names, owner, side=-1):
    """Landmarks for one side (-1 = patient's right, the side of negative x)."""
    import pickle
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, 'landmarks-%s-%s-%d-v%d.pkl' % (
        atlas.stamp(), hashlib.sha256(grid.key().encode()).hexdigest()[:10], side, LANDMARK_VERSION))
    if os.path.exists(path):
        with open(path, 'rb') as f:
            return pickle.load(f)
    R = 'Right' if side < 0 else 'Left'
    bone = owner > 0
    L = {'side': side}

    # Pterion: the point of the sphenoid's greater wing nearest to all three of its neighbours.
    def lattice(name):
        idx = np.argwhere(owner == names.index(name) + 1)
        c = grid.centres(idx[(idx % 3 == 0).all(1)])
        return c[c[:, 0] * side > 35]
    S, others = lattice('Sphenoid bone'), [lattice(n) for n in ('Frontal bone', R + ' parietal bone', R + ' temporal bone')]
    worst = np.maximum.reduce([_nearest(S, o) for o in others])
    L['pterion'] = S[np.argsort(worst)[:5]].mean(0)

    # The carotid bifurcation: where the internal carotid gives off the middle cerebral artery.
    vi, _ = atlas.named('Right internal carotid artery, intracranial part')
    vm, _ = atlas.named('Sphenoid part of right middle cerebral artery (M1)')
    tip = vi[_nearest(vi, vm) < 1.5].mean(0)
    L['carotid'] = tip * np.array([-side, 1, 1])  # the atlas models vessels on the right; mirror for the left

    # The orbit: everything that can be seen from the back of the eyeball before a wall is met.
    vo, _ = atlas.named(R + ' optic nerve')
    globe = vo[np.argmax(vo[:, 2])].copy()
    L['globe'] = globe
    dirs = sphere_dirs(30000)
    (hit,), first = march(grid, [bone], globe, dirs, 0.4, 30, 0.4)
    wall_pts = globe + dirs[hit] * first[hit][:, None]
    wz, wy, wx, _ = grid.cell_of(wall_pts)
    wall_dir = dirs[hit]
    # The roof and the lateral wall are the parts a pterional approach can stray into.
    risk = (wall_dir[:, 1] > 0.15) | (wall_dir[:, 0] * side > 0.15)
    L['orbit_wall'] = np.unique(np.stack([wz, wy, wx], 1)[risk], axis=0)
    orbit = np.zeros(grid.shape, dtype=bool)
    for t in np.arange(0, 30, 0.4):
        inside = hit & (first > t)
        z, y, x, _ = grid.cell_of(globe + dirs[inside] * t)
        orbit[z, y, x] = True
    L['orbit'] = np.argwhere(orbit)

    # The cranial cavity: space with bone on all six sides.
    skull = bone & (owner != names.index('Mandible') + 1)
    closed = np.ones(grid.shape, dtype=bool)
    for ax in range(3):
        closed &= np.logical_or.accumulate(skull, axis=ax)
        closed &= np.flip(np.logical_or.accumulate(np.flip(skull, ax), axis=ax), ax)
    cavity = closed & ~bone & ~orbit
    L['where'] = {}
    for p in atlas.parts:
        if p['kind'] in ('artery', 'vein', 'nerve'):
            v, _ = atlas.mesh(p)
            w = L['where'].setdefault(p['name'], [0.0, 0.0, 0])
            n = w[2] + len(v)
            w[0] = (w[0] * w[2] + grid.sample(cavity, v).sum()) / n
            w[1] = (w[1] * w[2] + grid.sample(orbit, v).sum()) / n
            w[2] = n

    # The brain surface under the skull on this side: triangles with bone a few mm outside them.
    cens, areas, norms, gyri, groups, gaps = [], [], [], [], [], []
    for p in atlas.parts:
        if p['kind'] != 'brain' or p['group'] not in LOBES or not p['name'].startswith(R):
            continue
        v, f = atlas.mesh(p)
        cen, area, n = surface(v, f)
        (_,), gap = march(grid, [bone], cen, n, 0.4, 10, 0.4)
        keep = np.isfinite(gap) & (np.linalg.norm(cen - L['pterion'], axis=1) < 75)
        cens.append(cen[keep]); areas.append(area[keep]); norms.append(n[keep]); gaps.append(gap[keep])
        gyri += [p['name']] * int(keep.sum()); groups += [p['group']] * int(keep.sum())
    L['cortex'] = {'cen': np.vstack(cens), 'area': np.concatenate(areas), 'normal': np.vstack(norms),
                   'gap': np.concatenate(gaps), 'gyrus': np.array(gyri), 'lobe': np.array(groups)}
    # The sphenoid ridge: bone wedged between the frontal and the temporal lobe (it lies in the
    # stem of the Sylvian fissure), from 8 to 26 mm deep to the pterion. The first 8 mm is the
    # thickness of the skull there, and comes away with the flap.
    P = L['pterion']
    idx = np.argwhere(bone)
    cen = grid.centres(idx)
    deep = (cen[:, 0] - P[0]) * -side
    box = (deep > 8) & (deep < 26) & (np.abs(cen[:, 1] - P[1]) < 22) & (cen[:, 2] > P[2] - 24) & (cen[:, 2] < P[2] + 16)
    c = L['cortex']
    near_f = _nearest(cen[box], c['cen'][c['lobe'] == 'Frontal lobe']) < 8
    near_t = _nearest(cen[box], c['cen'][c['lobe'] == 'Temporal lobe']) < 8
    L['ridge'] = idx[box][near_f & near_t]
    with open(path, 'wb') as f:
        pickle.dump(L, f)
    return L
