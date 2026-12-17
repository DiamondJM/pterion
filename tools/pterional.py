"""The textbook pterional craniotomy, and how bad it is to reach each vessel and nerve.

For tools/build_compete.py. Distances are in mm, in viewer space (see anatomy.py).
"""
import numpy as np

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
BRAIN_BEHIND = 15.0       # mm: bone counts as skull wall if brain lies within this of its inner side
WALL = 9.0                # mm: the skull wall is the bone within this of the outer surface, seen from the side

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
