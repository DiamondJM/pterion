#!/usr/bin/env python3
"""Bring the brain and its vessels back under the dura where they came through it.

Usage:  python3 tools/build_under.py [atlas folder]     (after tools/build_caudate.py; once per atlas)

The dura folds in along the sphenoid ridge, between the frontal and the temporal lobe. The gyri on either side of it
overlapped that fold, and in places came out where the ridge of bone lies, with their pia. The superficial middle
cerebral vein ran straight through it, and was torn there. Over the petrous bone a temporal branch of the middle
cerebral artery dipped through the floor in the same way. SITES are those two places, on both sides.

1.  Which side of the dura is the brain's is found by filling the space from the middle of the brain, with the foramen
    magnum closed.
2.  A vessel that is in the dura, or through it, gets a new middle line: pushed in until its wall is clear, and evened
    out. It gets a new wall round that line,
    unless it has branches: then its own is taken along. The vein goes first, and runs behind the ridge.
3.  Brain in the dura, or in the vein, is pushed back. The push is one smooth shift of space, so that neighbouring
    gyri, the white matter and the pia move together and stay in touch. The other vessels go with the brain they lie
    on, or with the vein if they join it, and the brain gives way under those that lay on its surface.

Needs numpy and scipy.
"""
import json
import multiprocessing
import os
import re
import sys

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_layers as BL  # noqa: E402
import build_vessels as BV  # noqa: E402
import courses  # noqa: E402

SITES = [((27, -8, 30), (53, 24, 48)), ((49, -12, -33), (62, 2, -17))]     # mm, on the left; the right is its mirror image
EDGE = 5.0            # mm about a site over which the work fades out
AROUND = 14.0         # mm about a site that is looked at
H = 0.3               # mm: voxels there
SEED = (25, 40, 0)    # a place in the brain
MAGNUM = -38.0        # y, mm: the foramen magnum is closed at this height
LID = 5.0             # mm under the dura: a vessel deeper than this lies in a fissure
CLEAR = 0.25          # mm between the brain and the dura
GAP = 0.2             # mm between a vessel's wall and the dura
BED = 0.7             # brain keeps clear of this share of a vessel's radius
VEIN = 1.05           # mm: radius of the superficial middle cerebral vein on either side of where it was torn
GROOVE = 0.4          # under a vessel on the brain the surface lies this share of its radius below its middle,
SLOPE = 0.7           # and rises again this steeply beside it
ON = 0.5              # mm: a vessel whose middle was no deeper in the brain than this was on it
SIDES = 12            # corners of a new tube
STUB = 20             # places along a vessel: a shorter chain is a shred of its wall
FIRST = ('FJ5194', 'FJ5194-L')   # its trunk, on either side: the shorter parts of that name join it, and go with it
# These lie under the dura all the way. Veins that go into a sinus, and the trunks at the base, are let be.
UNDER = re.compile(r'polar temporal artery|lateral frontobasal artery|middle temporal branch of (right|left) middle cerebral', re.I)
HOLD = (2.0, 14.0)    # mm from the middle of the vein: up to where a vessel goes with it, and from where on it does not
BELOW = re.compile(r'cerebell|pontine|medullary|vermis', re.I)       # under the tentorium: not touched
UPPER, LOWER = 'Frontal lobe', 'Temporal lobe'     # the lobes either side of the fold


def sides(sac):
    """The brain's side of the vault's dura, and the outside, in voxels of 0.5 mm."""
    h = 0.5
    g = BB.Grid(sac[0].min(0) - 6, sac[0].max(0) + 6, h)
    wall = BL.filled([sac], g)
    j = int((MAGNUM - g.lo[1]) / h)
    wall[:, j:j + 2] |= ndi.binary_fill_holes(wall[:, j])[:, None]
    lab, _ = ndi.label(ndi.distance_transform_edt(~wall) * h > 1.0)
    a, b = lab[tuple(((np.array(SEED) - g.lo) / h).astype(int))], lab[2, -3, 2]
    assert a and b and a != b, 'the dura does not close'
    return lab == a, lab == b, g


