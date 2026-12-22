"""Lead the arteries of the brain's surface through its fissures and sulci.

The arteries come from another model than the brain. The branches of the middle cerebral artery ran through the
temporal lobe's white matter, and its trunks through the operculum, up to 8 mm from the nearest place where an
artery of that size can lie. The arteries to the cortex run in the subarachnoid space, outside the pia: over the
insula and between the opercula, then along the sulci and over the gyri. No stretch of them is further than FAR
from such space, so none has to stay in the brain.

build_brain.py calls `lead` with the volume of the brain as it is before any vessel has cut into it. Room for an
artery is open space, and the fold where two gyri lie against each other. A stretch that lies deeper than SUNK
in the brain is given a new course: the cheapest way through the volume between its two ends, where brain costs more
the deeper it is, white matter most, and so do dura, other arteries, and distance from where it ran.
The way is smoothed and the tube bent to it, so that it keeps its calibre, its branches and its joins. What
branches off a trunk that moves goes along at its root. build_brain.py then opens the brain round the artery in its
new place, and lines that with cortex.

The arteries that do run through the brain, the perforators, are no wider there than THIN.

Viewer space: X = patient left, Y = superior, Z = anterior, mm.
"""
import math
import re

import numpy as np
from scipy import ndimage as ndi
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

