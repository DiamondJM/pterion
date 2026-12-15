#!/usr/bin/env python3
"""Work out the space the eye and the other orbital contents fill, as data/orbits.json.

Usage:  python3 -I tools/build_orbits.py data        (after tools/build_data.py, if the bones change)

The viewer does not show the orbital contents, but its bone tools treat them as they treat dura:
something a burr that has come through the lateral wall meets, rather than carrying on to the
medial wall. The shape is taken from this skull. It is the hollow of each orbit, kept off the bone
by about a millimetre (the periorbita), with the fissures and canals that open into it stopped up,
and closed in front where the rim stops enclosing it; then a globe 24 mm across, which stands
proud of the lateral rim as a real one does.

Output: {"units": "mm", "orbits": [{"name", "position": [x, y, z, ...], "index": [...]}, ...]}
in viewer space (X = patient left, Y = up, Z = anterior). Each is one closed surface.
"""
import array
import json
import math
import os
import sys

STEP = 1.0                       # mm: cell size
LO, HI = (3.0, -36.0, 24.0), (60.0, 24.0, 96.0)  # the left orbit and what is round it
PLUG = 4.0                       # mm: openings up to twice this wide are stopped up
CLEAR = 1.0                      # mm kept between the contents and the bone
RIM = 34.0                       # mm: how far to look for the walls on either side
GLOBE_R = 12.0                   # mm
# The inferior orbital fissure is too wide to plug, so behind the rim nothing lies lateral to the
# line of the lateral wall, which runs about 45 degrees to the midline: x = at z, and per mm of z.
LATERAL = (22.5, 41.0, 1.1)
LIDS = 2.0                       # mm of soft tissue round the front of the globe; nothing further forward
# The optic nerve meets the globe a little to the nasal side of its posterior pole.
GLOBE_FROM_NERVE = (1.8, 0.6, 11.6)


def read_part(meta, blob):
    v = array.array('f', blob[meta['vOff']:meta['vOff'] + 12 * meta['vCount']])
    t = array.array('H', blob[meta['iOff']:meta['iOff'] + 2 * meta['iCount']])
    if sys.byteorder != 'little':
        v.byteswap()
        t.byteswap()
    return v, t