class Site:
    """The space about one site: how far each place is from the brain's side of the dura."""
    def __init__(self, lo, hi, sac, coarse):
        self.lo, self.hi = np.array(lo, float), np.array(hi, float)
        g = self.g = BB.Grid(self.lo - AROUND, self.hi + AROUND, H)
        wall = BL.filled([sac], g)
        centre = [g.lo[d] + (np.arange(g.shape[d]) + 0.5) * H for d in range(3)]
        inn, out, cg = coarse
        at = np.ix_(*[np.clip(((centre[d] - cg.lo[d]) / cg.h).astype(int), 0, inn.shape[d] - 1) for d in range(3)])
        inn, out = inn[at] & ~wall, out[at] & ~wall
        # Both are grown through the free space until they meet the dura.
        while True:
            a = ndi.binary_dilation(inn) & ~wall & ~out
            b = ndi.binary_dilation(out) & ~wall & ~a
            if a.sum() == inn.sum() and b.sum() == out.sum():
                break
            inn, out = a, b
        self.inn, self.out = inn, out
        self.off = BL.Field(self.signed(inn), g)

    @staticmethod
    def signed(m):
        """mm to the edge of the mask: > 0 outside it."""
        d = np.where(m, H / 2 - ndi.distance_transform_edt(m) * H, ndi.distance_transform_edt(~m) * H - H / 2)
        return ndi.gaussian_filter(d, 1.0)

    def weight(self, p):
        """1 in the site, 0 from EDGE mm about it on."""
        d = np.linalg.norm(np.maximum(np.maximum(self.lo - p, p - self.hi), 0), axis=1)
        t = np.clip(1 - d / EDGE, 0, 1)
        return t * t * (3 - 2 * t)

    def near(self, p):
        return np.all((p > self.g.lo + 1) & (p < self.g.lo + np.array(self.g.shape) * H - 1), 1)

    def halves(self, geo, parts):
        """For the lobes on either side of the fold, the way from any place to the nearest that is on their side."""
        group = {}
        for name in (UPPER, LOWER):
            group[name] = BL.filled([geo[p['id']] for p in parts if p['kind'] == 'brain' and p['group'] == name], self.g) & self.inn
        self.home = {}
        if not all(m.any() for m in group.values()):
            return
        d = {k: ndi.distance_transform_edt(~m) for k, m in group.items()}
        for k, o in ((UPPER, LOWER), (LOWER, UPPER)):
            self.home[k] = ndi.distance_transform_edt(~(self.inn & (d[k] <= d[o])), return_distances=False, return_indices=True)

    def need(self, p, lobe=None):
        """The way each place has to go to lie CLEAR under the dura."""
        s = self.off.at(p)
        out = -np.maximum(s + CLEAR, 0)[:, None] * self.off.slope(p, 0.5)
        far = s > 0.4
        if lobe in self.home and far.any():
            q = p[far]
            i = tuple(np.clip(((q - self.g.lo) / H).astype(int), 0, np.array(self.g.shape) - 1).T)
            to = self.g.lo + (np.stack([a[i] for a in self.home[lobe]], 1) + 0.5) * H - q
            n = np.linalg.norm(to, axis=1, keepdims=True)
            out[far] = to * (n + CLEAR) / np.maximum(n, 1e-6)
        return out


def nearest_on(line, p):
    """The nearest place on a line of points to each of p, and how far along the line it is, in points."""
    k = cKDTree(line).query(p, 3)[1]
    best, where, along = np.full(len(p), np.inf), np.zeros_like(p), np.zeros(len(p))
    for c in range(k.shape[1]):
        for d in (0, -1):
            i = np.clip(k[:, c] + d, 0, len(line) - 2)
            a, e = line[i], line[i + 1] - line[i]
            t = np.clip(((p - a) * e).sum(1) / np.maximum((e * e).sum(1), 1e-9), 0, 1)
            q = a + t[:, None] * e
            r = np.linalg.norm(p - q, axis=1)
            m = r < best
            best[m], where[m], along[m] = r[m], q[m], (i + t)[m]
    return where, along