GROUPS = {'Middle cerebral artery', 'Anterior cerebral artery', 'Posterior cerebral artery'}
FIXED = {'Internal carotid artery', 'Circle of Willis', 'Vertebrobasilar system'}
INSIDE = re.compile(r'(antero|postero)(lateral|medial) central branch|striate|thalamo|choroid|collicular|trunk of (left|right) callosomarginal', re.I)
STAYS = re.compile(r'\(P2\)')      # in the ambient cistern already, or within 3 mm of it
SUNK = 1.2       # mm from room for it: an artery deeper in the brain than this is moved
FAR = 10.0       # mm: the furthest it is moved
STEP = 0.7       # mm between the places along a tube
LEAD = 6         # places on either side of a sunken stretch that take part in the move
FADE = 8.0       # mm along a branch over which it goes along with the trunk it comes from
LEFT = 3.0       # mm: build_brain.py opens the brain round what still lies no deeper than this
CLEAR = 0.7      # mm between two arteries that do not hang together
THIN = 0.3       # mm: the widest radius of an artery inside the brain
SHORT = 0.25     # mm: edges shorter than this are closed up before a tube is bent
FOLD = -0.2      # cosine between two triangles side by side, past which the wall is folded
ROUNDS = 12      # times a bend that is too tight is eased
FINE = 1.2       # mm: the longest edge of a tube that is bent


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def finer(v, f, longest):
    """The same surface with no edge longer than this. The points that were there come first."""
    one, at = np.unique(np.round(v, 3), axis=0, return_inverse=True)
    f, v = at.reshape(-1)[f], one.astype(float)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
    for _ in range(8):
        e = np.sort(np.stack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], 1), 2)
        key = e[:, :, 0] * len(v) + e[:, :, 1]
        cut = np.linalg.norm(v[e[:, :, 0]] - v[e[:, :, 1]], axis=2) > longest
        if not cut.any():
            break
        u, inv = np.unique(key[cut], return_inverse=True)
        mid = np.full(key.shape, -1)
        mid[cut] = inv.reshape(-1) + len(v)
        v = np.concatenate([v, (v[u // len(v)] + v[u % len(v)]) / 2])
        n, out = cut.sum(1), [f[~cut.any(1)]]
        for r in range(3):
            a, b, c = (f[:, (r + k) % 3] for k in range(3))
            p, q, s = (mid[:, (r + k) % 3] for k in range(3))
            k = (n == 1) & (p >= 0)
            out += [np.stack([a, p, c], 1)[k], np.stack([p, b, c], 1)[k]]
            k = (n == 2) & (s < 0)
            out += [np.stack([p, b, q], 1)[k], np.stack([a, p, q], 1)[k], np.stack([a, q, c], 1)[k]]
        m, t = mid[n == 3], f[n == 3]
        out += [np.stack([t[:, 0], m[:, 0], m[:, 2]], 1), np.stack([t[:, 1], m[:, 1], m[:, 0]], 1), np.stack([t[:, 2], m[:, 2], m[:, 1]], 1), m]
        f = np.concatenate(out)
    return v, f


def tidy(v, f, short):
    """The same surface without slivers: edges under `short` mm are closed up, and an edge that lies badly between its
    two triangles is turned. A sliver would flip over at the least bend. -> triangles, over the points as they were."""
    f = [list(map(int, t)) for t in f]
    p = v.tolist()
    faces = [set() for _ in p]
    for i, t in enumerate(f):
        for a in t:
            faces[a].add(i)

    def normal(a, b, c):
        a, b, c = p[a], p[b], p[c]
        ux, uy, uz, wx, wy, wz = b[0] - a[0], b[1] - a[1], b[2] - a[2], c[0] - a[0], c[1] - a[1], c[2] - a[2]
        x, y, z = uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx
        return x, y, z, math.sqrt(x * x + y * y + z * z)

    def agree(m, n, least):
        return m[0] * n[0] + m[1] * n[1] + m[2] * n[2] > least * m[3] * n[3]

    def around(a):
        return {b for i in faces[a] for b in f[i]} - {a}

    def shape(a, b, c):
        """1 for an even triangle, 0 for a sliver."""
        s = math.dist(p[a], p[b]) ** 2 + math.dist(p[b], p[c]) ** 2 + math.dist(p[c], p[a]) ** 2
        return 3.4641 * normal(a, b, c)[3] / s if s else 0

    def edges():
        return sorted({(min(a, b), max(a, b)) for t in f if t for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))},
                      key=lambda e: math.dist(p[e[0]], p[e[1]]))

    for a, b in edges():
        if math.dist(p[a], p[b]) >= short:
            break
        both = faces[a] & faces[b]
        if len(both) != 2 or len(around(a) & around(b)) != 2:
            continue
        for keep, go in ((a, b), (b, a)):
            stay = faces[go] - both
            if all(agree(normal(*f[i]), normal(*[keep if x == go else x for x in f[i]]), 0.8) or normal(*f[i])[3] < 1e-3 for i in stay):
                for i in both:
                    for x in f[i]:
                        faces[x].discard(i)
                    f[i] = None
                for i in stay:
                    f[i] = [keep if x == go else x for x in f[i]]
                    faces[keep].add(i)
                faces[go] = set()
                break
    for _ in range(6):
        turned = 0
        for a, b in edges():
            both = faces[a] & faces[b]
            if len(both) != 2:
                continue
            i, j = both
            t = f[i]
            if t[(t.index(a) + 1) % 3] != b:
                i, j = j, i
            c, = set(f[i]) - {a, b}
            d, = set(f[j]) - {a, b}
            if d in around(c):
                continue
            m, n, x, y = normal(a, b, c), normal(b, a, d), normal(a, d, c), normal(d, b, c)
            if min(shape(a, d, c), shape(d, b, c)) <= min(shape(a, b, c), shape(b, a, d)) + 0.02:
                continue
            # Only where the surface is nearly flat there, or it would be cut across a corner.
            if not agree(x, y, 0.85) or not all(agree(q, w, 0.85) for q in (m, n) if q[3] > 1e-2 for w in (x, y)):
                continue
            faces[b].discard(i), faces[a].discard(j), faces[d].add(i), faces[c].add(j)
            f[i], f[j] = [a, d, c], [d, b, c]
            turned += 1
        if not turned:
            break
    return np.array([t for t in f if t])


def unfolded(v, was, f):
    """The wall where it has folded over itself, though it had not before it was bent, evened out."""
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    o = np.lexsort((e[:, 1], e[:, 0]))
    e, of = e[o], np.tile(np.arange(len(f)), 3)[o]
    s = np.nonzero((e[1:] == e[:-1]).all(1))[0]
    one, two, pair = of[s], of[s + 1], e[s]
    A = coo_matrix((np.ones(2 * len(pair)), (np.r_[pair[:, 0], pair[:, 1]], np.r_[pair[:, 1], pair[:, 0]])), (len(v),) * 2).tocsr()
    many = np.maximum(np.asarray(A.sum(1)).ravel(), 1)[:, None]

    def folds(p):
        n = unit(np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]))
        return (n[one] * n[two]).sum(1) < FOLD

    before, v = folds(was), v.copy()
    for _ in range(10):
        bad = np.unique(pair[folds(v) & ~before])
        if not len(bad):
            break
        v[bad] = (v[bad] + (A[bad] @ v) / many[bad]) / 2
    return v


