"""The internal acoustic canal, and the facial and vestibulocochlear nerves led through it.

For tools/build_data.py. BodyParts3D's temporal bone has only a shallow dimple where the
internal acoustic canal should open, about 4 mm deep. Its vestibulocochlear nerve runs on
through solid petrous bone 7 mm below that dimple, and its facial nerve never enters the bone
at all: it loops under the petrous ridge, past the jugular foramen, and down beside the
styloid process. Both are put right here.

The canal is bored as a blind tube from the dimple to a fundus 9 mm into the bone. Each nerve
is cut where it has left the brainstem and led on from there along a new course:

- CN VIII across the cerebellopontine angle, through the porus, along the back and lower
  half of the canal, to end at the fundus.
- CN VII the same way along the front and upper half of the canal, then on through the bone
  as it runs in the facial (fallopian) canal: the labyrinthine segment forward and outward to
  the geniculate ganglion, a sharp turn backward (the first genu), the tympanic segment back,
  out and a little down, a second turn (the second genu) into the mastoid segment, straight
  down to the stylomastoid foramen, and from there forward, outward and down, where it meets
  the dataset's own nerve again on its way to the parotid.

The fallopian canal itself is not bored: inside the bone the nerve is hidden, as it is in a
real temporal bone, until the burr opens the bone over it.

The canal's size follows published morphometry (about 9 mm long and 4.4 mm across), scaled to
where this skull puts the porus (the dimple). Beyond the fundus the facial nerve follows the
course of the OpenEar specimen ZETA's facial nerve, set against the bony labyrinth fitted in
tools/labyrinth.py (see there): over the cochlea, under the lateral semicircular canal and over
the oval window, and down the mastoid to the stylomastoid foramen (the cleft behind the base of
the styloid), which that specimen's nerve reaches within 1.7 mm. Its centre stays at least 1 mm
from the labyrinth's fluid space, which leaves a few tenths of a millimetre of bone round a
nerve 1.4 mm thick.

All positions are in viewer millimetres (X = patient left, Y = up, Z = anterior), worked out on
the right side. The left side of this skull is the right side mirrored 1.3 mm off the midline,
and its plans are the right side's mirrored the same way.
"""
import math

MIRROR = 1.3  # x_left = -x_right - MIRROR


def _mirror(p):
    return (-p[0] - MIRROR, p[1], p[2])


def _add(*vs):
    return tuple(sum(v[k] for v in vs) for k in range(3))


def _mul(v, k):
    return (v[0] * k, v[1] * k, v[2] * k)


def _unit(v):
    n = math.sqrt(sum(c * c for c in v))
    return (v[0] / n, v[1] / n, v[2] / n)


# The canal's axis: from the dimple on the back of the petrous bone, laterally and 15 degrees
# forward, level. axis_at(t) is t mm along it from the mouth of the dimple; the bone surface
# meets the axis at about t = 2, and the canal is walled all round from t = 4 to the fundus at
# FUNDUS_T. The line is set 1 mm low and to the side of the dimple's own centre, so that the
# cylinder meets the rim of the dimple in one clean outline.
IAC_MOUTH = (-25.5, -21.3, -7.0)
IAC_DIR = (-math.cos(math.radians(15)), 0.0, math.sin(math.radians(15)))
IAC_RADIUS = 2.2
FUNDUS_T = 11.0


def axis_at(t):
    return _add(IAC_MOUTH, _mul(IAC_DIR, t))


# Inside the canal the facial nerve lies in front and above, the vestibulocochlear behind and below.
_FRONT_UP = _unit(_add((IAC_DIR[2], 0.0, -IAC_DIR[0]), (0.0, 1.0, 0.0)))   # forward-up, across the axis
VII_OFF = _mul(_FRONT_UP, 1.2)
VIII_OFF = _mul(_FRONT_UP, -0.9)

# The stylomastoid foramen: a short blind bore up into the cleft behind the base of the
# styloid process, along the last of the mastoid segment, so the nerve leaves the bone through
# an opening rather than out of the solid surface.
SMF = (-45.4, -34.6, -5.9)
_SMF_UP = _unit((-1.0, 4.0, -1.0))               # the mastoid segment's direction, upward
SMF_RADIUS = 1.4