def swept(p, r):
    """A round tube along a line, closed and drawn in a little at its ends."""
    t = courses.tangents(p)
    x = courses.frames(t)
    a = np.arange(SIDES) * 2 * np.pi / SIDES
    ring = np.cos(a)[:, None, None] * x[None, :, 0] + np.sin(a)[:, None, None] * x[None, :, 1]
    v = (p + r[:, None] * ring).transpose(1, 0, 2).reshape(-1, 3)
    n, k = len(p), np.arange(SIDES)
    a, b = np.arange(n - 1)[:, None] * SIDES + k, np.arange(n - 1)[:, None] * SIDES + (k + 1) % SIDES
    f = [np.stack([a, b, b + SIDES], -1).reshape(-1, 3), np.stack([a, b + SIDES, a + SIDES], -1).reshape(-1, 3)]
    v = np.concatenate([v, [p[0] - 0.5 * r[0] * t[0], p[-1] + 0.5 * r[-1] * t[-1]]])
    end = (n - 1) * SIDES
    f += [np.stack([np.full(SIDES, len(v) - 2), (k + 1) % SIDES, k], 1), np.stack([np.full(SIDES, len(v) - 1), end + k, end + (k + 1) % SIDES], 1)]
    return v, np.concatenate(f)


def carried(v, look, mine, olds, news):
    """A vessel's wall, taken from its old lines to the new, each cross-section as it is."""
    out = v.copy()
    for n, (c, p) in enumerate(zip(olds, news)):
        k = np.flatnonzero(mine == n)
        s = look[n][1][k]
        turn = np.array([courses.least_turn(x, y) for x, y in zip(courses.tangents(c), courses.tangents(p))])[np.round(s).astype(int)]
        at = lambda x: np.stack([np.interp(s, np.arange(len(x)), x[:, d]) for d in range(3)], 1)
        out[k] = at(p) + np.einsum('nij,nj->ni', turn, v[k] - at(c))
    return out


def relaid(site, m, v, f, first, placed, clear, radius=None):
    """A vessel led anew: (points, triangles, its old and new lines, their radius), or None. `first(p)`: how far it
    goes with what it lies on. `clear`: it is then pushed out of the dura and off the vessels in `placed`, and gets a new
    wall if it has no branches."""
    tube = courses.Tube(m, m['name'], *BB.weld(v, f))
    chains = [ch for ch in tube.chains if len(ch) >= STUB] or tube.chains[:1]
    if not chains or len(chains[0]) < 4:
        return None
    olds = [ndi.gaussian_filter1d(tube.c[ch], 1.0, axis=0, mode='nearest') for ch in chains]
    news, far = [], 0
    for ch, c in zip(chains, olds):
        u = first(c)
        p = c + ndi.gaussian_filter1d(u, 2.0, axis=0, mode='nearest')
        if clear:
            w = site.weight(c)
            in_ = site.near(c)
            r = np.full(len(ch), radius or np.median(tube.r[ch]))
            def push(p):
                u = np.zeros_like(p)
                u[in_] = -np.maximum(site.off.at(p[in_]) + r[in_] + GAP, 0)[:, None] * site.off.slope(p[in_], 0.6)
                for line, size in placed:
                    q, _ = nearest_on(line, p)
                    d = np.linalg.norm(p - q, axis=1)
                    u += (np.maximum(r + size + 0.05 - d, 0) / np.maximum(d, 1e-3))[:, None] * (p - q)
                return u * w[:, None]
            for k in range(300):
                p = p + 0.6 * ndi.gaussian_filter1d(push(p), 1.5 if k < 220 else 0.7, axis=0)
                if k < 220:                    # a line without kinks, where it has been moved
                    d = np.clip(ndi.gaussian_filter1d(np.linalg.norm(p - c, axis=1), 2.0) / 0.5, 0, 1)
                    p += 0.3 * (d * w)[:, None] * (ndi.gaussian_filter1d(p, 1.5, axis=0, mode='nearest') - p)
        news.append(p)
        far = max(far, np.linalg.norm(p - c, axis=1).max())
    if far < 0.05:
        return None
    if far > 0.5:
        print('    %s: moved by up to %.1f mm' % (m['name'], far))
    look = [nearest_on(c, v) for c in olds]
    mine = np.stack([np.linalg.norm(v - q, axis=1) for q, _ in look]).argmin(0)
    if not clear or len(chains) > 1:
        return carried(v, look, mine, olds, news), f, (olds, news), [float(np.median(tube.r[ch])) for ch in chains]
    # As thick as it was, but for where it was pulled flat or wide.
    c, p, ch = olds[0], news[0], chains[0]
    usual = radius or np.median(tube.r[ch])
    r = np.clip(tube.r[ch], 0.75 * usual, 1.1 * usual)
    r = np.where(np.linalg.norm(p - c, axis=1) > 0.1, np.minimum(r, usual), r)
    r = ndi.gaussian_filter1d(r, 3.0, mode='nearest')
    # The line stops half a slice short of the vessel's ends: out to them again.
    t = courses.tangents(p)
    p = np.concatenate([[p[0] - 0.3 * t[0]], p, [p[-1] + 0.3 * t[-1]]])
    v, f = swept(p, np.concatenate([r[:1], r, r[-1:]]))
    return v, f, (olds, news), [float(usual)]