class Grid:
    """Cells over one orbit. The right one is done in a mirror, so x always runs outward."""

    def __init__(self, side):
        self.side = side
        self.n = tuple(int(math.ceil((HI[k] - LO[k]) / STEP)) for k in range(3))
        self.sx, self.sy = self.n[0], self.n[0] * self.n[1]
        self.size = self.sy * self.n[2]

    def at(self, x, y, z):
        return x + y * self.sx + z * self.sy

    def cell(self, p):
        return tuple(int((p[k] - LO[k]) / STEP) for k in range(3))

    def centre(self, c):
        return tuple(LO[k] + (c[k] + 0.5) * STEP for k in range(3))

    def bone(self, meshes):
        """1 where a cell's centre is inside a bone: lines along x cross a closed mesh in pairs."""
        nx, ny, nz = self.n
        out = bytearray(self.size)
        for v, t in meshes:
            cross = {}
            for k in range(0, len(t), 3):
                p = [(v[3 * i] * self.side, v[3 * i + 1] + 0.0037, v[3 * i + 2] + 0.0053) for i in t[k:k + 3]]
                y0, y1 = min(q[1] for q in p), max(q[1] for q in p)
                z0, z1 = min(q[2] for q in p), max(q[2] for q in p)
                a = max(0, math.ceil((y0 - LO[1]) / STEP - 0.5))
                b = min(ny - 1, math.floor((y1 - LO[1]) / STEP - 0.5))
                c = max(0, math.ceil((z0 - LO[2]) / STEP - 0.5))
                d = min(nz - 1, math.floor((z1 - LO[2]) / STEP - 0.5))
                if a > b or c > d:
                    continue
                (ax, ay, az), (bx, by, bz), (cx, cy, cz) = p
                det = (by - ay) * (cz - az) - (bz - az) * (cy - ay)
                if not det:
                    continue
                for y in range(a, b + 1):
                    py = LO[1] + (y + 0.5) * STEP
                    for z in range(c, d + 1):
                        pz = LO[2] + (z + 0.5) * STEP
                        u = ((py - ay) * (cz - az) - (pz - az) * (cy - ay)) / det
                        w = ((by - ay) * (pz - az) - (bz - az) * (py - ay)) / det
                        if u >= 0 and w >= 0 and u + w <= 1:
                            cross.setdefault((y, z), []).append(ax + u * (bx - ax) + w * (cx - ax))
            for (y, z), xs in cross.items():
                xs.sort()
                if len(xs) % 2:
                    continue
                for x0, x1 in zip(xs[::2], xs[1::2]):
                    i0 = max(0, math.ceil((x0 - LO[0]) / STEP - 0.5))
                    i1 = min(nx - 1, math.floor((x1 - LO[0]) / STEP - 0.5))
                    if i0 > i1:  # thinner than a cell
                        i0 = i1 = int(((x0 + x1) / 2 - LO[0]) / STEP)
                        if not 0 <= i0 < nx:
                            continue
                    for x in range(i0, i1 + 1):
                        out[self.at(x, y, z)] = 1
        return out

    def ball(self, r):
        m = int(r / STEP) + 1
        return [(x, y, z) for z in range(-m, m + 1) for y in range(-m, m + 1) for x in range(-m, m + 1)
                if (x * x + y * y + z * z) * STEP * STEP <= r * r]

    def grow(self, cells, r):
        """Every cell within r of the set ones."""
        nx, ny, nz = self.n
        ball = self.ball(r)
        out = bytearray(cells)
        for z in range(nz):
            for y in range(ny):
                for x in range(nx):
                    i = self.at(x, y, z)
                    if not cells[i]:
                        continue
                    if (0 < x < nx - 1 and 0 < y < ny - 1 and 0 < z < nz - 1 and cells[i - 1] and cells[i + 1]
                            and cells[i - self.sx] and cells[i + self.sx] and cells[i - self.sy] and cells[i + self.sy]):
                        continue  # inside: its surface neighbours do the work
                    for dx, dy, dz in ball:
                        a, b, c = x + dx, y + dy, z + dz
                        if 0 <= a < nx and 0 <= b < ny and 0 <= c < nz:
                            out[self.at(a, b, c)] = 1
        return out

    def enclosed(self, bone):
        """1 where bone stands on both sides, or both above and below: in the orbit, not in front of it."""
        nx, ny, nz = self.n
        reach = int(RIM / STEP)
        out = bytearray(self.size)
        for z in range(nz):
            for step, outer, inner in ((1, ny, nx), (self.sx, nx, ny)):
                for a in range(outer):
                    base = self.at(0, a, z) if step == 1 else self.at(a, 0, z)
                    last = None
                    for b in range(inner):
                        if bone[base + b * step]:
                            if last is not None and 1 < b - last <= 2 * reach:
                                for c in range(last + 1, b):
                                    out[base + c * step] = 1
                            last = b
        return out

    def flood(self, free, start):
        nx, ny, nz = self.n
        seen = bytearray(self.size)
        todo = [start]
        seen[self.at(*start)] = 1
        while todo:
            x, y, z = todo.pop()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                a, b, c = x + dx, y + dy, z + dz
                if 0 < a < nx - 1 and 0 < b < ny - 1 and 0 < c < nz - 1:
                    i = self.at(a, b, c)
                    if free[i] and not seen[i]:
                        seen[i] = 1
                        todo.append((a, b, c))
        return seen

    def surface(self, cells):
        """The cells' boundary as one smoothed closed mesh: a point in every cube of eight cells the
        boundary passes through, at the mean of where it crosses, and a quad for every face."""
        nx, ny, nz = self.n
        pts, index = [], {}

        def vert(x, y, z):  # the corner shared by cells x-1..x, y-1..y, z-1..z
            key = (x, y, z)
            if key not in index:
                index[key] = len(pts)
                pts.append([LO[0] + x * STEP, LO[1] + y * STEP, LO[2] + z * STEP])
            return index[key]

        tris = []
        for z in range(1, nz - 1):
            for y in range(1, ny - 1):
                for x in range(1, nx - 1):
                    i = self.at(x, y, z)
                    if not cells[i]:
                        continue
                    for step, quad in (
                        (1, ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))), (-1, ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
                        (self.sx, ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))), (-self.sx, ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
                        (self.sy, ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))), (-self.sy, ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))),
                    ):
                        if cells[i + step]:
                            continue
                        a, b, c, d = (vert(x + q[0], y + q[1], z + q[2]) for q in quad)
                        tris += [(a, b, c), (a, c, d)]
        near = [set() for _ in pts]
        for a, b, c in tris:
            near[a].update((b, c))
            near[b].update((a, c))
            near[c].update((a, b))
        for k in range(8):  # in and out by turns, which takes the steps off without shrinking it
            f = 0.5 if k % 2 == 0 else -0.52
            pts = [[p[j] + f * (sum(pts[q][j] for q in near[i]) / len(near[i]) - p[j]) for j in range(3)]
                   for i, p in enumerate(pts)]
        if self.side < 0:
            pts = [[-p[0], p[1], p[2]] for p in pts]
            tris = [(a, c, b) for a, b, c in tris]
        return pts, tris