# Bone id -> the blind canals bored in it, each (from, to, radius): from out in the open to
# the closed end inside the bone.
CANALS = {'FJ6478': [(axis_at(-5.0), axis_at(FUNDUS_T), IAC_RADIUS),
                     (_add(SMF, _mul(_SMF_UP, -3.0)), _add(SMF, _mul(_SMF_UP, 6.0)), SMF_RADIUS)]}
CANALS['FJ6391'] = [(_mirror(a), _mirror(b), r) for a, b, r in CANALS['FJ6478']]

# Nerve id -> how it is re-routed (see reroute):
#   cut_x   where the nerve has left the brainstem; everything medial to this is kept as it was
#   join_y  the height below the skull base at which the new course meets the old mesh again;
#           with none, the new course ends where its path ends, rounded off (CN VIII at the fundus)
#   path    the new course, after the cut
_VII = dict(cut_x=-15.0, join_y=-40.5, path=[
    _add(axis_at(-1.5), VII_OFF),             # in the angle, just short of the porus
    _add(axis_at(3.0), VII_OFF),              # in the canal
    _add(axis_at(7.0), VII_OFF),
    _add(axis_at(10.3), VII_OFF),             # at the fundus, leaving it by its front upper quarter
    (-36.4, -19.6, -2.5),                     # labyrinthine segment, forward, outward and up,
    (-37.6, -18.7, -1.3),                     #   over the cochlea
    (-39.1, -18.4, 0.1),                      # geniculate ganglion; the first genu
    (-40.7, -19.2, 0.0),
    (-42.3, -20.2, -1.2),                     # tympanic segment, back, out and down, under the
    (-43.9, -21.4, -2.8),                     #   lateral canal and over the oval window
    (-45.4, -22.2, -4.5),
    (-46.3, -23.4, -5.9),                     # the second genu
    (-46.6, -25.6, -6.9),
    (-46.7, -28.5, -7.0),                     # mastoid segment, straight down
    (-46.3, -31.6, -6.8),
    SMF,                                      # stylomastoid foramen
    (-46.4, -37.4, -3.7),                     # forward, outward and down, out of the bone
])
_VIII = dict(cut_x=-15.0, path=[
    _add(axis_at(-1.5), VIII_OFF),
    _add(axis_at(3.0), VIII_OFF),
    _add(axis_at(7.0), VIII_OFF),
    _add(axis_at(9.8), VIII_OFF),             # the fundus
])


def _mirror_plan(plan):
    out = dict(plan, cut_x=-plan['cut_x'] - MIRROR, path=[_mirror(p) for p in plan['path']])
    return out


NERVES = {'FJ3899': _VII, 'FJ3894': _VIII,                                  # right
          'FJ3938': _mirror_plan(_VII), 'FJ3932': _mirror_plan(_VIII)}      # left


