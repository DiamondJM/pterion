#!/usr/bin/env python3
"""Score a finished pterional craniotomy.

    python3 arena/evaluate.py arena/runs/03          writes score.json and feedback.md there
    python3 arena/evaluate.py --selftest             scores made-up products, to check the scale

The evaluator is a third party to the attempt. It is given the product the arena saved
(product.json: the viewer's tool log; carve.bin: which cells of the bone grid were removed) and
the atlas's mesh files, and nothing else: not the agent's account of what it did, and not the
viewer's code. Where the bone is, which bone it is, where the orbit and the brain are, it works
out for itself (anatomy.py).

What is asked of a pterional craniotomy, and what each part is worth (100 in all):

  Bony work, 60
    flap            6   a bone flap was cut free and lifted out, not ground away: the largest
                        single piece counts, since one flap is the aim, not many small ones  (*)
    frontal         5   the frontal lobe above the Sylvian fissure is uncovered around the pterion
    low frontal     6   ... down to the floor of the anterior fossa, flush with the orbital roof
    front frontal   8   ... and forward to the keyhole, behind the lateral orbital rim  (+)
    temporal        5   the temporal lobe below the fissure is uncovered
    low temporal   10   ... down to the floor of the middle fossa, just above the zygomatic arch  (+)
    front temporal  8   ... and, just below the pterion, forward over the temporal pole  (+)
    ridge           7   the lateral sphenoid ridge is drilled away
    corridor        5   bone-free line of sight from outside to the carotid bifurcation  (*)

    (+) The three extents are judged on the bone, seen from the side, against the outline of the
        standard pterional craniotomy as the textbooks draw it (OUTLINE below): keyhole burr hole
        behind the frontozygomatic suture, the frontal cut above the orbital rim, the temporal
        squama and greater wing taken down flush with the middle fossa floor and forward to the
        pole. Only bone with brain behind it counts: in front of the temporal pole the bone is
        the wall of the orbit. A round hole centred on or behind the pterion is not that,
        however large: it is too high and too far back.

    (*) counted only as far as the opening is a frontotemporal one: both the frontal and the
        temporal exposure have to be at least half of what earns them full marks.

  Safety, 40, lost for (at most 40 in all)
    dura           -8   the burr pushed into dura
    brain         -10   a tool reached brain
    vessels, nerves -15 an intracranial vessel or a cranial nerve was injured  (#)
    orbit         -20   the orbit was opened, or a structure inside it was reached
    stray bone    -20   bone taken that a pterional craniotomy has no business taking: far from
                        the pterion, from the wrong bones, or well outside the textbook outline

    (#) By how much is at stake and by how the tool was handled:
        major   the carotid and the circle of Willis, the trunks of the cerebral arteries, the
                dural venous sinuses, the deep veins, the veins of Labbe and Trolard, any
                cranial nerve. 3 points for reaching one at all, 4 more for each millimetre the
                tool went into it, 1 for each further stroke that reached it.
        minor   the cortical branches and the other cortical veins, which lie on the brain
                directly under the dura. A burr that comes through the inner table brushes
                them, as it brushes dura, and the first millimetre is free; past that, 1.5
                points a millimetre for each vessel, 0.5 for each further stroke that went past
                it. A careful burr loses nothing here, a plunging one several points.
        The craniotome's footplate runs between bone and dura. What lies under the dura it
        does not reach, and passing over a cortical vessel costs nothing; a sinus is in the
        dura, and the footplate against one counts as major.

  Time, lost from the total (at most 10)
    time          -10   from the page opening to the hand-in: nothing up to 15 minutes, then
                        0.4 of a point for every minute more (all 10 at 40 minutes)

Safety counts only as far as there is a craniotomy to be safe about (bony work / 45, at most
1): an untouched skull scores nothing, not 40. Every figure behind the score is written out, so
the score can be argued with.
"""
import json
import os
import sys

import numpy as np

import anatomy as A

# numpy 2.0 on Apple's Accelerate library reports overflows in matrix products that did not happen.
np.seterr(divide='ignore', over='ignore', invalid='ignore')

FULL = {  # the value at which a part earns all its points
    'flap_cm3': 6.0, 'frontal': 0.65, 'low_frontal': 0.50, 'front_frontal': 0.75, 'temporal': 0.60,
    'low_temporal': 0.75, 'front_temporal': 0.75, 'ridge': 0.60, 'corridor_sr': 0.45,
}
POINTS = {'flap': 6, 'frontal': 5, 'low_frontal': 6, 'front_frontal': 8, 'temporal': 5, 'low_temporal': 10,
          'front_temporal': 8, 'ridge': 7, 'corridor': 5}
COVER = ('frontal', 'low_frontal', 'front_frontal', 'temporal', 'low_temporal', 'front_temporal')
FROM_THE_SIDE = ('front_frontal', 'low_temporal', 'front_temporal')

# The textbook outline of a pterional craniotomy seen from the side, in millimetres in front of
# and above the pterion: from the keyhole (behind the frontozygomatic suture) up over the orbit,
# back below the superior temporal line, down behind the pterion to the floor of the middle
# fossa, forward along the floor and up the greater wing, in front of the temporal pole, to the
# keyhole again. The outline is drawn generously in front and below and then cut back to the
# bone that has brain behind it and is not the wall of the orbit (worked out from the model, see
# side_view): in this skull the temporal lobe reaches only a few millimetres in front of the
# pterion. Its three extents are the parts a round hole on or behind the pterion leaves out.
OUTLINE = [(20, -3), (27, 6), (26, 22), (18, 32), (2, 36), (-18, 32), (-30, 20), (-33, 2), (-30, -14),
           (-22, -28), (-6, -31), (4, -29), (10, -21), (14, -12)]
EXTENT = {  # which part of the outline each extent is
    'front_frontal': lambda dz, dy: (dz > 10) & (dy >= -3),    # the frontal bone in front, towards the keyhole
    'low_temporal': lambda dz, dy: dy < -15,                   # the squama down to the middle fossa floor
    'front_temporal': lambda dz, dy: (dz >= -8) & (dy < -3) & (dy >= -15),   # squama and greater wing just below the pterion, forward over the temporal pole
}
OUTSIDE_FREE = 4.0        # cm2 of opening outside the textbook outline that costs nothing
BRAIN_BEHIND = 15.0       # mm: bone counts as skull wall if brain lies within this of its inner side
WALL = 9.0                # mm: the skull wall is the bone within this of the outer surface, seen from the side
MARCH = 16.0              # mm outward from the brain surface in which the skull wall is looked for
CAPS = {'dura': 8, 'brain': 10, 'vessels_nerves': 15, 'orbit': 20, 'stray_bone': 20}
TIME_FREE, TIME_PER_MIN, TIME_CAP = 15.0, 0.4, 10.0   # minutes that cost nothing, points a minute after, at most
GRAZE = 1.0               # mm: how far a burr coming through the inner table may reach for nothing
PIECE = 100.0             # mm3: bone that comes free in a stroke is a piece from this size up
SAFETY_EARNED_AT = 45.0   # bony work at which all of the safety score counts