class Tube:
    """A vessel as places along its middle (c, with radius r), joined up in chains, the longest first.
    Each later chain starts at a place of an earlier one."""
    def __init__(self, m, name, v, f):
        self.m, self.name = m, name
        self.v, self.f = finer(v, f, FINE)
        fv, ff = finer(self.v, self.f, 0.5)
        n = len(fv)
        # finer() sorts its points: find ours among them again.
        self.mine = cKDTree(fv).query(self.v)[1]
        e = np.unique(np.sort(np.concatenate([ff[:, [0, 1]], ff[:, [1, 2]], ff[:, [2, 0]]]), 1), axis=0)
        w = np.linalg.norm(fv[e[:, 0]] - fv[e[:, 1]], axis=1) + 1e-6
        A = coo_matrix((w, (e[:, 0], e[:, 1])), (n, n)).tocsr()
        k, lab = connected_components(A, directed=False)
        along = np.zeros(n)
        for i in range(k):
            at = np.nonzero(lab == i)[0]
            d = dijkstra(A, directed=False, indices=at[0])
            d = dijkstra(A, directed=False, indices=at[d[at].argmax()])
            along[at] = d[at]
        band = (along / STEP).astype(int)
        same = band[e[:, 0]] == band[e[:, 1]]
        k, own = connected_components(coo_matrix((np.ones(same.sum()), (e[same, 0], e[same, 1])), (n, n)), directed=False)
        size = np.bincount(own, minlength=k)
        self.c = np.stack([np.bincount(own, fv[:, a], k) for a in range(3)], 1) / size[:, None]
        g = np.unique(np.sort(own[e[~same]], 1), axis=0)
        w = np.linalg.norm(self.c[g[:, 0]] - self.c[g[:, 1]], axis=1) + 1e-6
        G = coo_matrix((w, (g[:, 0], g[:, 1])), (k, k)).tocsr()
        self.own = own[self.mine]
        self.chains, done = [], np.zeros(k, bool)
        _, piece = connected_components(G, directed=False)
        for i in np.unique(piece):
            at = np.nonzero(piece == i)[0]
            d = dijkstra(G, directed=False, indices=at[0])
            a = at[d[at].argmax()]
            root = [a]
            while True:
                d, back, _ = dijkstra(G, directed=False, indices=root, return_predecessors=True, min_only=True)
                d[done | (piece != i)] = -1
                b = d.argmax()
                if d[b] < (0.1 if len(root) == 1 else 2.5):
                    break
                way = [b]
                while back[way[-1]] >= 0:
                    way.append(back[way[-1]])
                self.chains.append(np.array(way[::-1]))
                done[way] = True
                root = np.nonzero(done & (piece == i))[0]
        # Places that are on no chain (stubs) go with the nearest that is.
        on = np.unique(np.concatenate(self.chains)) if self.chains else np.arange(k)
        to = on[cKDTree(self.c[on]).query(self.c)[1]]
        _, _, source = dijkstra(G, directed=False, indices=on, return_predecessors=True, min_only=True)
        self.own = np.where(source >= 0, source, to)[self.own]
        self.t = np.zeros((k, 3))
        self.r = np.full(k, 0.3)
        for ch in self.chains[::-1]:
            self.t[ch] = tangents(self.c[ch])
        x = fv - self.c[own]
        x -= self.t[own] * (x * self.t[own]).sum(1, keepdims=True)
        self.r = np.bincount(own, np.linalg.norm(x, axis=1), k) / size
        self.new, self.wide = self.c.copy(), np.ones(k)

    def bent(self):
        """The points of its wall once its middle runs along `new`, `wide` times as thick."""
        if np.abs(self.new - self.c).max() < 0.02 and self.wide.min() > 0.99:
            return None
        self.f = tidy(self.v, self.f, SHORT * min(1, float(np.median(self.r)) / 0.4))
        used, at = np.unique(self.f, return_inverse=True)
        self.v, self.f, self.own = self.v[used], at.reshape(-1, 3), self.own[used]
        k = len(self.c)
        turn = np.repeat(np.eye(3)[None], k, 0)
        chain_of = np.full(k, -1)
        for i in range(len(self.chains))[::-1]:
            ch = self.chains[i]
            a, b = frames(tangents(self.c[ch])), frames(tangents(self.new[ch]))
            # Both sets of axes are carried along without twist. They are lined up in the middle of the chain.
            j = len(ch) // 2
            t0, t1 = a[j, 2], b[j, 2]
            R = least_turn(t0, t1)
            q = R @ a[j, 0]
            s = np.arctan2(q @ b[j, 1], q @ b[j, 0])
            c_, s_ = np.cos(s), np.sin(s)
            b = np.stack([c_ * b[:, 0] + s_ * b[:, 1], -s_ * b[:, 0] + c_ * b[:, 1], b[:, 2]], 1)
            turn[ch] = np.einsum('nki,nkj->nij', b, a)
            chain_of[ch] = i
        out, total = np.zeros_like(self.v), np.zeros(len(self.v))
        pos = np.zeros(k, int)
        for i in range(len(self.chains))[::-1]:
            pos[self.chains[i]] = np.arange(len(self.chains[i]))
        length = np.array([len(c) for c in self.chains])
        put = np.full((len(self.chains), length.max()), 0)
        for i, ch in enumerate(self.chains):
            put[i, :len(ch)] = ch
        ci, pi = chain_of[self.own], pos[self.own]
        for d in range(-3, 4):
            q = pi + d
            ok = (q >= 0) & (q < length[ci])
            o = put[ci, np.clip(q, 0, length[ci] - 1)]
            x = self.v - self.c[o]
            lengthwise = (x * self.t[o]).sum(1)
            w = np.exp(-(lengthwise / 0.8) ** 2 / 2) * ok + 1e-12 * ok
            y = lengthwise[:, None] * self.t[o] + (x - lengthwise[:, None] * self.t[o]) * self.wide[o][:, None]
            out += w[:, None] * (self.new[o] + np.einsum('nij,nj->ni', turn[o], y))
            total += w
        return unfolded(out / total[:, None], self.v, self.f)