def main():
    folder = sys.argv[1]
    with open(os.path.join(folder, 'atlas.json')) as f:
        meta = json.load(f)
    with open(os.path.join(folder, 'atlas.bin'), 'rb') as f:
        blob = f.read()
    bones = [read_part(p, blob) for p in meta['parts']
             if p['kind'] == 'bone' and p['group'] in ('Neurocranium', 'Facial skeleton')]
    out = []
    for side, word in ((1, 'Left'), (-1, 'Right')):
        nerve = next(p for p in meta['parts'] if p['name'] == word + ' optic nerve')
        v, _ = read_part(nerve, blob)
        tip = max((v[i:i + 3] for i in range(0, len(v), 3)), key=lambda q: q[2])
        globe = tuple((tip[0] * side if k == 0 else tip[k]) + GLOBE_FROM_NERVE[k] for k in range(3))
        g = Grid(side)
        bone = g.bone(bones)
        near, inside = g.grow(bone, PLUG), g.enclosed(bone)
        for z in range(g.n[2]):
            for x in range(g.n[0]):
                p = g.centre((x, 0, z))
                if p[2] < globe[2] - 5 and p[0] > LATERAL[0] + LATERAL[2] * (p[2] - LATERAL[1]):
                    for y in range(g.n[1]):
                        inside[g.at(x, y, z)] = 0
        core = g.flood(bytearray(0 if a else b for a, b in zip(near, inside)), g.cell((globe[0], globe[1], globe[2] - 8)))
        close = g.grow(bone, CLEAR)
        cells = bytearray(1 if a and not b and c else 0 for a, b, c in zip(g.grow(core, PLUG - CLEAR + STEP / 2), close, inside))
        nx, ny, nz = g.n
        for z in range(1, nz - 1):
            for y in range(1, ny - 1):
                for x in range(1, nx - 1):
                    i = g.at(x, y, z)
                    p = g.centre((x, y, z))
                    off = math.dist(p, globe)
                    if not close[i] and off <= GLOBE_R:
                        cells[i] = 1
                    elif p[2] > globe[2] and off > GLOBE_R + LIDS:
                        cells[i] = 0
        cells = g.flood(cells, g.cell(globe))  # one piece
        pts, tris = g.surface(cells)
        lo = [min(p[k] for p in pts) for k in range(3)]
        hi = [max(p[k] for p in pts) for k in range(3)]
        print('%s orbit: %.1f ml, globe at %s, x %.0f..%.0f y %.0f..%.0f z %.0f..%.0f, %d points, %d triangles' % (
            word, sum(cells) * STEP ** 3 / 1000, [round(c, 1) for c in globe],
            lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], len(pts), len(tris)))
        out.append({'name': word + ' orbital contents',
                    'position': [round(c, 1) for p in pts for c in p],
                    'index': [i for t in tris for i in t]})
    with open(os.path.join(folder, 'orbits.json'), 'w') as f:
        json.dump({'units': 'mm', 'orbits': out}, f, separators=(',', ':'))


main()