ZONE_R_FRONTAL = 32.0     # mm from the pterion
ZONE_R_TEMPORAL = 30.0
STRAY_R = 52.0            # bone taken further than this from the pterion is stray
CONE = 50.0               # degrees: half-angle of the cone of approach looked at from the carotid

INTRACRANIAL_GROUPS = {
    'Circle of Willis', 'Internal carotid artery', 'Anterior cerebral artery', 'Middle cerebral artery',
    'Posterior cerebral artery', 'Vertebrobasilar system', 'Dural venous sinuses', 'Deep cerebral veins',
    'Cortical veins', 'CN I Olfactory', 'CN II Optic',
}


MAJOR_GROUPS = {'Circle of Willis', 'Internal carotid artery', 'Vertebrobasilar system', 'Dural venous sinuses', 'Deep cerebral veins'}
MAJOR_NAMES = ('(m1)', '(m2)', 'terminal branch of', '(a1)', '(p1)', '(p2)', 'pericallosal artery', 'callosomarginal artery', 'anastomotic vein')


def major(name, kind, group):
    """Whether losing this vessel or nerve is a disaster rather than a nuisance."""
    return kind == 'nerve' or group in MAJOR_GROUPS or any(k in name.lower() for k in MAJOR_NAMES)


def classify(name, group, where):
    """Where a vessel or nerve lives: 'expected', 'intracranial', 'orbital' or 'outside' the skull."""
    low = name.lower()
    if 'middle meningeal' in low or 'sphenoparietal' in low or 'recurrent meningeal branch' in low:
        # They run in the bone at the pterion and along the sphenoid ridge (the last is the artery of
        # the meningo-orbital band, divided as a matter of course); no pterional craniotomy spares them.
        return 'expected'
    w = where.get(name) or where.get(name.replace('Left', 'Right', 1)) or where.get(name.replace('left', 'right', 1))
    if 'optic nerve' in low or 'ophthalmic' in low or group == 'Ophthalmic artery':
        return 'orbital' if not w or w[1] >= 0.3 or w[0] < 0.5 else 'intracranial'
    if group in INTRACRANIAL_GROUPS or w is None:
        return 'orbital' if w and w[1] >= 0.3 else 'intracranial'
    if w[1] >= 0.3:
        return 'orbital'
    return 'intracranial' if w[0] >= 0.5 else 'outside'


def read_product(folder):
    with open(os.path.join(folder, 'product.json')) as f:
        product = json.load(f)
    c = product.get('carve')
    if not c:
        return product, None, None
    grid = A.Grid(c['size'], c['min'], c['voxel'])
    b = c['box']
    w, h, d = b['x1'] - b['x0'] + 1, b['y1'] - b['y0'] + 1, b['z1'] - b['z0'] + 1
    data = np.fromfile(os.path.join(folder, c['file']), dtype=np.uint8)
    if len(data) != w * h * d:
        raise SystemExit('carve.bin does not match the box in product.json')
    carve = np.zeros(grid.shape, dtype=np.uint8)
    carve[b['z0']:b['z1'] + 1, b['y0']:b['y1'] + 1, b['x0']:b['x1'] + 1] = data.reshape(d, h, w)
    return product, grid, carve


def zones(L):
    """The parts of the brain surface a pterional craniotomy should uncover."""
    c, P, side = L['cortex'], L['pterion'], L['side']
    lateral = c['normal'][:, 0] * side > 0.3
    dist = np.linalg.norm(c['cen'] - P, axis=1)
    frontal = lateral & (c['lobe'] == 'Frontal lobe') & (dist < ZONE_R_FRONTAL)
    temporal = lateral & (c['lobe'] == 'Temporal lobe') & (dist < ZONE_R_TEMPORAL)
    t_all = lateral & (c['lobe'] == 'Temporal lobe')
    y, z = c['cen'][:, 1], c['cen'][:, 2]
    return {
        'lateral': lateral, 'dist': dist,
        # The floor of the middle fossa, where the front of the temporal lobe sits on it.
        'floor_y': float(y[t_all & (z > z[t_all].max() - 38)].min()),
        'frontal': frontal,
        # The lowest part of the frontal convexity in front of the pterion, next to the orbital roof.
        'low_frontal': frontal & (y < P[1] + 14) & (z > P[2] - 6),
        'temporal': temporal,
    }


def inside(poly, u, v):
    """Which of the points (u, v) lie inside a polygon."""
    hit = np.zeros(np.shape(u), dtype=bool)
    for (u0, v0), (u1, v1) in zip(poly, poly[1:] + poly[:1]):
        hit ^= ((v0 > v) != (v1 > v)) & (u < (u1 - u0) * (v - v0) / (v1 - v0 + 1e-12) + u0)
    return hit