def shift(site, soft, placed, beds=()):
    """Push the brain out of the dura and off the vessels, and into a groove under each of `beds`. `soft`: [points, lobe or None, whether it has to be clear].
    Changes the points. Returns the shift as a list of steps, for whatever else lies there."""
    g = BB.Grid(site.g.lo, site.g.lo + np.array(site.g.shape) * H, 0.6)
    def spread(p, x):
        i = np.clip(((p - g.lo) / g.h).astype(int), 0, np.array(g.shape) - 1)
        k = np.ravel_multi_index(i.T, g.shape)
        return np.bincount(k, x, np.prod(g.shape)).reshape(g.shape)
    steps, plan = [], [4.0] * 6 + [3.0] * 6 + [2.0] * 8 + [1.4] * 10 + [1.0] * 40
    for sigma in plan:
        P, U = [], []
        for p, lobe, must in soft:
            u = np.zeros_like(p)
            if must:
                u = site.need(p, lobe)
                for line, size in placed:
                    q, _ = nearest_on(line, p)
                    d = p - q
                    n = np.linalg.norm(d, axis=1)
                    hit = n < BED * size
                    # aside from the vessel, and never up into the dura
                    way = BL.unit(d[hit] - site.off.slope(p[hit], 0.5) * size)
                    u[hit] += (BED * size - n[hit])[:, None] * way
                for at, up, size in beds:
                    d, k = cKDTree(at).query(p, distance_upper_bound=6.0)
                    m = np.isfinite(d)
                    d = p[m] - at[k[m]]
                    high = (d * up[k[m]]).sum(1)
                    wide = np.linalg.norm(d - high[:, None] * up[k[m]], axis=1)
                    over = high + GROOVE * size - SLOPE * np.maximum(wide - 0.8 * size, 0)
                    u[m] -= np.maximum(np.where(wide < 0.8 * size + 3.0, over, 0), 0)[:, None] * up[k[m]]
                u *= site.weight(p)[:, None]
            P.append(p)
            U.append(u)
        worst = max(np.linalg.norm(u, axis=1).max(initial=0) for u in U)
        if worst < 0.06:
            break
        P, U = np.concatenate(P), np.concatenate(U)
        some = np.linalg.norm(U, axis=1) > 0
        s = sigma / g.h
        blur = lambda a: ndi.gaussian_filter(a, s, truncate=3.5)
        # Weighted towards what has to move, and nothing where nothing does.
        den = blur(spread(P, np.where(some, 1.0, 0.35))) + 1e-9
        step = [BL.Field(blur(spread(P, U[:, d])) / den, g) for d in range(3)]
        steps.append(step)
        for x in soft:
            x[0] = x[0] + np.stack([a.at(x[0]) for a in step], 1)
    print('    %d steps; %.2f mm still to go at the worst place' % (len(steps), worst))
    return steps