def tangents(c):
    if len(c) < 2:
        return np.tile([0.0, 0, 1], (len(c), 1))
    s = ndi.gaussian_filter1d(c, 1.0, axis=0, mode='nearest')
    return unit(np.gradient(s, axis=0))


def least_turn(a, b):
    v, c = np.cross(a, b), a @ b
    if c < -0.999:
        n = unit(np.cross(a, np.eye(3)[np.abs(a).argmin()]))
        return 2 * np.outer(n, n) - np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def frames(t):
    """Axes along a curve that do not twist about it: rows x, y, tangent."""
    x = unit(np.cross(t[0], np.eye(3)[np.abs(t[0]).argmin()]))
    out = np.empty((len(t), 3, 3))
    for i in range(len(t)):
        if i:
            x = least_turn(t[i - 1], t[i]) @ x
        x = unit(x - t[i] * (x @ t[i]))
        out[i] = x, np.cross(t[i], x), t[i]
    return out


class Space:
    """What it costs to run through each voxel."""
    def __init__(self, L, cls, g, dura):
        kind = np.array([''] + list(cls))
        cortex = np.isin(L, np.nonzero(kind == 'C')[0])
        callosum = np.isin(L, np.nonzero(kind == 'CC')[0])      # the sulcus over it, where the pericallosal arteries run
        fold = np.zeros(L.shape, bool)
        for ax in range(3):
            for s in (1, -1):
                fold |= (cortex & np.roll(cortex | callosum, s, ax) | callosum & np.roll(cortex, s, ax)) & (np.roll(L, s, ax) != L)
        self.g = g
        self.deep = ndi.distance_transform_edt(~((L == 0) | fold), sampling=g.h).astype(np.float32)
        self.off = np.minimum(ndi.distance_transform_edt(L == 0, sampling=g.h), 20).astype(np.float32)   # above the brain
        self.white = np.isin(L, np.nonzero(np.isin(kind, ['WM', 'W', 'CC', 'W4', 'N', 'L', 'V', 'B']))[0])
        self.dura = np.minimum(ndi.distance_transform_edt(~dura, sampling=g.h), 20).astype(np.float32)
        self.inside = L > 0

    def index(self, p):
        return np.clip(((p - self.g.lo) / self.g.h).astype(int), 0, np.array(self.deep.shape) - 1)

    def at(self, a, p, order=1):
        q = np.clip((p - self.g.lo) / self.g.h - 0.5, 0, np.array(a.shape) - 1.001)
        return ndi.map_coordinates(a, q.T, order=order, mode='nearest', output=np.float32)

    def way(self, old, r, start, end, others, wide):
        """The best course for places that lay at `old`, from start to end (None: wherever is best near old[-1])."""
        h, lo = self.g.h, self.g.lo
        pad = FAR + 1
        ends = np.concatenate([old, [start]] + ([[end]] if end is not None else []))
        a, b = self.index(ends.min(0) - pad), self.index(ends.max(0) + pad) + 1
        shape = b - a
        ijk = np.stack(np.meshgrid(*[np.arange(a[d], b[d]) for d in range(3)], indexing='ij'), -1).reshape(-1, 3)
        p = lo + (ijk + 0.5) * h
        far = cKDTree(ends).query(p, distance_upper_bound=pad)[0]
        keep = np.isfinite(far)
        ijk, p, far = ijk[keep], p[keep], far[keep]
        at = tuple(ijk.T)
        deep, off = self.deep[at], self.off[at]
        cost = 1 + 5 * deep + 12 * (self.white[at] & (deep > 0.6)) + (far / 3) ** 2
        cost += 1.5 * np.maximum(off - r - 1.0, 0)
        cost += 25 * np.clip(r + 0.4 - self.dura[at], 0, 1)
        if others is not None:
            d, k = others.query(p, distance_upper_bound=5)
            hit = np.isfinite(d)
            cost[hit] += 30 * np.clip((r + wide[k[hit]] + 0.9 - d[hit]) / 0.9, 0, 1)
        n = len(ijk)
        num = np.full(shape, -1)
        num[tuple((ijk - a).T)] = np.arange(n)
        I, J, W = [], [], []
        for d in np.ndindex(3, 3, 3):
            d = np.array(d) - 1
            if tuple(d) <= (0, 0, 0):
                continue
            q = ijk - a + d
            ok = np.all((q >= 0) & (q < shape), 1)
            i = np.nonzero(ok)[0]
            j = num[tuple(q[ok].T)]
            i, j = i[j >= 0], j[j >= 0]
            I.append(i), J.append(j), W.append((cost[i] + cost[j]) / 2 * h * np.sqrt((d * d).sum()))
        G = coo_matrix((np.concatenate(W), (np.concatenate(I), np.concatenate(J))), (n, n)).tocsr()
        tree = cKDTree(p)
        s = tree.query(start)[1]
        d, back = dijkstra(G, directed=False, indices=s, return_predecessors=True)
        if end is None:
            k = np.linalg.norm(p - old[-1], axis=1)
            e = np.where((deep < 0.6) & (k < FAR), d + 40 * k, np.inf).argmin()
        else:
            e = tree.query(end)[1]
        path = [e]
        while back[path[-1]] >= 0:
            path.append(back[path[-1]])
        path = p[path[::-1]]
        path[0] = start
        if end is not None:
            path[-1] = end
        return self.eased(path, r, end is not None)

    def eased(self, path, r, held):
        """A path from voxel to voxel made smooth, without going back into the brain."""
        path = resampled(path, 0.35)
        first, last = path[0].copy(), path[-1].copy()
        for n in range(30):
            s = ndi.gaussian_filter1d(path, 3.0 if n < 20 else 2.0, axis=0, mode='nearest')
            e = 0.5
            slope = np.stack([self.at(self.deep, s + e * u) - self.at(self.deep, s - e * u) for u in np.eye(3)], 1)
            s -= unit(slope) * np.minimum(self.at(self.deep, s), 0.5)[:, None] * (np.linalg.norm(slope, axis=1) > 0.05)[:, None]
            push = np.stack([self.at(self.dura, s + e * u) - self.at(self.dura, s - e * u) for u in np.eye(3)], 1)
            s += unit(push) * np.clip(r + 0.3 - self.at(self.dura, s), 0, 0.3)[:, None]
            s[0], s[-1] = first, last if held else s[-1]
            path = s
        path = ndi.gaussian_filter1d(path, 1.5, axis=0, mode='nearest')
        path[0] = first
        if held:
            path[-1] = last
        return path