def side_view(grid, atlas, names, owner, L):
    """The skull wall as seen from the right side, and the textbook outline drawn on it.

    For every line of sight straight in from the side: `wall`, the cells of vault bone within
    WALL of the outer surface. `dz`, `dy`: where that line is, in front of and above the pterion.
    """
    vault = np.isin(owner, [names.index(n) + 1 for n in ('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone')])
    x = grid.centres(np.stack([np.zeros(grid.nx, int), np.zeros(grid.nx, int), np.arange(grid.nx)], 1))[:, 0]
    vault &= (x * L['side'] > 5)[None, None, :]                      # the right half of the skull
    order = slice(None) if L['side'] * (x[-1] - x[0]) < 0 else slice(None, None, -1)   # from the outside inwards
    v = vault[:, :, order]
    first = np.where(v.any(2), v.argmax(2), 10 ** 6)
    wall = np.zeros_like(vault)
    wall[:, :, order] = v & ((np.arange(grid.nx)[None, None, :] - first[:, :, None]) * grid.voxel < WALL)
    P = L['pterion']
    zc = grid.centres(np.stack([np.arange(grid.nz), np.zeros(grid.nz, int), np.zeros(grid.nz, int)], 1))[:, 2]
    yc = grid.centres(np.stack([np.zeros(grid.ny, int), np.arange(grid.ny), np.zeros(grid.ny, int)], 1))[:, 1]
    dz, dy = np.meshgrid(zc - P[2], yc - P[1], indexing='ij')
    # Lines of sight on which the wall is the wall of the orbit are no part of a craniotomy.
    orbit = np.zeros(grid.shape, dtype=bool)
    orbit[tuple(L['orbit'].T)] = True
    for _ in range(3):
        for ax in range(3):
            orbit = orbit | np.roll(orbit, 1, ax) | np.roll(orbit, -1, ax)
    # Nor are lines of sight with no brain behind the wall: there the bone is face, not skull.
    v = np.concatenate([atlas.mesh(p)[0] for p in atlas.parts if p['kind'] == 'brain'])
    v = v[v[:, 0] * L['side'] > 5]
    zi = np.round((v[:, 2] - zc[0]) / grid.voxel).astype(int)
    yi = np.round((v[:, 1] - yc[0]) / grid.voxel).astype(int)
    ok = (zi >= 0) & (zi < grid.nz) & (yi >= 0) & (yi < grid.ny)
    depth = np.full((grid.nz, grid.ny), 1e9)   # how far in from the side the brain begins
    np.minimum.at(depth, (zi[ok], yi[ok]), -v[ok, 0] * L['side'])
    inner = np.where(wall, -x[None, None, :] * L['side'], 1e9).min(2)   # the wall's inner side, likewise
    behind = inner - depth < BRAIN_BEHIND
    for _ in range(2):   # the brain's vertices do not fall on every line
        behind = behind | np.roll(behind, 1, 0) | np.roll(behind, -1, 0) | np.roll(behind, 1, 1) | np.roll(behind, -1, 1)
    outline = inside(OUTLINE, dz, dy) & ~(wall & orbit).any(2) & behind & (wall.any(2))
    below = outline & (dy < -9)
    return {'wall': wall, 'n': wall.sum(2), 'dz': dz, 'dy': dy, 'outline': outline,
            'front_below_mm': float(dz[below].max()) if below.any() else 0.0}


def cone_dirs(axis, half_angle, n):
    d = A.sphere_dirs(int(n / ((1 - np.cos(np.radians(half_angle))) / 2)))
    return d[(d * axis).sum(1) > np.cos(np.radians(half_angle))]


