#!/usr/bin/env python3
"""Roof the sella turcica with the diaphragma sellae.

Usage:  python3 tools/build_diaphragm.py data      (last, after tools/build_pia.py; once only)

The dataset has none: its pituitary lies open to the cistern. This is a sheet of dura from the tuberculum sellae to the
top of the dorsum sellae, and from the roof of one cavernous sinus to that of the other, with an opening for the
infundibulum. Its rim is where this skull has those places; in between it is drawn as a stretched sheet, which makes it
all but flat (flat in 17 of 30 cadavers, concave in 12, convex in one). The opening is the mean of 153 fresh cadavers,
4.75 mm from front to back and 5.26 mm across (Ahmadi et al., Interdisciplinary Neurosurgery 2022).

The top of the dataset's gland stood higher than the rim, so the gland is pressed down under the sheet. The two
intercavernous sinuses are led along just beneath its front and back edge, and small arteries that dipped into the
sella are lifted off it. What supplies the stalk goes through the opening with it.
"""
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_brain as BB  # noqa: E402
import build_layers as BL  # noqa: E402
import build_vessels as BV  # noqa: E402
import courses as C  # noqa: E402

ID = 'DIAPHRAGMA'
NAME = 'Diaphragma sellae'
GLAND = 'FJ3848'
WALLS = ('FJ5064-W', 'FJ5064-WL')
THICK = 0.5               # mm
AIR = 0.15                # mm between the sheet and what is above or below it
HOLE = (5.26, 4.75)       # mm, across and from front to back
STALK = (-0.6, 18.8)      # x, z of the infundibulum where it goes through
FRONT, REAR = 25.0, 13.2  # z of its rim on the tuberculum and on the dorsum
SIDE = 11.8               # |x| of its rim on the roofs of the cavernous sinuses
INTO = 0.45               # mm it runs into the dura at its rim, so that no gap is left
SEAT = 0.3                # mm its upper face lies under that of the dura at its rim
TURN = 0.35               # and from there it turns down into the dura, or behind the dorsum's corners to it: mm per mm squared
H = 0.25                  # mm: the grid of its height
FINE = 0.2                # mm: voxels
UNDER = re.compile(r'intercavernous sinus', re.I)
ON_GLAND = re.compile(r'portal vein of hypophysis|superior hypophyseal', re.I)
LIFTED = re.compile(r'hypothalamic branch|proximal medial striate', re.I)
OVER = re.compile(r'oculomotor nerve|posterior communicating|uncal artery', re.I)
CAROTID = re.compile(r'internal carotid artery, intracranial', re.I)
flip = np.array([-1, 1, 1.0])


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Height:
    """A height for every x, z."""
    def __init__(self, a, x, z):
        self.a, self.x, self.z = a, x, z

    def at(self, p):
        i = np.clip((p[:, 0] - self.x[0]) / H, 0, len(self.x) - 1.001)
        j = np.clip((p[:, 2] - self.z[0]) / H, 0, len(self.z) - 1.001)
        a, b = i.astype(int), j.astype(int)
        u, w = i - a, j - b
        return ((1 - u) * (1 - w) * self.a[a, b] + u * (1 - w) * self.a[a + 1, b]
                + (1 - u) * w * self.a[a, b + 1] + u * w * self.a[a + 1, b + 1])