def resampled(p, step=None, share=None):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1) + 1e-9)]
    x = np.linspace(0, s[-1], max(int(s[-1] / step), 2) + 1) if share is None else share * s[-1]
    return np.stack([np.interp(x, s, p[:, k]) for k in range(3)], 1)


def share_of(p):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1) + 1e-9)]
    return s / s[-1]


def radius_of_bend(p):
    """mm, at each place of a curve, over some 4 mm of it."""
    q = np.pad(p, ((3, 3), (0, 0)), mode='edge')
    a, b, c = q[:-6], q[3:-3], q[6:]
    u, v, w = b - a, c - b, c - a
    area = np.linalg.norm(np.cross(u, v), axis=1) / 2
    out = np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1) * np.linalg.norm(w, axis=1) / np.maximum(4 * area, 1e-6)
    out[:3] = out[-3:] = 99
    return ndi.minimum_filter1d(out, 5, mode='nearest')


def eased(p, r):
    """A course with its tightest bends eased."""
    if len(p) < 7:
        return p
    for _ in range(ROUNDS):
        even = ndi.gaussian_filter1d(p, 1.5, axis=0, mode='nearest')
        even[0], even[-1] = p[0], p[-1]
        p = p + (even - p) * np.clip(1.6 - radius_of_bend(p) / (2 * r + 0.6), 0, 1)[:, None]
    return p