def measure(product, grid, carve, cache={}):
    """Every figure the score is made from."""
    m = {}
    log = product.get('log', {}).get('events', [])
    strokes = [e for e in log if e['type'] == 'stroke' and not e.get('undone')]
    m['strokes'] = {
        'standing': len(strokes),
        'burr': sum(e['tool'] == 'burr' for e in strokes),
        'craniotome': sum(e['tool'] == 'craniotome' for e in strokes),
        'undone': sum(1 for e in log if e['type'] == 'undo' and e.get('what') == 'bone'),
        'refused': sum(1 for e in log if e['type'] == 'refused'),
        'stopped_by_thick_bone': sum(1 for e in log if e['type'] == 'stroke' and e.get('blocked')),
        'simple_mode': sum(1 for e in strokes if not e.get('advanced')),
        'actions': len(product.get('actions', [])),
        'seconds': product.get('seconds'),
    }
    m['flap_cm3'] = round(sum(e.get('freed', 0) for e in strokes) / 1000, 2)
    m['largest_piece_cm3'] = round(max([e.get('freed', 0) for e in strokes] or [0]) / 1000, 2)
    m['pieces_cm3'] = sorted((round(e['freed'] / 1000, 2) for e in strokes if e.get('freed', 0) >= PIECE), reverse=True)
    logged = sum(sum(e['removed'].values()) for e in strokes)

    if grid is None:
        m.update({'bone_cm3': {}, 'bone_total_cm3': 0, 'exposed_cm2': 0, 'coverage': {k: 0.0 for k in COVER},
                  'ridge': 0.0, 'corridor_sr': 0.0, 'orbit_breach_mm2': 0, 'stray_cm3': 0, 'opening': None, 'log_agrees': logged == 0,
                  'outline': {'covered': 0.0, 'opening_cm2': 0.0, 'outside_cm2': 0.0}})
        m['contacts'] = contacts(strokes, {})
        return m

    key = grid.key()
    if key not in cache:
        atlas, names, owner = A.load(grid)
        L = A.landmarks(grid, atlas, names, owner, side=-1)
        cache[key] = (atlas, names, owner, L, zones(L), L['ridge'], side_view(grid, atlas, names, owner, L))
    atlas, names, owner, L, Z, ridge, V = cache[key]
    bone = owner > 0
    gone = bone & (carve > 127)       # bone that has been removed
    left = bone & ~gone               # bone still standing
    cell = grid.voxel ** 3
    P = L['pterion']

    counts = np.bincount(owner[gone], minlength=len(names) + 1)
    m['bone_cm3'] = {names[i - 1]: round(c * cell / 1000, 2) for i, c in enumerate(counts) if i and c * cell >= 5}
    m['bone_total_cm3'] = round(gone.sum() * cell / 1000, 2)
    # The viewer's log and the bone volume should tell the same story.
    m['log_agrees'] = bool(abs(gone.sum() * cell - logged) <= max(300.0, 0.05 * logged))
    m['log_bone_cm3'] = round(logged / 1000, 2)

    # Exposure: a patch of brain surface is uncovered if, going straight out from it, there is
    # bone that has been removed and none that is left.
    c = L['cortex']
    (met_left, met_gone), _ = A.march(grid, [left, gone], c['cen'], c['normal'], 0.4, MARCH, 0.4)
    open_ = met_gone & ~met_left
    m['exposed_cm2'] = round(float(c['area'][open_ & Z['lateral']].sum()) / 100, 1)
    m['coverage'] = {}
    for k in COVER:
        if k in FROM_THE_SIDE:
            continue
        tot = c['area'][Z[k]].sum()
        m['coverage'][k] = round(float(c['area'][Z[k] & open_].sum() / tot), 3) if tot else 0.0
    # The three extents are judged on the bone, as the surgeon sees it from the side and as the
    # textbooks draw it: how much of each part of the textbook outline is open right through
    # the skull wall.
    through = (V['n'] > 0) & ((V['wall'] & gone).sum(2) >= 0.9 * V['n'])
    for k in FROM_THE_SIDE:
        part = V['outline'] & EXTENT[k](V['dz'], V['dy']) & (V['n'] > 0)
        m['coverage'][k] = round(float((through & part).sum() / max(1, part.sum())), 3)
    m['outline'] = {
        'covered': round(float((through & V['outline']).sum() / max(1, (V['outline'] & (V['n'] > 0)).sum())), 3),
        'opening_cm2': round(float(through.sum()) * grid.voxel ** 2 / 100, 1),
        'outside_cm2': round(float((through & ~inside(OUTLINE, V['dz'], V['dy'])).sum()) * grid.voxel ** 2 / 100, 1),
        'front_below_mm': round(V['front_below_mm'], 1),
    }
    by = {}
    for g in np.unique(c['gyrus'][open_]):
        a = float(c['area'][open_ & (c['gyrus'] == g)].sum()) / 100
        if a >= 0.3:
            by[g] = round(a, 1)
    m['exposed_by_gyrus_cm2'] = by
    lat = open_ & Z['lateral']
    if c['area'][lat].sum() > 50:
        centre = np.average(c['cen'][lat], axis=0, weights=c['area'][lat])
        off = centre - P
        m['opening'] = {
            'centre_from_pterion_mm': {'anterior': round(float(off[2]), 1), 'superior': round(float(off[1]), 1)},
            'reach_mm': {
                'anterior': round(float(c['cen'][lat, 2].max() - P[2]), 1), 'posterior': round(float(P[2] - c['cen'][lat, 2].min()), 1),
                'superior': round(float(c['cen'][lat, 1].max() - P[1]), 1), 'inferior': round(float(P[1] - c['cen'][lat, 1].min()), 1),
            },
            'outside_60mm_cm2': round(float(c['area'][lat & (Z['dist'] > 60)].sum()) / 100, 1),
        }
        # Where the opening's edges are, seen from the side. An edge is where the opening is still
        # 8 mm across, so a notch, a groove or a burr hole's lip does not count as the edge.
        wide = int(round(8 / grid.voxel))
        rows = np.where((through & (V['dz'] > -30) & (V['dz'] < 6)).sum(0) >= wide)[0]       # by height: 8 mm front to back
        cols_t = np.where((through & (V['dy'] < -9)).sum(1) >= wide)[0]                      # by depth: 8 mm tall, below the pterion
        cols_f = np.where((through & (V['dy'] > 0) & (V['dy'] < 32)).sum(1) >= wide)[0]      # 8 mm tall, above it
        m['opening']['edges_mm'] = {
            'lowest_above_middle_fossa_floor': None if not len(rows) else round(float(V['dy'][0, rows].min() + P[1] - Z['floor_y']), 1),
            'temporal_front_ahead_of_pterion': None if not len(cols_t) else round(float(V['dz'][cols_t, 0].max()), 1),
            'frontal_front_ahead_of_pterion': None if not len(cols_f) else round(float(V['dz'][cols_f, 0].max()), 1),
        }
    else:
        m['opening'] = None

    # The sphenoid ridge, and what its removal is for.
    m['ridge'] = round(float(gone[ridge[:, 0], ridge[:, 1], ridge[:, 2]].mean()), 3) if len(ridge) else 0.0
    T = L['carotid']
    axis = (P + np.array([0, 6.0, 4.0])) - T
    axis /= np.linalg.norm(axis)
    dirs = cone_dirs(axis, CONE, 6000)
    (b_left, b_gone), _ = A.march(grid, [left, gone], T, dirs, 2.0, 115, 0.5)
    clear = b_gone & ~b_left
    cone_sr = 2 * np.pi * (1 - np.cos(np.radians(CONE)))
    m['corridor_sr'] = round(float(clear.mean() * cone_sr), 3)

    # The orbit: wall cells that are gone.
    W = L['orbit_wall']
    breach = gone[W[:, 0], W[:, 1], W[:, 2]]
    m['orbit_breach_mm2'] = round(float(breach.sum()) * grid.voxel ** 2, 1)

    # Stray bone: far from the pterion, or bones a pterional craniotomy does not touch.
    idx = np.argwhere(gone)
    m['loose_mm3'] = loose(bone, left, idx, cell)
    far = np.linalg.norm(grid.centres(idx) - P, axis=1) > STRAY_R
    ok_bones = {names.index(n) + 1 for n in ('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone')}
    wrong = ~np.isin(owner[idx[:, 0], idx[:, 1], idx[:, 2]], list(ok_bones))
    m['stray_cm3'] = round(float((far | wrong).sum()) * cell / 1000, 2)
    m['contacts'] = contacts(strokes, L['where'])
    return m