def tops(meshes, x, z, below):
    """The highest point under `below` of the meshes over each x, z."""
    out = np.full((len(x), len(z)), -20.0)
    for v, f in meshes:
        t = v[f]
        lo, hi = t.min(1), t.max(1)
        near = (hi[:, 0] > x[0]) & (lo[:, 0] < x[-1]) & (hi[:, 2] > z[0]) & (lo[:, 2] < z[-1]) & (lo[:, 1] < below)
        for a, b, c in t[near]:
            d = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
            if abs(d) < 1e-9:
                continue
            i0, i1 = np.searchsorted(x, [min(a[0], b[0], c[0]), max(a[0], b[0], c[0])])
            j0, j1 = np.searchsorted(z, [min(a[2], b[2], c[2]), max(a[2], b[2], c[2])])
            if i0 == i1 or j0 == j1:
                continue
            X, Z = np.meshgrid(x[i0:i1], z[j0:j1], indexing='ij')
            u = ((X - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (Z - a[2])) / d
            w = ((b[0] - a[0]) * (Z - a[2]) - (X - a[0]) * (b[2] - a[2])) / d
            y = a[1] + u * (b[1] - a[1]) + w * (c[1] - a[1])
            y = np.where((u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6) & (y < below), y, -20.0)
            out[i0:i1, j0:j1] = np.maximum(out[i0:i1, j0:j1], y)
    return out


def blur(a, mm):
    return BL.blurred(a, mm / H)


def sheet_height(dura, over, x, z):
    """The stretched sheet: held at its rim, and under the vessels and nerves that go across it."""
    X, Z = np.meshgrid(x, z, indexing='ij')
    top = blur(tops(dura, x, z, 6.0), 0.5)
    line = lambda zz: np.array([np.interp(zz, z, top[i]) for i in range(len(x))])
    mid = np.abs(x) < 7.0
    front = np.full(len(x), np.median(line(FRONT + 0.2)[mid]))
    back = line(REAR)
    left, right = (np.interp(s * SIDE, x, np.arange(len(x))).round().astype(int) for s in (-1, 1))
    # The roof of each sinus, but not where the carotid comes up through it.
    roof = {}
    for i in (left, right):
        t = np.max(top[max(i - 2, 0):i + 3], 0)
        use = (z > REAR) & (z < 21.5)
        roof[i] = np.interp(z, np.r_[z[use], FRONT], np.r_[t[use], front[0]])
    corner = lambda i: roof[i][np.searchsorted(z, REAR)]
    ends = [-SIDE, -6.5, 6.5, SIDE]
    values = [corner(left), np.interp(-6.5, x, back), np.interp(6.5, x, back), corner(right)]
    back = np.where(np.abs(x) < 6.5, back, np.interp(x, ends, values))
    D, held = np.zeros_like(X), np.zeros(X.shape, bool)
    s = np.clip((Z - REAR) / (FRONT - REAR), 0, 1)
    D[:] = (1 - s) * back[:, None] + s * front[:, None]
    for m, value in ((Z >= FRONT, np.broadcast_to(front[:, None], X.shape)), (Z <= REAR, np.broadcast_to(back[:, None], X.shape))):
        D[m], held = value[m], held | m
    for m, i in ((X <= -SIDE, left), (X >= SIDE, right)):
        m = m & ~held
        D[m], held = np.broadcast_to(roof[i], X.shape)[m], held | m
    most = np.full(X.shape, 20.0)
    for v in over:
        i, j = ((v[:, k] - a[0]) / H for k, a in ((0, x), (2, z)))
        for di in range(-2, 3):
            for dj in range(-2, 3):
                a, b = (i + di).round().astype(int), (j + dj).round().astype(int)
                ok = (a >= 0) & (a < len(x)) & (b >= 0) & (b < len(z))
                np.minimum.at(most, (a[ok], b[ok]), v[ok, 1] - THICK / 2 - AIR)
    # At the rim it is let into the dura.
    seat = SEAT + THICK / 2
    D = np.where(held & (Z < FRONT), D - seat, D)
    for _ in range(6000):
        n = np.pad(D, 1, mode='edge')
        n = (n[2:, 1:-1] + n[:-2, 1:-1] + n[1:-1, 2:] + n[1:-1, :-2]) / 4
        new = np.where(held, D, np.minimum(n, np.maximum(most, D.min())))
        if np.abs(new - D).max() < 1e-5:
            break
        D = new
    D = D - TURN * (np.maximum(REAR - Z, 0) ** 2 + np.maximum(np.abs(X) - SIDE, 0) ** 2)
    print('  rim: tuberculum %.1f, dorsum %.1f, cavernous roofs %.1f and %.1f; over the gland %.1f mm' % (
        front[0], np.median(back[mid]), np.median(roof[left][(z > 15) & (z < 22)]), np.median(roof[right][(z > 15) & (z < 22)]),
        np.interp(22.0, z, D[len(x) // 2])))
    return Height(D, x, z)


def rho(p):
    """1 at the rim of the opening, less inside it."""
    return np.hypot((p[:, 0] - STALK[0]) / (HOLE[0] / 2), (p[:, 2] - STALK[1]) / (HOLE[1] / 2))


def main(data):
    np.seterr(all='ignore')
    meta, buf = BB.read_atlas(data)
    P = {m['id']: m for m in meta['parts']}
    if ID in P:
        sys.exit('This atlas has a diaphragma sellae already.')
    if not all(w in P for w in WALLS):
        sys.exit('Run build_layers.py first.')
    mesh = lambda i: BB.atlas_mesh(P[i], buf)
    sides = lambda m: [mesh(m['id'])] + ([(lambda v, f: (v * flip, f[:, [0, 2, 1]]))(*mesh(m['id']))] if m.get('mirrorName') else [])
    x, z = np.arange(-16, 16 + H / 2, H), np.arange(9, 30 + H / 2, H)
    dura = [mesh(BV.SAC)] + [mesh(w) for w in WALLS]
    named = lambda rule, *kinds: [m for m in meta['parts'] if m['kind'] in kinds and rule.search(m['name'])]
    over = [v[(np.abs(v[:, 0]) < SIDE - 0.8) & (v[:, 2] > REAR) & (v[:, 2] < FRONT)]
            for m in named(OVER, 'nerve', 'artery') if not LIFTED.search(m['name']) for v, _ in sides(m)]
    D = sheet_height(dura, over, x, z)
    replace = {}
    sheet = lambda p: D.at(np.stack([np.clip(p[:, 0], -SIDE, SIDE), p[:, 1], np.clip(p[:, 2], REAR, FRONT)], 1))
    within = lambda p: (np.abs(p[:, 0]) < SIDE) & (p[:, 2] > REAR) & (p[:, 2] < FRONT)

    # The gland: all of its top goes down by what the sheet needs, less and less towards its floor and up the stalk.
    v, f = mesh(GLAND)
    X, Z = np.meshgrid(x, z, indexing='ij')
    body = tops([(v, f)], x, z, 1.7)
    ring = np.hypot(X - STALK[0], Z - STALK[1])
    there = body > -4
    need = np.where(there, np.maximum(body - (D.a - THICK / 2 - AIR), 0), 0)
    core = there & (ring > 2.4)                          # the stalk itself does not count
    wide = blur(np.where(core, need, 0), 0.8) / np.maximum(blur(core.astype(float), 0.8), 1e-3)
    need = Height(np.where(core, np.maximum(wide, need), wide), x, z)

    def down(p):
        s = smooth((p[:, 1] + 5.0) / 4.5) * (1 - smooth((p[:, 1] - 1.6) / 3.0))
        out = np.zeros_like(p)
        out[:, 1] = -need.at(p) * s
        return out
    new = v + down(v)
    replace[GLAND] = new, f
    print('  gland: its top is down by up to %.1f mm, %.1f mm high beside the stalk' % (np.abs(new - v).max(), new[rho(new) > 1.2][:, 1].max() - new[:, 1].min()))

    def through(p, r):
        """What goes through the sheet near the stalk goes through the opening."""
        k, d = rho(p), np.array([p[:, 0] - STALK[0], np.zeros(len(p)), p[:, 2] - STALK[1]]).T
        room = 1 - (r + AIR) / (min(HOLE) / 2)
        near = smooth(1 - (np.abs(p[:, 1] - D.at(p)) - 0.5) / 1.2) * smooth((2.0 - k) / 0.6)
        return d * (np.minimum(room / np.maximum(k, 1e-6), 1) - 1)[:, None] * near[:, None]

    for m in named(re.compile('.'), 'artery', 'vein'):
        kind = 'under' if UNDER.search(m['name']) else 'gland' if ON_GLAND.search(m['name']) else 'lift' if LIFTED.search(m['name']) else None
        if not kind:
            continue
        v, f = mesh(m['id'])
        if not ((np.abs(v[:, 0]) < SIDE) & (v[:, 2] > REAR - 2) & (v[:, 2] < FRONT + 1) & (v[:, 1] < 3)).any():
            continue
        t = C.Tube(m, m['name'], v, f)
        c = t.c.copy()
        if kind == 'gland':
            for s in (1,) if not m.get('mirrorName') else (1, -1):       # both sides have to do with one course
                q = c * [s, 1, 1]
                u = down(q)
                u += through(q + u, t.r)
                q = q + u
                if 'portal' in m['name'].lower():                       # these are on the gland, or on the stalk
                    low = sheet(q) - THICK / 2 - AIR - t.r
                    out = smooth((rho(q) - 0.7) / 0.3) * smooth((3.0 - q[:, 1]) / 0.8) * within(q)
                    q[:, 1] -= np.maximum(q[:, 1] - low, 0) * out
                c = q * [s, 1, 1]
        elif kind == 'under':
            back = 'posterior' in m['name'].lower()
            for _ in range(20):
                over_dura = np.abs(c[:, 0]) < 9
                c[:, 2] = np.where(over_dura, np.maximum(c[:, 2], REAR + 1.3) if back else np.minimum(c[:, 2], FRONT - 0.7), c[:, 2])
                c[:, 1] = np.minimum(c[:, 1], np.where(within(c), sheet(c) - THICK / 2 - AIR - t.r, 20))
        else:
            inside = (np.abs(c[:, 0]) < SIDE) & (c[:, 2] > REAR - 0.5) & (c[:, 2] < FRONT + 1.5)
            floor = np.maximum(sheet(c), sheet(c * flip) if m.get('mirrorName') else -20) + THICK / 2 + AIR + t.r
            c[:, 1] = np.where(inside, np.maximum(c[:, 1], floor), c[:, 1])
        t.new = c
        for ch in t.chains:                                              # an even course
            u = (t.new - t.c)[ch]
            for _ in range(6):
                w = np.pad(u, ((1, 1), (0, 0)), mode='edge')
                u = (w[:-2] + 2 * w[1:-1] + w[2:]) / 4
            t.new[ch] = t.c[ch] + u
            t.new[ch] = C.eased(t.new[ch], t.r[ch])
        far = np.linalg.norm(t.new - t.c, axis=1).max()
        wall = t.bent()
        if wall is not None:
            replace[m['id']] = wall, t.f
            print('  %s: moved by up to %.1f mm' % (m['name'], far))

    # The sheet, as voxels: what of it is not in the dura, the carotid's way or the opening.
    g = BB.Grid(np.array([-SIDE - 1.6, -7.0, REAR - 4.2]), np.array([SIDE + 1.6, 3.6, FRONT + 1.6]), FINE)
    q = np.stack(np.meshgrid(*[g.lo[k] + (np.arange(g.shape[k]) + 0.5) * FINE for k in range(3)], indexing='ij'), -1).reshape(-1, 3)
    slope = np.stack(np.gradient(D.a, H), -1)
    steep = Height(np.sqrt(1 + (slope ** 2).sum(-1)), x, z)
    phi = np.abs(q[:, 1] - D.at(q)) / steep.at(q) - THICK / 2
    hole = (1 - rho(q)) * min(HOLE) / 2
    phi = np.where(hole > -THICK, np.hypot(np.maximum(phi + THICK / 2, 0), np.maximum(hole + THICK / 2, 0)) - THICK / 2, phi)
    phi = phi.reshape(g.shape)
    solid = BL.filled(dura, g)
    phi = np.maximum(phi, -(BL.blurred(BL.signed(solid, FINE, 4.0), 1.0) + INTO))
    for m in named(CAROTID, 'artery'):
        phi = np.maximum(phi, 0.3 - BL.blurred(BL.signed(BL.filled(sides(m), g), FINE, 4.0), 1.0))
    for m in named(re.compile('^right cavernous sinus$', re.I), 'vein'):  # not through the roof into the sinus
        phi = np.maximum(phi, 0.4 - BL.blurred(BL.signed(BL.filled(sides(m), g), FINE, 4.0), 1.0))
    for edge in (g.lo[1] + 0.8 - q[:, 1], q[:, 2] - (FRONT + 1.2), REAR - 3.8 - q[:, 2], np.abs(q[:, 0]) - (SIDE + 1.2)):
        phi = np.maximum(phi, edge.reshape(g.shape))
    v, f = BL.surface(phi, g)
    # One piece: the rest is where the dura curves back through it.
    label = np.arange(len(v))
    while True:
        low = label[f].min(1)
        new = label.copy()
        for k in range(3):
            np.minimum.at(new, f[:, k], low)
        new = new[new]
        if (new == label).all():
            break
        label = new
    main_ = np.bincount(label).argmax()
    print('  sheet: %d points, %d in loose pieces dropped' % ((label == main_).sum(), (label != main_).sum()))
    f = f[label[f[:, 0]] == main_]
    used, at = np.unique(f, return_inverse=True)
    v, f = v[used], at.reshape(-1, 3)
    clear = v[(np.abs(v[:, 0]) < SIDE)]
    print('  %.1f mm from front to back, %.1f across' % (np.ptp(clear[np.abs(clear[:, 0]) < 3][:, 2]), np.ptp(v[:, 0])))
    # The veins in its margins show through it, as the sinuses do elsewhere.
    veins = np.concatenate([BL.samples(*replace.get(m['id'], mesh(m['id'])), 0.3) for m in named(UNDER, 'vein')])
    d = np.array([np.sqrt(((veins - p) ** 2).sum(1).min()) for p in v])
    tint = np.round(255 * 0.8 * np.clip((1.6 - d) / 0.9, 0, 1)).astype(np.uint8)

    sac = P[BV.SAC]
    part = {**{k: sac[k] for k in ('kind', 'group', 'tissue')}, 'id': ID, 'name': NAME, 'vOff': 0, 'vCount': 0, 'iOff': 0, 'iCount': 0}
    meta['parts'].insert(meta['parts'].index(P[WALLS[-1]]) + 1, part)
    replace[ID] = v, f
    tints = {m['id']: buf[m['tint']:m['tint'] + m['vCount']] for m in meta['parts'] if 'tint' in m}
    for i in replace:
        assert i not in tints or len(tints[i]) == len(replace[i][0]), i
    tints[ID] = tint.tobytes()
    BB.write_atlas(data, meta, buf, replace)
    with open(os.path.join(data, 'atlas.bin'), 'ab') as h:
        at = h.seek(0, 2)
        for m in meta['parts']:
            if m['id'] in tints:
                m['tint'] = at
                at += h.write(tints[m['id']])
    with open(os.path.join(data, 'atlas.json'), 'w') as h:
        json.dump(meta, h, separators=(',', ':'))
    print('%s: %d parts, atlas %.1f MB' % (NAME, len(meta['parts']), at / 1e6))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'data')