def apart(p, old, r, placed):
    """A course moved off the arteries that it did not touch before: beside them, or over them where they cross."""
    if len(p) < 7:
        return p
    others = []
    for was, now, wide in placed:
        if cKDTree(now).query(p)[0].min() > 6:
            continue
        # Where the two hang together, and near it, they may touch.
        d, k = cKDTree(was).query(old)
        near = ndi.distance_transform_edt(d - wide[k] - r > 0.4) if (d - wide[k] - r <= 0.4).any() else np.full(len(p), 99)
        others.append((cKDTree(now), now, wide, np.clip((near - 3) / 5, 0, 1)))
    along = tangents(p)
    ends = np.clip(np.minimum(np.arange(len(p)), np.arange(len(p))[::-1]) / 3, 0, 1)
    for _ in range(40):
        push = np.zeros_like(p)
        for tree, q, wide, free in others:
            d, k = tree.query(p)
            need = np.clip(r + wide[k] + CLEAR - d, 0, None) * free * ends
            if need.max() < 0.05:
                continue
            away = p - q[k]
            away -= along * (away * along).sum(1, keepdims=True)
            push += unit(away) * need[:, None]
        if np.abs(push).max() < 0.05:
            break
        # The whole stretch goes the way most of it is pushed, or it would be torn between two sides.
        push = ndi.gaussian_filter1d(push, 2.0, axis=0, mode='nearest') * 1.2
        push[0] = push[-1] = 0
        p = p + push * np.minimum(1, 0.5 / np.maximum(np.linalg.norm(push, axis=1, keepdims=True), 1e-9))
    return p