def reroute(verts, faces, plan):
    """Take a facial or vestibulocochlear nerve off its course and lead it along plan['path'].
    Returns (verts, faces, summary), in BodyParts3D coordinates.

    The nerve is cut where it has left the brainstem, and, for the facial nerve, again below
    the skull base. The root and everything below the second cut are kept; what lay between
    is dropped. A tube of the nerve's own thickness then follows the path from the first cut,
    leaving it the way the root was heading, to the second cut, which it meets along the old
    nerve's own direction; without a second cut it ends in a rounded tip. The result is one
    closed surface.
    """
    from build_data import (ORIGIN, NERVE_SIDES, NERVE_STEP, split_plane, smooth_path, band, ring_turn,
                            closed_surface, raw_point, v_add, v_sub, v_dist, v_unit, v_cross, v_dot, v_len)

    def centre(pts, ring):
        return tuple(sum(pts[i][c] for i in ring) / len(ring) for c in range(3))

    def girth(pts, ring):
        c = centre(pts, ring)
        return sum(v_dist(pts[i], c) for i in ring) / len(ring)

    low = None
    if 'join_y' in plan:
        rims = []
        (low_v, low_f), high, bad = split_plane(verts, faces, 2, plan['join_y'] + ORIGIN[2], rims)
        if bad or len(rims) != 1:
            raise ValueError('nerve: expected one clean cut below the skull base')
        low = (low_v, low_f, rims[0][0])
    else:
        high = (verts, faces)
    rims = []
    cut = plan['cut_x'] + ORIGIN[0]
    below, above, bad = split_plane(high[0], high[1], 0, cut, rims)
    if bad or len(rims) != 1:
        raise ValueError('nerve: expected one clean cut beside the brainstem')
    medial, k = (above, 1) if cut < 0 else (below, 0)
    root_v, root_f = list(medial[0]), medial[1]
    root_rim = rims[0][k]
    start = centre(root_v, root_rim)
    back = [p for p in root_v if 1.0 < abs(p[0] - cut) < 4.0]
    start_dir = v_unit(v_sub(start, tuple(sum(p[c] for p in back) / len(back) for c in range(3))))
    path = [raw_point(p) for p in plan['path']]
    r0 = girth(root_v, root_rim)

    out_v, out_f = list(root_v), list(root_f)
    if low:
        low_v, low_f, low_rim = low
        end = centre(low_v, low_rim)
        near = [p for p in low_v if 1.0 < end[2] - p[2] < 4.0]
        end_dir = v_unit(v_sub(tuple(sum(p[c] for p in near) / len(near) for c in range(3)), end))
        r1 = girth(low_v, low_rim)
        base = len(out_v)
        out_v += low_v
        out_f += [(a + base, b + base, c + base) for a, b, c in low_f]
        low_ring = [i + base for i in low_rim]
        line = smooth_path([start] + path + [end], start_dir, end_dir, NERVE_STEP)
    else:
        end_dir = v_unit(v_sub(path[-1], path[-2]))
        r1 = r0
        line = smooth_path([start] + path, start_dir, end_dir, NERVE_STEP)

    total = sum(v_dist(line[i], line[i + 1]) for i in range(len(line) - 1))
    tangent = v_unit(v_sub(line[1], line[0]))
    turn = ring_turn(out_v, root_rim, tangent)
    if low and ring_turn(out_v, low_ring[::-1], end_dir) != turn:
        raise ValueError('nerve: the two cut ends face the same way')
    e1 = v_unit(v_cross(tangent, (0.0, 0.0, 1.0)))
    rings, run = [root_rim], 0.0

    def ring_at(c, tangent, r):
        nonlocal e1
        e1 = v_unit(v_sub(e1, tuple(tangent[k] * v_dot(e1, tangent) for k in range(3))))
        e2 = v_cross(tangent, e1)
        ring = []
        for s in range(NERVE_SIDES):
            a = 2 * math.pi * s / NERVE_SIDES
            ring.append(len(out_v))
            out_v.append(v_add(v_add(c, e1, r * math.cos(a)), e2, turn * r * math.sin(a)))
        return ring

    last = len(line) - 1 if low else len(line)
    for i in range(1, last):
        run += v_dist(line[i - 1], line[i])
        nxt = line[min(i + 1, len(line) - 1)]
        tangent = v_unit(v_sub(nxt, line[i - 1]))
        r = r0 + (r1 - r0) * run / total          # thins evenly from the root to the join
        rings.append(ring_at(line[i], tangent, r))
    if low:
        rings.append(low_ring[::-1])
    else:
        # A rounded tip: rings closing in over one radius, then a point.
        for s in (0.35, 0.65, 0.88):
            rings.append(ring_at(v_add(line[-1], tangent, r1 * s), tangent, r1 * math.sqrt(1 - s * s)))
    for i in range(len(rings) - 1):
        out_f += band(out_v, rings[i], rings[i + 1])
    if not low:
        tip = len(out_v)
        out_v.append(v_add(line[-1], tangent, r1))
        ring = rings[-1]
        out_f += [(ring[s], ring[(s + 1) % len(ring)], tip) for s in range(len(ring))]
    return out_v, out_f, dict(length=total, girth=(r0, r1), open=closed_surface(out_v, out_f))