def one_side(job):
    """Both sites of one side. Returns the parts that changed."""
    side, parts, geo, coarse = job
    np.seterr(all='ignore')
    sac, first = geo[BV.SAC], dict(geo)
    brains = [p for p in parts if (p['kind'] in ('brain', 'pia') and p['group'] not in ('Spinal cord', 'Cerebellum', 'Brainstem') and not re.search('cerebell|brainstem', p['name'], re.I)) or p['kind'] == 'ventricle']
    vessels = [p for p in parts if p['kind'] in ('artery', 'vein') and p['group'] in BL.SURFACE and not BL.INSIDE.search(p['name'])]
    for lo, hi in SITES:
        a, b = np.array(lo, float), np.array(hi, float)
        if side < 0:
            a[0], b[0] = -hi[0], -lo[0]
        site = Site(a, b, sac, coarse)
        print('  %s, about %s' % ('left' if side > 0 else 'right', ((a + b) / 2).round()))
        site.halves(geo, parts)
        here = [p for p in vessels if not p.get('mirrorName') and not BELOW.search(p['name']) and not BV.HELD.search(p['name']) and site.near(geo[p['id']][0]).any()]
        placed, led = [], []
        still = lambda p: np.zeros_like(p)
        for p in [p for p in here if p['id'] in FIRST]:
            got = relaid(site, p, *geo[p['id']], still, placed, True, VEIN)
            if got:
                geo[p['id']] = got[:2]
                placed.append((got[2][1][0], got[3][0]))
                led.append((got[2][0][0], got[2][1][0]))
        done = {p['id'] for p in here if p['id'] in FIRST}
        full = BL.filled([geo[p['id']] for p in brains if p['kind'] == 'brain'], site.g)
        tissue = BL.Field(site.signed(full), site.g)
        soft, back = [], []
        for p in brains:
            v, f = geo[p['id']]
            m = site.near(v)
            if not m.any():
                continue
            lobe = p['group'] if p['kind'] == 'brain' else next((x for x in (UPPER, LOWER) if x.lower() in p['name']), None)
            soft.append([v[m], lobe, p['kind'] != 'ventricle'])
            back.append((p, m))
            if p['kind'] == 'brain':       # between its points too
                t = f[m[f].all(1)]
                soft.append([v[t].mean(1), lobe, True])
                back.append(None)
        steps = shift(site, soft, placed)
        beds = []

        def along(p):
            """How far a place goes with the brain under it, and with the vein if it is by it."""
            q, m = p.copy(), site.near(p)
            for step in steps:
                q[m] += np.stack([a.at(q[m]) for a in step], 1)
            u = q - p
            for old, now in led:
                d, k = cKDTree(old).query(p, min(24, len(old)))
                w = np.exp(-(d ** 2 - d[:, :1] ** 2) / (2 * 2.0 ** 2))
                went = (w[..., None] * (now - old)[k]).sum(1) / w.sum(1, keepdims=True)
                t = np.clip((HOLD[1] - d[:, :1]) / (HOLD[1] - HOLD[0]), 0, 1)
                t = t * t * (3 - 2 * t) * np.clip(np.linalg.norm(went, axis=1, keepdims=True), 0, 1)
                u = u * (1 - t) + went * t
            return u
        for p in here:
            if p['id'] not in done:
                got = relaid(site, p, *geo[p['id']], along, placed, bool(UNDER.search(p['name'])))
                if got:
                    geo[p['id']] = got[:2]
                    for old, now, size in zip(*got[2], got[3]):
                        k = np.flatnonzero(site.near(old) & site.near(now))
                        k = k[(tissue.at(old[k]) > -ON) & (site.off.at(now[k]) > -LID) & (np.linalg.norm(now[k] - old[k], axis=1) > 0.3)]
                        if len(k):
                            beds.append((now[k], site.off.slope(now[k], 1.0), size))
        # What lay on the brain stays on it.
        if beds:
            shift(site, soft, placed, beds)
        for x, y in zip(soft, back):
            if y and np.abs(x[0] - geo[y[0]['id']][0][y[1]]).max() > 0.01:
                v = geo[y[0]['id']][0].copy()
                v[y[1]] = x[0]
                geo[y[0]['id']] = v, geo[y[0]['id']][1]
    return {i: m for i, m in geo.items() if m is not first[i]}


def main(data):
    np.seterr(all='ignore')
    meta, buf = BB.read_atlas(data)
    parts = meta['parts']
    if meta.get('under'):
        sys.exit('This atlas has been through build_under.py already.')
    geo = {p['id']: BB.atlas_mesh(p, buf) for p in parts}
    first = {i: v for i, (v, _) in geo.items()}
    coarse = sides(geo[BV.SAC])
    with multiprocessing.Pool(2) as pool:
        for got in pool.imap(one_side, [(side, parts, geo, coarse) for side in (1, -1)]):
            assert not any(first[i] is not geo[i][0] for i in got), 'a part of both sides'
            geo.update(got)
    replace = {}
    for p in parts:
        if geo[p['id']][0] is not first[p['id']]:
            replace[p['id']] = geo[p['id']]
    print('  %d parts changed' % len(replace))
    tints = {p['id']: buf[p['tint']:p['tint'] + p['vCount']] for p in parts if 'tint' in p}
    assert all(len(replace[i][0]) == len(t) for i, t in tints.items() if i in replace)
    meta['under'] = 1
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for p in parts:
            if p['id'] in tints:
                p['tint'] = at
                at += h.write(tints[p['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