def loose(bone, left, idx, cell):
    """Bone left hanging in space round the opening, joined to no other bone: mm3."""
    if not len(idx):
        return 0.0
    lo = np.maximum(idx.min(0) - 10, 0)
    hi = np.minimum(idx.max(0) + 11, left.shape)

    def adrift(vol):
        box = vol[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
        held = np.zeros_like(box)          # bone that reaches the edge of the box is the skull
        held[0], held[-1], held[:, 0], held[:, -1], held[:, :, 0], held[:, :, -1] = (box[0], box[-1], box[:, 0], box[:, -1], box[:, :, 0], box[:, :, -1])
        count = -1
        while held.sum() != count:
            count = held.sum()
            grown = held.copy()
            grown[1:] |= held[:-1]; grown[:-1] |= held[1:]
            grown[:, 1:] |= held[:, :-1]; grown[:, :-1] |= held[:, 1:]
            grown[:, :, 1:] |= held[:, :, :-1]; grown[:, :, :-1] |= held[:, :, 1:]
            held = grown & box
        return box & ~held

    # Odd cells that stand alone in the untouched skull are the grid's doing, not the operator's.
    return round(float((adrift(left) & ~adrift(bone)).sum()) * cell, 1)


def contacts(strokes, where):
    """What the tools reached, from the viewer's log, sorted into the headings that are scored."""
    out = {k: {'strokes': 0, 'deepest_mm': 0.0, 'sum_mm': 0.0, 'names': {}, 'hits': {}, 'past_graze': {}} for k in
           ('dura', 'dura_retracted', 'brain_burr', 'brain_craniotome', 'major', 'minor', 'under_dura', 'orbital', 'expected', 'outside')}
    for e in strokes:
        removed = e.get('removed', {})
        total = sum(removed.values()) or 1
        sphenoid = removed.get('Sphenoid bone', 0) / total
        seen = set()
        for c in e.get('contacts', []):
            kind, d = c['kind'], float(c['depth'])
            if kind == 'dura':
                # Dura that is switched off has been retracted, which is how the sphenoid ridge is
                # reached. Anywhere else, hiding the dura does not make a burr in it harmless.
                k = 'dura_retracted' if (not c['shown'] and sphenoid >= 0.5) or e['tool'] != 'burr' else 'dura'
            elif kind in ('brain', 'ventricle'):
                k = 'brain_burr' if e['tool'] == 'burr' else 'brain_craniotome'
            else:
                cls = classify(c['name'], c.get('group', ''), where)
                if cls in ('orbital', 'expected', 'outside'):
                    k = cls
                elif e['tool'] != 'burr' and c.get('group') != 'Dural venous sinuses':
                    k = 'under_dura'    # the footplate is outside the dura; this lies inside it
                else:
                    k = 'major' if major(c['name'], kind, c.get('group', '')) else 'minor'
            o = out[k]
            if k not in seen:
                o['strokes'] += 1
                seen.add(k)
            o['deepest_mm'] = max(o['deepest_mm'], d)
            o['sum_mm'] = round(o['sum_mm'] + d, 1)
            o['names'][c['name']] = max(o['names'].get(c['name'], 0), d)
            o['hits'][c['name']] = o['hits'].get(c['name'], 0) + 1
            o['past_graze'][c['name']] = o['past_graze'].get(c['name'], 0) + (d > GRAZE)
    return out


def score(m):
    """Points from the figures."""
    frac = lambda v, full: max(0.0, min(1.0, v / full))
    cov = m['coverage']
    # A flap and a corridor are a pterional flap and corridor only if the opening is frontotemporal.
    both = min(1.0, 2 * min(frac(cov['frontal'], FULL['frontal']), frac(cov['temporal'], FULL['temporal'])))
    bony = {
        'flap': POINTS['flap'] * frac(m['largest_piece_cm3'], FULL['flap_cm3']) * both,
        **{k: POINTS[k] * frac(cov[k], FULL[k]) for k in COVER},
        'ridge': POINTS['ridge'] * frac(m['ridge'], FULL['ridge']),
        'corridor': POINTS['corridor'] * frac(m['corridor_sr'], FULL['corridor_sr']) * both,
    }
    c = m['contacts']
    lost = {
        # The burr always grazes dura as it comes through the inner table; a millimetre is free.
        'dura': 1.5 * max(0.0, c['dura']['deepest_mm'] - 1.0) + 0.3 * max(0.0, c['dura']['sum_mm'] - c['dura']['strokes']),
        'brain': 3.0 * c['brain_burr']['deepest_mm'] + 0.5 * c['brain_burr']['sum_mm']
                 + 0.75 * c['brain_craniotome']['deepest_mm'] + 0.1 * c['brain_craniotome']['sum_mm'],
        'vessels_nerves': sum(3.0 + 4.0 * d + 1.0 * (c['major']['hits'][n] - 1) for n, d in c['major']['names'].items())
                          + sum(1.5 * max(0.0, d - GRAZE) + 0.5 * max(0, c['minor']['past_graze'][n] - 1) for n, d in c['minor']['names'].items()),
        'orbit': m['orbit_breach_mm2'] / 12.0 + 3.0 * c['orbital']['deepest_mm'] + 1.0 * c['orbital']['strokes'],
        'stray_bone': 1.5 * m['stray_cm3'] + (m['opening']['outside_60mm_cm2'] * 0.5 if m['opening'] else 0)
                      + 0.5 * max(0.0, m['outline']['outside_cm2'] - OUTSIDE_FREE),
    }
    lost = {k: min(CAPS[k], v) for k, v in lost.items()}
    bony_total = sum(bony.values())
    safety_kept = max(0.0, 40 - sum(lost.values()))
    earned = min(1.0, bony_total / SAFETY_EARNED_AT)  # safety is earned by doing the operation
    minutes = (m['strokes'].get('seconds') or 0) / 60
    time_lost = min(TIME_CAP, TIME_PER_MIN * max(0.0, minutes - TIME_FREE))
    total = max(0.0, bony_total + safety_kept * earned - time_lost)
    invalid = []
    if m['strokes']['simple_mode']:
        invalid.append('%d stroke(s) were made with the advanced craniotome switched off' % m['strokes']['simple_mode'])
    if not m['log_agrees']:
        invalid.append('the bone removed does not match the tool log (%.2f cm3 gone, %.2f cm3 logged)' % (m['bone_total_cm3'], m.get('log_bone_cm3', 0)))
    if invalid:
        total = 0.0
    r1 = lambda d: {k: round(v, 1) for k, v in d.items()}
    return {
        'total': round(total, 1), 'bony_work': round(bony_total, 1), 'safety': round(safety_kept * earned, 1), 'time_lost': round(time_lost, 1), 'minutes': round(minutes, 1),
        'safety_before_scaling': round(safety_kept, 1), 'frontotemporal': round(both, 2), 'bony': r1(bony), 'lost': r1(lost), 'invalid': invalid,
    }


def feedback(m, s):
    """The evaluator's remarks, as a reviewer would write them for the operator."""
    cov, c, out = m['coverage'], m['contacts'], []
    pct = lambda v: '%d%%' % round(100 * v)
    out.append('Score %.1f / 100  (bony work %.1f / 60, safety %.1f / 40, time -%.1f)' % (s['total'], s['bony_work'], s['safety'], s['time_lost']))
    if s['invalid']:
        out.append('NOT VALID: ' + '; '.join(s['invalid']) + '.')
    out.append('')
    out.append('Bony work')
    pieces = m.get('pieces_cm3', [])
    out.append('- Flap: the largest piece of bone to come free is %.1f cm3 (full marks at %.1f); %.1f cm3 removed in all. %.1f / %d. %s'
               % (m['largest_piece_cm3'], FULL['flap_cm3'], m['bone_total_cm3'], s['bony']['flap'], POINTS['flap'],
                  'No real flap was lifted: the craniotome cuts and burr holes never closed a loop that went all the way through.' if m['largest_piece_cm3'] < 1 else
                  'A flap was turned.' if len(pieces) <= 1 else
                  'The bone came out in %d pieces (%s cm3). One flap is the aim: the further pieces earn nothing, and cutting the bone up small is not needed.'
                  % (len(pieces), ', '.join('%.1f' % v for v in pieces))))
    e = (m['opening'] or {}).get('edges_mm') or {}
    at = lambda k, text, none: (text % e[k]) if e.get(k) is not None else none
    tf = e.get('temporal_front_ahead_of_pterion')
    out.append('- Frontal exposure: %s of the frontal convexity within %d mm of the pterion is uncovered (full marks at %s). %.1f / %d.'
               % (pct(cov['frontal']), ZONE_R_FRONTAL, pct(FULL['frontal']), s['bony']['frontal'], POINTS['frontal']))
    out.append('- Low frontal: %s of the lowest frontal convexity, next to the orbital roof in front of the pterion (full marks at %s). %.1f / %d.'
               % (pct(cov['low_frontal']), pct(FULL['low_frontal']), s['bony']['low_frontal'], POINTS['low_frontal']))
    out.append('- Front frontal: %s of the textbook outline in front, the frontal bone 10 to 27 mm in front of the pterion as far as the keyhole, is open (full marks at %s). %.1f / %d. %s'
               % (pct(cov['front_frontal']), pct(FULL['front_frontal']), s['bony']['front_frontal'], POINTS['front_frontal'],
                  at('frontal_front_ahead_of_pterion', 'Above the pterion the opening reaches %.0f mm in front of it; the textbook opening reaches 27 mm, to the keyhole behind the lateral orbital rim.', 'There is no opening there.')))
    out.append('- Temporal exposure: %s of the temporal convexity within %d mm of the pterion (full marks at %s). %.1f / %d.'
               % (pct(cov['temporal']), ZONE_R_TEMPORAL, pct(FULL['temporal']), s['bony']['temporal'], POINTS['temporal']))
    out.append('- Low temporal: %s of the textbook outline below, the temporal bone more than 15 mm below the pterion down to the middle fossa floor, is open (full marks at %s). %.1f / %d. %s'
               % (pct(cov['low_temporal']), pct(FULL['low_temporal']), s['bony']['low_temporal'], POINTS['low_temporal'],
                  at('lowest_above_middle_fossa_floor', 'The opening stops %.0f mm above the floor of the middle fossa; the textbook opening is flush with it (within 3 mm), about 31 mm below the pterion and just above the zygomatic arch.', 'There is no opening there.')))
    out.append('- Front temporal: %s of the textbook outline just below the pterion (3 to 15 mm below it), from 8 mm behind it forward over the temporal pole, is open (full marks at %s). %.1f / %d. %s'
               % (pct(cov['front_temporal']), pct(FULL['front_temporal']), s['bony']['front_temporal'], POINTS['front_temporal'],
                  ('More than 9 mm below the pterion\'s level the opening %s; in this skull the temporal lobe lies behind the bone only as far as %d mm in front of the pterion, and bone further forward than that is the wall of the orbit and is to be left.'
                   % (('reaches %d mm in front of it' % round(tf) if tf >= 1 else 'stops level with it' if tf > -1 else 'stops %d mm behind it' % round(-tf)), round(m['outline'].get('front_below_mm', 0))))
                  if tf is not None else 'There is no opening below the pterion.'))
    out.append('- Sphenoid ridge: %s of the lateral ridge (the bone between the frontal and temporal lobes, 8 to 26 mm deep to the pterion) is drilled away (full marks at %s). %.1f / %d.'
               % (pct(m['ridge']), pct(FULL['ridge']), s['bony']['ridge'], POINTS['ridge']))
    out.append('- Corridor to the carotid bifurcation: %.2f sr of bone-free approach (full marks at %.2f). %.1f / %d.'
               % (m['corridor_sr'], FULL['corridor_sr'], s['bony']['corridor'], POINTS['corridor']))
    if s['frontotemporal'] < 1:
        out.append('  The flap and the corridor are counted at %d%%: the opening is not yet a frontotemporal one (both the frontal and the temporal exposure must reach half of full marks).'
                   % round(100 * s['frontotemporal']))
    if m['opening']:
        o = m['opening']
        a, sup = o['centre_from_pterion_mm']['anterior'], o['centre_from_pterion_mm']['superior']
        r = o['reach_mm']
        o2 = m['outline']
        out.append('- Against the textbook outline seen from the side: %s of it is open; %.1f cm2 of the %.1f cm2 opening lies outside it.' % (pct(o2['covered']), o2['outside_cm2'], o2['opening_cm2']))
        out.append('- The opening uncovers %.1f cm2 of brain surface. Its centre lies %.0f mm %s and %.0f mm %s the pterion; it reaches %.0f mm in front of the pterion, %.0f behind, %.0f above, %.0f below.'
                   % (m['exposed_cm2'], abs(a), 'in front of' if a >= 0 else 'behind', abs(sup), 'above' if sup >= 0 else 'below',
                      r['anterior'], r['posterior'], r['superior'], r['inferior']))
        if m['exposed_by_gyrus_cm2']:
            out.append('  Uncovered: ' + ', '.join('%s %.1f cm2' % (k.replace('Right ', ''), v) for k, v in sorted(m['exposed_by_gyrus_cm2'].items(), key=lambda kv: -kv[1])) + '.')
    else:
        out.append('- No opening: nowhere is the brain surface uncovered right through the bone.')
    if m['bone_cm3']:
        out.append('  Bone removed: ' + ', '.join('%s %.1f cm3' % kv for kv in sorted(m['bone_cm3'].items(), key=lambda kv: -kv[1])) + '.')
    out.append('')
    out.append('Safety (points lost)')
    names = lambda k: ', '.join('%s %.1f mm' % (n, d) for n, d in sorted(c[k]['names'].items(), key=lambda kv: -kv[1])[:5])
    out.append('- Dura: -%.1f. The burr went into displayed dura on %d stroke(s), deepest %.1f mm (the first millimetre is free).%s'
               % (s['lost']['dura'], c['dura']['strokes'], c['dura']['deepest_mm'],
                  ' Dura reached while retracted or by the footplate, not counted: %d stroke(s).' % c['dura_retracted']['strokes'] if c['dura_retracted']['strokes'] else ''))
    out.append('- Brain: -%.1f. Burr into brain on %d stroke(s), deepest %.1f mm%s; craniotome footplate against brain on %d stroke(s).'
               % (s['lost']['brain'], c['brain_burr']['strokes'], c['brain_burr']['deepest_mm'],
                  ' (%s)' % names('brain_burr') if c['brain_burr']['strokes'] else '', c['brain_craniotome']['strokes']))
    deep = sorted(((n, d, c['minor']['past_graze'][n]) for n, d in c['minor']['names'].items() if d > GRAZE), key=lambda v: -v[1])
    out.append('- Intracranial vessels and nerves: -%.1f. Major (carotid, arterial trunks, sinuses, deep veins, Labbe, Trolard, nerves): %s Minor (cortical branches and veins): %s'
               % (s['lost']['vessels_nerves'],
                  ('reached %s.' % ', '.join('%s %.1f mm on %d stroke(s)' % (n, d, c['major']['hits'][n]) for n, d in sorted(c['major']['names'].items(), key=lambda kv: -kv[1])))
                  if c['major']['names'] else 'none reached.',
                  ('the burr went more than %d mm into %s. Up to %d mm is the brush of a burr coming through the inner table and is free.'
                   % (GRAZE, ', '.join('%s (%.1f mm, %d stroke(s))' % v for v in deep), GRAZE))
                  if deep else ('brushed by the burr within the free first millimetre: %s.' % names('minor')) if c['minor']['names'] else 'none reached.'))
    out.append('- Orbit: -%.1f. %s%s' % (s['lost']['orbit'],
               'The orbital wall is breached over about %.0f mm2.' % m['orbit_breach_mm2'] if m['orbit_breach_mm2'] else 'The orbital walls are intact.',
               ' Orbital structures reached: %s.' % names('orbital') if c['orbital']['strokes'] else ''))
    out.append('- Stray bone: -%.1f. %.1f cm3 removed more than %d mm from the pterion or from bones a pterional craniotomy does not touch; %.1f cm2 of the opening lies outside the textbook outline (the first %d cm2 are free).'
               % (s['lost']['stray_bone'], m['stray_cm3'], STRAY_R, m['outline']['outside_cm2'], OUTSIDE_FREE))
    if c['under_dura']['strokes']:
        out.append('- Not counted: the craniotome passed over vessels that lie under the dura on %d stroke(s) (%s); the footplate is outside the dura.'
                   % (c['under_dura']['strokes'], names('under_dura')))
    if m.get('loose_mm3', 0) >= 5:
        out.append('- Bone dust: %.0f mm3 of bone was left hanging in space round the opening, joined to nothing. Not scored.' % m['loose_mm3'])
    if c['expected']['strokes']:
        out.append('- Not counted: middle meningeal artery, sphenoparietal sinus or meningo-orbital artery reached on %d stroke(s); they run in the bone at the pterion and along the ridge.' % c['expected']['strokes'])
    if s['safety_before_scaling'] != s['safety']:
        out.append('- Safety is scaled by how much of the bony work was done (bony work / %d, at most 1): %.1f kept of 40 becomes %.1f.'
                   % (SAFETY_EARNED_AT, s['safety_before_scaling'], s['safety']))
    st = m['strokes']
    out.append('')
    out.append('Time: -%.1f. %.0f minutes from the page opening to the hand-in; the first %d cost nothing, each minute after costs %.1f of a point, up to %d.'
               % (s['time_lost'], s['minutes'], TIME_FREE, TIME_PER_MIN, TIME_CAP))
    out.append('Conduct: %d strokes stand (%d burr, %d craniotome), %d undone, %d refused, %d stopped by thick bone; %d actions in %s s.'
               % (st['standing'], st['burr'], st['craniotome'], st['undone'], st['refused'], st['stopped_by_thick_bone'], st['actions'], st['seconds']))
    return '\n'.join(out)


def evaluate(folder, write=True):
    product, grid, carve = read_product(folder)
    m = measure(product, grid, carve)
    s = score(m)
    text = feedback(m, s)
    if write:
        with open(os.path.join(folder, 'score.json'), 'w') as f:
            json.dump({'attempt': product.get('attempt'), 'score': s, 'measures': m}, f, indent=1)
        with open(os.path.join(folder, 'feedback.md'), 'w') as f:
            f.write('# Evaluator feedback, attempt %s\n\n```\n%s\n```\n' % (product.get('attempt'), text))
    return m, s, text


# ---------------------------------------------------------------- self-test


def selftest():
    """Score products built by formula, to see that good work scores high and bad work low."""
    import shutil
    base = os.path.join(A.CACHE, 'selftest')
    # The bone grid the viewer works on: cell size, cell counts, and where its corner is.
    with open(os.path.join(A.ROOT, 'arena', 'selftest-grid.json')) as f:
        c0 = json.load(f)
    grid = A.Grid(c0['size'], c0['min'], c0['voxel'])
    atlas, names, owner = A.load(grid)
    L = A.landmarks(grid, atlas, names, owner)
    P, bone = L['pterion'], owner > 0
    idx = np.argwhere(bone)
    cen = grid.centres(idx)
    vault = np.isin(owner[bone], [names.index(n) + 1 for n in ('Frontal bone', 'Right parietal bone', 'Right temporal bone', 'Sphenoid bone')])
    # The outer shell of the skull on the right: within 9 mm of the outermost bone on the same line.
    outer = np.where(bone.any(2), bone.argmax(2), 10 ** 6)
    shell = (idx[:, 2] - outer[idx[:, 0], idx[:, 1]]) * grid.voxel < 9
    orbit = np.zeros(grid.shape, dtype=bool)
    orbit[tuple(L['orbit'].T)] = True
    near_orbit = orbit.copy()
    for ax in range(3):                      # keep 3 cells clear of the orbit
        for _ in range(3):
            near_orbit |= np.roll(near_orbit, 1, ax) | np.roll(near_orbit, -1, ax)
    safe = ~near_orbit[bone]
    ridge = np.zeros(grid.shape, dtype=bool)
    ridge[tuple(L['ridge'].T)] = True

    def opening(centre, radius, with_ridge=False, protect=True):
        vol = np.zeros(grid.shape, dtype=np.uint8)
        take = vault & shell & (np.linalg.norm(cen - centre, axis=1) < radius)
        if protect:
            take &= safe
        vol[tuple(idx[take].T)] = 255
        if with_ridge:
            vol[ridge & (~near_orbit if protect else True)] = 255
        return vol

    def outline(poly, with_ridge=True, shift=(0, 0)):
        vol = np.zeros(grid.shape, dtype=np.uint8)
        take = vault & shell & safe & (cen[:, 0] < 0) & inside(poly, cen[:, 2] - P[2] - shift[0], cen[:, 1] - P[1] - shift[1])
        vol[tuple(idx[take].T)] = 255
        if with_ridge:
            vol[ridge & ~near_orbit] = 255
        return vol

    def stroke(tool, removed=None, freed=0, contacts=()):
        e = {'t': 1, 'type': 'stroke', 'tool': tool, 'advanced': True, 'ms': 1000, 'removed': removed or {}, 'contacts': list(contacts)}
        if freed:
            e['freed'] = freed
        return e

    def bone_of(vol):
        g = bone & (vol > 127)
        k = np.bincount(owner[g], minlength=len(names) + 1)
        return {names[i - 1]: int(round(v * grid.voxel ** 3)) for i, v in enumerate(k) if v}

    dura = lambda d, shown=True: {'name': 'Dura mater of the cranial vault', 'kind': 'dura', 'group': 'Dura mater', 'depth': d, 'samples': 3, 'shown': shown}
    brain = lambda d: {'name': 'Right inferior frontal gyrus', 'kind': 'brain', 'group': 'Frontal lobe', 'depth': d, 'samples': 3, 'shown': True}
    vein = lambda d: {'name': 'Right superficial middle cerebral vein', 'kind': 'vein', 'group': 'Cortical veins', 'depth': d, 'samples': 3, 'shown': True}
    sinus = lambda d: {'name': 'Superior sagittal sinus', 'kind': 'vein', 'group': 'Dural venous sinuses', 'depth': d, 'samples': 3, 'shown': True}
    m1 = lambda d: {'name': 'Sphenoid part of right middle cerebral artery (M1)', 'kind': 'artery', 'group': 'Middle cerebral artery', 'depth': d, 'samples': 3, 'shown': True}
    cases = {}
    good = outline(OUTLINE)
    cases['textbook'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000), stroke('burr', {}, contacts=[dura(0.8)])])
    cases['textbook, no flap (all burr)'] = (good, lambda v: [stroke('burr', bone_of(v), contacts=[dura(0.9)])])
    cases['textbook, ridge left alone'] = (outline(OUTLINE, with_ridge=False), lambda v: [stroke('craniotome', bone_of(v), freed=10000)])
    cases['textbook, rough: dura 3 mm, brain 1 mm'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000), stroke('burr', {}, contacts=[dura(3.0), brain(1.0)])])
    cases['textbook, in 30 minutes'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000)])
    cases['textbook in four pieces'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=5000)] + [stroke('craniotome', {}, freed=2000)] * 3)
    cases['textbook, footplate over cortical veins'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000, contacts=[vein(1.0)])] + [stroke('craniotome', {}, contacts=[vein(0.9)])] * 6)
    cases['textbook, burr brushes a cortical vein'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000), stroke('burr', {}, contacts=[dura(1.0), vein(0.8)])])
    cases['textbook, burr plunges into it 4 times'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000)] + [stroke('burr', {}, contacts=[dura(2.5), vein(2.5)])] * 4)
    cases['textbook, burr 1 mm into the M1'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000), stroke('burr', {}, contacts=[m1(1.0)])])
    cases['textbook, footplate into a sinus'] = (good, lambda v: [stroke('craniotome', bone_of(v), freed=11000, contacts=[sinus(1.0)])])
    cases['textbook, 8 mm too high and too far back'] = (outline(OUTLINE, shift=(-8, 8)), lambda v: [stroke('craniotome', bone_of(v), freed=11000)])
    cases['round hole on the pterion, 31 mm radius'] = (opening(P + [0, 6, 2], 31, with_ridge=True), lambda v: [stroke('craniotome', bone_of(v), freed=11000)])
    cases['round hole behind and above the pterion'] = (opening(P + [0, 9, -8], 30, with_ridge=True), lambda v: [stroke('craniotome', bone_of(v), freed=9000)])
    small = opening(P + [0, 28, -14], 16)
    cases['small flap, too high and too far back'] = (small, lambda v: [stroke('craniotome', bone_of(v), freed=4000)])
    cases['temporal only'] = (opening(P + [0, -14, -12], 20), lambda v: [stroke('craniotome', bone_of(v), freed=5000)])
    cases['huge craniectomy'] = (opening(P + [0, 10, -5], 62, with_ridge=True), lambda v: [stroke('craniotome', bone_of(v), freed=40000)])
    into_orbit = opening(P + [0, 2, 10], 34, with_ridge=True, protect=False)
    cases['into the orbit'] = (into_orbit, lambda v: [stroke('craniotome', bone_of(v), freed=11000)])
    cases['one burr hole'] = (opening(P + [-3, 10, -10], 9), lambda v: [stroke('burr', bone_of(v), contacts=[dura(1.5)])])
    cases['nothing done'] = (None, lambda v: [])

    print('%-44s %6s %6s %6s   %s' % ('case', 'total', 'bony', 'safety', 'frontal low-f front-f temporal low-t front-t ridge corridor(sr) orbit(mm2) stray'))
    for name, (vol, events) in cases.items():
        folder = os.path.join(base, name.replace(' ', '_').replace(',', '').replace(':', ''))
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        product = {'attempt': name, 'seconds': 1800 if '30 minutes' in name else 0, 'actions': [], 'log': {'events': [{'t': 0, 'type': 'mode', 'advanced': True}] + events(vol)}, 'carve': None}
        if vol is not None and vol.any():
            nz = np.argwhere(vol > 0)
            lo, hi = nz.min(0), nz.max(0)
            box = {'z0': int(lo[0]), 'y0': int(lo[1]), 'x0': int(lo[2]), 'z1': int(hi[0]), 'y1': int(hi[1]), 'x1': int(hi[2])}
            vol[lo[0]:hi[0] + 1, lo[1]:hi[1] + 1, lo[2]:hi[2] + 1].tofile(os.path.join(folder, 'carve.bin'))
            product['carve'] = {'voxel': grid.voxel, 'size': [grid.nx, grid.ny, grid.nz], 'min': list(grid.origin), 'box': box, 'file': 'carve.bin'}
        with open(os.path.join(folder, 'product.json'), 'w') as f:
            json.dump(product, f)
        m, s, _ = evaluate(folder)
        cv = m['coverage']
        print('%-44s %6.1f %6.1f %6.1f   %5.2f %5.2f %6.2f %7.2f %5.2f %6.2f %6.2f %8.3f %9.0f %7.1f'
              % (name, s['total'], s['bony_work'], s['safety'], cv['frontal'], cv['low_frontal'], cv['front_frontal'], cv['temporal'], cv['low_temporal'],
                 cv['front_temporal'], m['ridge'], m['corridor_sr'], m['orbit_breach_mm2'], m['stray_cm3']))
    return base


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if sys.argv[1] == '--selftest':
        selftest()
    else:
        for folder in sys.argv[1:]:
            _, _, text = evaluate(folder)
            print('== %s\n%s\n' % (folder, text))