def runs(bad, join):
    """[first, last] of each stretch of `bad`, those less than `join` apart as one."""
    out = []
    for i in np.nonzero(bad)[0]:
        if out and i - out[-1][1] <= join:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def lead(parts, mesh, L, cls, g, dura):
    """New points for the arteries that move: (id, mirrored) -> (points, triangles). parts: the entries of the atlas; mesh(m, mirrored)."""
    space = Space(L, cls, g, dura)
    movable, along, still = [], [], []
    for m in parts:
        if m['kind'] != 'artery' or m['group'] not in GROUPS | FIXED:
            continue
        for mirrored in (False, True) if m.get('mirrorName') else (False,):
            name = m['mirrorName'] if mirrored else m['name']
            t = Tube(m, name, *mesh(m, mirrored))
            t.mirrored = mirrored
            (still if m['group'] in FIXED or STAYS.search(name) else along if INSIDE.search(name) and 'aracentral' not in name else movable).append(t)
    # Trunks first, so that each branch finds what it comes from in its new place.
    movable.sort(key=lambda t: -(np.percentile(t.r, 90) + (10 if re.search(r'\(M1\)', t.name) else 5 if re.search(r'\(M2\)|trunk of inferior', t.name) else 0)))
    before = {id(t): space.at(space.deep, t.c) for t in movable}
    placed = [(t.c, t.c, t.r) for t in still]
    result = {}

    def root(p, r):
        """How much what a tube hangs on here has moved, if there is anything."""
        best = None
        for old, new, wide in placed:           # trunks come first, and go before a branch that starts beside it
            d = np.linalg.norm(old - p, axis=1) - wide
            k = d.argmin()
            if d[k] < 0.4:
                return new[k] - old[k]
            if d[k] < r + 0.9 and (best is None or d[k] < best[0]):
                best = (d[k], new[k] - old[k])
        return None if best is None else best[1]

    def stretch(old, new, r, i, j, a, b, rooted, crowd, wide):
        """`new` with the places i to j on a new course. a, b: how much what the ends of the chain hang on has moved."""
        start, end = new[i], new[j]
        fork = min(3, len(old) - 2) if rooted and i == 0 and np.linalg.norm(a) > 0.3 else 0      # these go with the trunk
        i = max(i, fork)
        loose = [space.at(space.deep, old[e:e + 1])[0] > 0.5 for e in (0, len(old) - 1)]
        if i == fork:
            start = old[i] + (a if a is not None else 0)
        if j == len(old) - 1:
            end = old[-1] + (b if b is not None else 0)
            if b is None and loose[1]:
                end = None
        piece, turn = old[i:j + 1], i == 0 and a is None and not rooted and loose[0] and end is not None
        if turn:                       # free where it starts: from the other end
            piece, start, end = piece[::-1], end, None
        got = resampled(space.way(piece, float(np.median(r[i:j + 1])), start, end, crowd, wide), share=share_of(piece))
        out = new.copy()
        out[i:j + 1] = got[::-1] if turn else got
        if fork:
            out[:fork] = old[:fork] + a
        return out

    for t in movable:
        for n, ch in enumerate(t.chains):
            old, r = t.c[ch], t.r[ch]
            k = len(ch)
            a = t.new[ch[0]] - old[0] if n else root(old[0], r[0])
            b = root(old[-1], r[-1])
            deep = space.at(space.deep, old) > SUNK
            for u, at in ((a, 0), (b, k - 1)):
                if u is not None and np.linalg.norm(u) > 0.3:       # the further its root goes, the more of it goes along
                    n_ = 1 + int(1.5 * np.linalg.norm(u) / STEP)
                    deep[slice(0, n_) if at == 0 else slice(max(k - n_, 0), k)] = True
            new = old.copy()
            others = placed
            wide = np.concatenate([q[2] for q in others]) if others else np.zeros(0)
            crowd = cKDTree(np.concatenate([q[1] for q in others])) if others else None
            for i, j in runs(deep, LEAD):
                best = None
                for more in (LEAD, LEAD + 8, LEAD + 16, LEAD + 26):     # the longer the stretch, the more gently it can turn
                    p, q = max(i - more, 0), min(j + more, k - 1)
                    p, q = 0 if p < LEAD else p, k - 1 if q > k - 1 - LEAD else q
                    got = eased(stretch(old, new, r, p, q, a, b, n > 0, crowd, wide), r)
                    bend = radius_of_bend(got)[max(p - 6, 0):q + 7]
                    tight = (bend / (r[max(p - 6, 0):q + 7] + 0.35)).min()
                    if best is None or tight > 1.15 * best[0]:
                        best = (tight, got)
                    if tight > 1.6 or (p == 0 and q == k - 1):
                        break
                new = best[1]
            if np.abs(new - old).max() > 0.05 or n == 0:
                new = eased(apart(new, old, r, placed), r)
            t.new[ch] = new
        placed.append((t.c, t.new, t.r))
    for t in along:      # perforators and the like: the root goes with what it hangs on
        for n, ch in enumerate(t.chains):
            old = t.c[ch]
            s = share_of(old) * np.linalg.norm(np.diff(old, axis=0), axis=1).sum()
            move = np.zeros_like(old)
            for u, d in ((t.new[ch[0]] - old[0] if n else root(old[0], t.r[ch[0]]), s), (root(old[-1], t.r[ch[-1]]), s[-1] - s)):
                if u is not None:
                    x = np.clip(1 - d / FADE, 0, 1)
                    move += u * (x * x * (3 - 2 * x))[:, None]
            now = old + move
            # Clear of the trunks that have come to lie where it runs, but for its root.
            for a, b, wide in placed:
                if np.abs(b - a).max() < 0.3:
                    continue
                for _ in range(4):
                    d, q = cKDTree(b).query(now)
                    away = np.clip(wide[q] + t.r[ch] + 0.1 - d, 0, None) * np.clip(np.minimum(s, s[-1] - s) / 2 - 0.5, 0, 1)
                    if away.max() < 0.05 or away.max() > 2.5:
                        break
                    now = now + ndi.gaussian_filter1d(unit(now - b[q]) * away[:, None], 1.5, axis=0, mode='nearest')
            t.new[ch] = now
        placed.append((t.c, t.new, t.r))

    print('  arteries: places in the brain, before and after; and how far they moved')
    for t in movable + along:
        d = space.at(space.deep, t.new)
        x = space.at(space.inside.astype(np.float32), t.new) > 0.5
        want = np.where(x & (d > (SUNK if id(t) not in before else LEFT)), np.minimum(1, THIN / np.maximum(t.r, 0.01)), 1.0)
        for ch in t.chains:
            low = ndi.minimum_filter1d(want[ch], 3, mode='nearest')
            want[ch] = np.minimum(low, 1) if len(ch) < 5 else ndi.gaussian_filter1d(low, 1.5, mode='nearest')
        t.wide = want
        if id(t) in before and ((before[id(t)] > SUNK).any() or np.abs(t.new - t.c).max() > 0.3):
            print('    %-62s %3d -> %3d of %3d, deepest %.1f -> %.1f, moved %.1f; thinned %d' % (
                t.name, (before[id(t)] > SUNK).sum(), (d > SUNK).sum(), len(d), before[id(t)].max(), d.max(), np.linalg.norm(t.new - t.c, axis=1).max(), (want < 0.95).sum()))
        elif id(t) not in before and want.min() < 0.95:
            print('    %-62s thinned at %d of %d places, from %.2f mm at most' % (t.name, (want < 0.95).sum(), len(want), t.r[want < 0.95].max()))
        v = t.bent()
        if v is not None:
            result[t.m['id'], t.mirrored] = (v, t.f)
    return result, movable + along
