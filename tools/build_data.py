#!/usr/bin/env python3
"""Pack BodyParts3D head meshes into data/atlas.bin + data/atlas.json.

Usage:  python3 -I tools/build_data.py <dir-of-FJ*.obj> <out-dir>

Input:  Wavefront .obj files from BodyParts3D / Anatomography 4.3, named FJ####.obj,
        each with the standard "# English name : ..." header.
Output: atlas.bin  - little-endian; per part a Float32 xyz block and a Uint16 index block
        atlas.json - part list with names, groups and byte offsets

Coordinates are converted from BodyParts3D (x = patient left, y = posterior,
z = up, millimetres) to viewer space (X = patient left, Y = up, Z = anterior),
re-centred on the skull.
"""
import heapq
import json
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves this folder off the path
import facial  # noqa: E402  the internal acoustic canal, and CN VII and VIII through it
import labyrinth  # noqa: E402  the cochlea, vestibule and semicircular canals

ORIGIN = (0.0, -85.0, 1530.0)  # BodyParts3D mm; roughly the centre of the cranium

# Skull: the dataset carries two near-identical generations; this is the complete one.
BONES = {
    'FJ6310': 'Neurocranium', 'FJ6385': 'Neurocranium', 'FJ6472': 'Neurocranium',
    'FJ6411': 'Neurocranium', 'FJ6391': 'Neurocranium', 'FJ6478': 'Neurocranium',
    'FJ6485': 'Neurocranium', 'FJ6309': 'Neurocranium',
    'FJ6380': 'Facial skeleton', 'FJ6468': 'Facial skeleton', 'FJ6397': 'Facial skeleton',
    'FJ6483': 'Facial skeleton', 'FJ6383': 'Facial skeleton', 'FJ6470': 'Facial skeleton',
    'FJ6376': 'Facial skeleton', 'FJ6465': 'Facial skeleton', 'FJ6384': 'Facial skeleton',
    'FJ6471': 'Facial skeleton', 'FJ6374': 'Facial skeleton', 'FJ6463': 'Facial skeleton',
    'FJ6486': 'Facial skeleton', 'FJ6399': 'Facial skeleton', 'FJ3201': 'Facial skeleton',
    'FJ6295': 'Cervical spine', 'FJ6296': 'Cervical spine', 'FJ3161': 'Cervical spine',
    'FJ3164': 'Cervical spine', 'FJ3167': 'Cervical spine', 'FJ3170': 'Cervical spine',
    'FJ3172': 'Cervical spine',
}

# Vessel meshes superseded by a longer or better-connected mesh of the same vessel.
DROP = {
    'FJ1682',  # old ICA trunk; FJ4993 joins the newer common carotid
    'FJ1725',  # old vertebral; FJ5015 runs further down the neck
    'FJ3564',  # old common carotid stub
    'FJ3585',  # old internal jugular stub
    'FJ4770',  # bilateral duplicate of the central sulcus arteries
    'FJ3483', 'FJ3485',  # left-only neck stubs (left side is produced by mirroring)
    'FJ5134',  # mislabelled duplicate of the MCA middle temporal branch
    'FJ4977',  # labelled anterior communicating but is a vertical midline twig
    'FJ4706',  # second anterior communicating artery; FJ1655 sits at the A1-A2 junction
    'FJ5043',  # unattached fragment
}

MERGE_MIRROR = {'FJ4704'}  # sinus confluence

# Older-generation labels that the newer generation corrects.
RENAME_BY_ID = {
    'FJ1687': 'Right calcarine artery',
    'FJ1691': 'Right parieto-occipital artery',
}

RENAME = {
    'Right great cerebral vein': 'Great cerebral vein (of Galen)',
    'Right basal vein': 'Right basal vein (of Rosenthal)',
    'Right superior anastomotic vein': 'Right superior anastomotic vein (of Trolard)',
    'Right inferior anastomotic vein': 'Right inferior anastomotic vein (of Labbe)',
    'Right distal medial striate artery': 'Right distal medial striate artery (recurrent artery of Heubner)',
    'Sphenoid part of right middle cerebral artery': 'Sphenoid part of right middle cerebral artery (M1)',
    'Insular part of right middle cerebral artery': 'Insular part of right middle cerebral artery (M2)',
    'Right anterior cerebral artery': 'Right anterior cerebral artery (A1)',
    'Precommunicating part of right posterior cerebral artery': 'Precommunicating part of right posterior cerebral artery (P1)',
    'Postcommunicating part of right posterior cerebral artery': 'Postcommunicating part of right posterior cerebral artery (P2)',
    'Trunk of rightpericallosal artery': 'Trunk of right pericallosal artery',
}

GROUP_ORDER = [
    'Neurocranium', 'Facial skeleton', 'Teeth', 'Cervical spine',
    'Dura mater',
    'Frontal lobe', 'Parietal lobe', 'Temporal lobe', 'Occipital lobe', 'Limbic lobe and insula',
    'White matter and commissures', 'Basal ganglia', 'Thalamus and hypothalamus',
    'Hypothalamic nuclei', 'Brainstem', 'Cerebellum', 'Spinal cord',
    'Ventricular system',
    'CN I Olfactory', 'CN II Optic', 'CN III Oculomotor', 'CN IV Trochlear', 'CN V Trigeminal',
    'CN V1 Ophthalmic division', 'CN V2 Maxillary division', 'CN V3 Mandibular division',
    'CN VI Abducens', 'CN VII Facial', 'CN VIII Vestibulocochlear', 'CN IX Glossopharyngeal',
    'CN X Vagus', 'CN XI Accessory', 'CN XII Hypoglossal', 'Cranial nerves in the neck',
    'Circle of Willis', 'Internal carotid artery', 'Ophthalmic artery',
    'Anterior cerebral artery', 'Middle cerebral artery', 'Posterior cerebral artery',
    'Vertebrobasilar system', 'External carotid artery', 'Neck arteries',
    'Dural venous sinuses', 'Deep cerebral veins', 'Jugular and neck veins',
    'Cortical veins', 'Face, scalp and orbit veins',
]
DEFAULT_OFF = {'Cervical spine', 'Neck arteries', 'Jugular and neck veins',
               'Hypothalamic nuclei', 'Spinal cord', 'Cranial nerves in the neck'}

# Which side of the skull a small vessel or nerve is on. The viewer opens with the small ones inside the
# skull showing and the rest not; an operation may ask for those in the orbit too (tools/build_compete.py).
INSIDE_GROUPS = {'CN I Olfactory', 'Circle of Willis', 'Internal carotid artery', 'Anterior cerebral artery',
                 'Middle cerebral artery', 'Posterior cerebral artery', 'Vertebrobasilar system',
                 'Dural venous sinuses', 'Deep cerebral veins', 'Cortical veins'}
ORBIT_GROUPS = {'CN III Oculomotor', 'CN V1 Ophthalmic division', 'Ophthalmic artery'}
INSIDE_NAMES = re.compile(r'(trunk of|frontal branch of|parietal branch of) (left|right) middle meningeal artery|'
                          r'posterior meningeal artery|superior tympanic artery|middle meningeal nerve', re.I)
ORBIT_NAMES = re.compile(r'orbital branch of (left|right) (middle meningeal artery|maxillary nerve)|zygomatic nerve$|'
                         r'central retinal vein|ophthalmic vein|lacrimal vein|nasofrontal vein', re.I)
OUTSIDE_NAMES = re.compile(r'neck part|nasal (branch|nerve)', re.I)   # the ends of V1 in the nose


def zone(name, group):
    """'skull', 'orbit' or 'outside'."""
    if OUTSIDE_NAMES.search(name):
        return 'outside'
    if group in INSIDE_GROUPS or INSIDE_NAMES.search(name):
        return 'skull'
    if group in ORBIT_GROUPS or ORBIT_NAMES.search(name):
        return 'orbit'
    return 'outside'



# The "large vessel" set: the trunks that feed and form the circle of Willis, and the
# main venous outflow. Everything else is treated as a small branch or tributary.
MAJOR_ARTERY = re.compile(
    r'^(trunk of right (internal carotid|common carotid|vertebral) artery|trunk of basilar artery|'
    r'anterior communicating artery|right posterior communicating artery|'
    r'right anterior cerebral artery \(a1\)|precommunicating part of right posterior cerebral artery \(p1\)|'
    r'sphenoid part of right middle cerebral artery \(m1\))$', re.I)
MAJOR_VEIN = re.compile(
    r'superior sagittal sinus|inferior sagittal sinus|straight sinus|sinus confluence|transverse sinus|'
    r'sigmoid sinus|^right cavernous sinus$|petrosal sinus|internal jugular vein|great cerebral vein|'
    r'internal cerebral vein|^right basal vein', re.I)


# The next stretch of each main trunk is shown from the start as well. These go by mesh, because
# the dataset gives all thirteen pieces of the PICA the same name: the two listed are the trunk
# from the vertebral artery and the trunk that carries on from it, found by which ends meet.
MAJOR_BRANCHES = {
    'FJ1699',                      # A2 and on: pericallosal artery
    'FJ1660', 'FJ5135', 'FJ1718',  # M2: the two insular parts and the inferior trunk
    'FJ1714', 'FJ5161',            # P2
    'FJ1656',                      # AICA
    'FJ1715', 'FJ1711',            # PICA
}


def is_major(kind, name, fj=None):
    return fj in MAJOR_BRANCHES or bool((MAJOR_ARTERY if kind == 'artery' else MAJOR_VEIN).search(name))


# Trunks cut in two where they enter the skull, so the neck portion gets its own entry.
# fj -> (BodyParts3D z of the cut in mm, name below the cut, name above the cut)
SPLIT = {
    # external opening of the carotid canal
    'FJ4993': (1492.0, 'Right internal carotid artery, extracranial (cervical) part',
               'Right internal carotid artery, intracranial part'),
    # above the loop over the atlas, at the foramen magnum
    'FJ5015': (1484.0, 'Right vertebral artery, extracranial part (V1-V3)',
               'Right vertebral artery, intracranial part (V4)'),
}
# Whole meshes that lie in the neck.
NECK = {'FJ4986', 'FJ4989'}  # common carotid, external carotid trunk


# Everything else that hangs below the skull base behind the jaw is also neck: the lower
# external carotid trunk, the first centimetres of its branches, the upper spinal vessels.
# The zone is BodyParts3D z below NECK_Z and y behind NECK_Y (the back edge of the mandibular
# ramus). A vessel that crosses the zone boundary by more than NECK_MIN_MM is cut in two.
NECK_Z = 1484.0
NECK_Y = -100.0
NECK_MIN_MM = 6.0
NECK_GROUP = {'artery': 'Neck arteries', 'vein': 'Jugular and neck veins'}


def split_plane(verts, faces, axis, d, rims=None):
    """Cut a mesh with the plane verts[axis] = d. Returns (below, above, open_chains);
    below and above are (verts, faces), each closed with a flat cap so cross-section
    fills still work. open_chains counts cut outlines that could not be capped.

    Given a list as rims, the cuts are left open instead, for something else to be joined
    on: each outline is added to the list as (below_ids, above_ids), the vertices round the
    opening of either piece, in the direction the triangles that close it must run."""
    # Weld vertices that share a position: the source meshes have duplicated seams,
    # which would otherwise leave the cut outline open.
    first = {}
    remap = [first.setdefault(v, i) for i, v in enumerate(verts)]
    faces = [t for t in ((remap[a], remap[b], remap[c]) for a, b, c in faces) if len(set(t)) == 3]
    side = [1 if v[axis] >= d else 0 for v in verts]
    out_v = ([], [])
    out_f = ([], [])
    index = ({}, {})
    cut_pts = {}
    segments = []

    def vid(sd, key):
        if key not in index[sd]:
            index[sd][key] = len(out_v[sd])
            out_v[sd].append(verts[key[1]] if key[0] == 'v' else cut_pts[key])
        return index[sd][key]

    def cut(a, b):
        key = ('c', min(a, b), max(a, b))
        if key not in cut_pts:
            pa, pb = verts[a], verts[b]
            t = (d - pa[axis]) / (pb[axis] - pa[axis])
            q = [pa[k] + t * (pb[k] - pa[k]) for k in range(3)]
            q[axis] = d
            cut_pts[key] = tuple(q)
        return key

    for f in faces:
        poly = ([], [])
        seg = []
        for k in range(3):
            a, b = f[k], f[(k + 1) % 3]
            poly[side[a]].append(('v', a))
            if side[a] != side[b]:
                c = cut(a, b)
                poly[0].append(c)
                poly[1].append(c)
                seg.append(c)
        if len(seg) == 2:
            segments.append(seg)
        for sd in (0, 1):
            ids = [vid(sd, k) for k in poly[sd]]
            for k in range(1, len(ids) - 1):
                out_f[sd].append((ids[0], ids[k], ids[k + 1]))

    # Chain the cut segments into closed loops and fan-fill each one.
    nbr = {}
    for a, b in segments:
        nbr.setdefault(a, []).append(b)
        nbr.setdefault(b, []).append(a)
    u, w = [(1, 2), (2, 0), (0, 1)][axis]  # in-plane axes, u x w = +axis
    todo = set(nbr)
    open_chains = 0
    while todo:
        start = todo.pop()
        loop, prev, cur, closed = [start], None, start, False
        while len(nbr[cur]) == 2:
            nxt = nbr[cur][0] if nbr[cur][0] != prev else nbr[cur][1]
            prev, cur = cur, nxt
            if cur == start:
                closed = True
                break
            if cur not in todo:
                break
            todo.discard(cur)
            loop.append(cur)
        if not closed or len(loop) < 3:
            open_chains += 1
            continue
        pts = [cut_pts[k] for k in loop]
        cu = sum(q[u] for q in pts) / len(pts)
        cw = sum(q[w] for q in pts) / len(pts)
        area = sum((pts[i][u] - cu) * (pts[(i + 1) % len(pts)][w] - cw)
                   - (pts[(i + 1) % len(pts)][u] - cu) * (pts[i][w] - cw) for i in range(len(pts)))
        ccw = loop if area > 0 else loop[::-1]  # counter-clockwise seen from the + side
        if rims is not None:
            rims.append(([vid(0, k) for k in ccw], [vid(1, k) for k in ccw[::-1]]))
            continue
        centre_pt = [0.0, 0.0, 0.0]
        centre_pt[axis], centre_pt[u], centre_pt[w] = d, cu, cw
        for sd in (0, 1):
            centre = len(out_v[sd])
            out_v[sd].append(tuple(centre_pt))
            ids = [vid(sd, k) for k in ccw]
            for i in range(len(ids)):
                a, b = ids[i], ids[(i + 1) % len(ids)]
                # the piece below is capped facing +, the piece above facing -
                out_f[sd].append((centre, a, b) if sd == 0 else (centre, b, a))
    return (out_v[0], out_f[0]), (out_v[1], out_f[1]), open_chains


def extent(pts):
    if not pts:
        return 0.0
    return sum((max(p[k] for p in pts) - min(p[k] for p in pts)) ** 2 for k in range(3)) ** 0.5


def split_neck(verts, faces):
    """Returns (head, neck, open_chains): the mesh in two pieces, either of which may be None."""
    inside = [v for v in verts if v[2] < NECK_Z and v[1] >= NECK_Y]
    if extent(inside) < NECK_MIN_MM:
        return (verts, faces), None, 0
    if extent([v for v in verts if not (v[2] < NECK_Z and v[1] >= NECK_Y)]) < NECK_MIN_MM:
        return None, (verts, faces), 0
    (lv, lf), (hv, hf), o1 = split_plane(verts, faces, 2, NECK_Z)
    (fv, ff), (nv, nf), o2 = split_plane(lv, lf, 1, NECK_Y)
    head_v = hv + fv
    head_f = hf + [(a + len(hv), b + len(hv), c + len(hv)) for a, b, c in ff]
    return (head_v, head_f), (nv, nf), o1 + o2


def classify_vessel(name):
    n = name.lower()
    is_vein = bool(re.search(r'vein|sinus|venous|plexus', n)) and 'carotid sinus' not in n
    if is_vein:
        if re.search(r'sagittal sinus|straight sinus|sinus confluence|transverse sinus|sigmoid sinus|'
                     r'occipital sinus|marginal sinus|cavernous sinus|intercavernous|petrosal sinus|'
                     r'sphenoparietal|basilar venous plexus', n):
            return 'vein', 'Dural venous sinuses'
        if re.search(r'internal cerebral|basal vein|great cerebral|thalamostriate|choroid vein|'
                     r'septum pellucidum|caudate|deep middle cerebral|anterior cerebral vein|'
                     r'interpeduncular|pontine vein|medullary vein|precentral cerebellar|hypophysis', n):
            return 'vein', 'Deep cerebral veins'
        if re.search(r'superior cerebral vein|inferior cerebral vein|superficial middle cerebral|'
                     r'anastomotic|vermis|cerebellar', n):
            return 'vein', 'Cortical veins'
        if re.search(r'jugular|vertebral vein', n):
            return 'vein', 'Jugular and neck veins'
        return 'vein', 'Face, scalp and orbit veins'
    if re.search(r'middle meningeal|superficial temporal|deep temporal|middle temporal artery|'
                 r'external carotid|maxillary|facial|lingual|alveolar|palatine|infra-orbital|sphenopalatine|'
                 r'buccal|masseteric|mental|mylohyoid|submental|sublingual|infrahyoid|angular artery|'
                 r'lateral nasal|labial|pterygoid|pterygomeningeal|posterior meningeal|tympanic|'
                 r'stylomastoid|auricular|ascending pharyngeal|(?<!lateral )(?<!medial )(?<!parieto-)occipital artery', n):
        return 'artery', 'External carotid artery'
    if re.search(r'lateral occipital|medial occipital|parieto-occipital|calcarine|splenial|thalamo|'
                 r'posterior medial choroidal|collicular|posterior cerebral artery|postcommunicating', n) \
            and 'precommunicating' not in n:
        return 'artery', 'Posterior cerebral artery'
    if re.search(r'vertebral|basilar|cerebellar|pontine|spinal', n):
        return 'artery', 'Vertebrobasilar system'
    if re.search(r'anterior communicating|posterior communicating|precommunicating|'
                 r'anterior cerebral artery( \(a1\))?$|mammillary', n):
        return 'artery', 'Circle of Willis'
    if re.search(r'ophthalmic|lacrimal|supra-orbital|supratrochlear|retinal|ciliary|dorsal nasal|palpebral', n):
        return 'artery', 'Ophthalmic artery'
    if re.search(r'carotid|choroidal|hypophyseal|uncal', n):
        return 'artery', 'Internal carotid artery'
    if re.search(r'callosomarginal|pericallosal|medial frontobasal|polar frontal|medial striate', n):
        return 'artery', 'Anterior cerebral artery'
    return 'artery', 'Middle cerebral artery'


# ---------------------------------------------------------------- brain, dura, nerves
# These come from <raw>/cns. Unlike the vessels, both sides are modelled, so nothing is
# mirrored except the tentorium. BodyParts3D x is positive on the patient's left.

# Meshes superseded by a newer or more complete mesh of the same structure, and nerves that
# are not cranial nerves.
CNS_DROP = {
    'FJ1746', 'FJ1747',                      # inferior temporal gyrus, coarse generation
    'FJ1835', 'FJ1836',                      # superior parietal lobule incl. precuneus (now separate)
    'FJ1837', 'FJ1838', 'FJ1839', 'FJ1840',  # superior temporal gyrus in two coarse pieces
    'FJ7500', 'FJ7500M',                     # second lingual gyrus
    'FJ7504', 'FJ7504M',                     # cerebral crus; FJ1770/FJ1817 are the whole midbrain halves
    'FJ7483', 'FJ7483M',                     # anterior hypothalamic nucleus, over-tessellated copy
    'FJ7505', 'FJ7505M',                     # optic chiasm halves that overlap at the midline
    'FJ1741',                                # old fornix
    'FJ1796',                                # pituitary duplicate
    'FJ3855',                                # choroid plexus duplicate
    'FJ1843', 'FJ3889',                      # older tentorium halves
    'FJ1737',                                # central canal of spinal cord
    'FJ1315', 'FJ1366',                      # posterior ethmoidal nerve, older generation
}
CNS_RENAME_BY_ID = {
    'FJ3901': 'Right glossopharyngeal nerve',       # labelled left, lies on the right
    'FJ1735': 'Brachium of right superior colliculus',
    'FJ1736': 'Brachium of left superior colliculus',
    'FJ4011': 'Right nasociliary nerve',            # labelled infratrochlear
    'FJ4009': 'Right infratrochlear nerve',         # labelled as its palpebral branch
    'FJ4034': 'Nerve to right inferior oblique',    # labelled oculomotor trunk
    'FJ1758': 'Left cerebral white matter',         # labelled temporal lobe only
    'FJ1806': 'Right cerebral white matter',
    'FJ1770': 'Left half of midbrain',              # labelled cerebral crus
    'FJ1817': 'Right half of midbrain',
    'FJ3890': 'Dura mater of the cranial vault',
}
# Unsided names shared by a left and a right mesh; {s} / {S} become left / Left.
CNS_SIDED = {
    'Pons': '{S} half of pons',
    'Medulla oblongata': '{S} half of medulla oblongata',
    'Cerebellum': '{S} cerebellar hemisphere',
    'Hypothalamus': '{S} half of hypothalamus',
    'Tuber cinereum': '{S} half of tuber cinereum',
    'Mammillary body': '{S} mammillary body',
    'Periventricular nucleus': '{S} periventricular nucleus',
    'Choroid plexus of cerebral hemisphere': 'Choroid plexus of {s} lateral ventricle',
    'Optic chiasm': '{S} half of optic chiasm',
    'Short ciliary nerve': '{S} short ciliary nerves',
    'Pharyngeal nerve': '{S} pharyngeal nerve',
}
# The "large nerve" set: the twelve cranial nerve trunks (the olfactory and optic pathways for
# I and II) and the three divisions of the trigeminal. Everything else is a branch, but for those of the
# oculomotor nerve to the muscles: the trochlear and abducens nerves run to theirs in one mesh each.
MAJOR_NERVE = re.compile(
    r'^(left|right) (olfactory tract|optic nerve|optic tract|half of optic chiasm|oculomotor nerve|'
    r'trochlear nerve|trigeminal nerve|ophthalmic nerve|maxillary nerve|mandibular nerve|abducens nerve|'
    r'facial nerve|vestibulocochlear nerve|glossopharyngeal nerve|vagus nerve|accessory nerve|'
    r'hypoglossal nerve)$|^(superior|inferior) branch of (left|right) oculomotor nerve$|'
    r'^nerve to (left|right) (superior rectus|medial rectus|inferior rectus|inferior oblique|levator palpebrae superioris)$', re.I)
OCULOMOTOR_BRANCH = re.compile(r'branch of (left|right) oculomotor nerve$|^nerve to (left|right) ', re.I)
CNS_MIRROR = {'FJ7446'}   # right half of the tentorium
CNS_FLOOR_Z = 1380.0      # nothing is kept below this (the vagus runs on into the chest)
NECK_NERVES = {'CN IX Glossopharyngeal', 'CN X Vagus', 'CN XI Accessory', 'CN XII Hypoglossal'}

# (pattern, kind, group, tissue), first match wins. Tissue picks the viewer's material and
# cut colour: grey, white, nucleus, limbic, csf, plexus, dura, nerve.
CNS_RULES = [(re.compile(p, re.I), k, g, t) for p, k, g, t in [
    (r'cervical nerve|thoracic nerve|phrenic|long thoracic|great auricular|lesser occipital|'
     r'transverse cervical|subclavian', None, None, None),
    (r'dura mater|falx|tentorium', 'dura', 'Dura mater', 'dura'),
    (r'choroid plexus', 'ventricle', 'Ventricular system', 'plexus'),
    (r'ventricle|aqueduct|interventricular foramen', 'ventricle', 'Ventricular system', 'csf'),
    (r'spinal cord', 'brain', 'Spinal cord', 'grey'),
    # nerves, most specific first
    (r'olfactory', 'nerve', 'CN I Olfactory', 'nerve'),
    (r'optic (nerve|chiasm|tract)', 'nerve', 'CN II Optic', 'nerve'),
    (r'facial nerve|posterior auricular', 'nerve', 'CN VII Facial', 'nerve'),
    (r'nasociliary|ethmoidal|infratrochlear|supratrochlear|supra-orbital|ophthalmic nerve|'
     r'frontal nerve|lacrimal nerve|long ciliary|external nasal nerve', 'nerve', 'CN V1 Ophthalmic division', 'nerve'),
    (r'oculomotor|nerve to (left|right) (inferior|superior|medial|levator)|ciliary', 'nerve', 'CN III Oculomotor', 'nerve'),
    (r'(left|right) trochlear nerve', 'nerve', 'CN IV Trochlear', 'nerve'),
    (r'glossopharyngeal', 'nerve', 'CN IX Glossopharyngeal', 'nerve'),
    (r'vagus', 'nerve', 'CN X Vagus', 'nerve'),
    (r'accessory nerve', 'nerve', 'CN XI Accessory', 'nerve'),
    (r'hypoglossal', 'nerve', 'CN XII Hypoglossal', 'nerve'),
    (r'maxillary nerve|zygomatic nerve|infra-orbital|superior alveolar|palatine nerve|nasopalatine|'
     r'nasal nerve|pharyngeal nerve|middle meningeal nerve', 'nerve', 'CN V2 Maxillary division', 'nerve'),
    (r'mandibular nerve|buccal nerve|masseteric|pterygoid nerve|tensor veli|tensor tympani|otic ganglion|'
     r'auriculotemporal|inferior alveolar|lingual nerve|mylohyoid|mental nerve', 'nerve', 'CN V3 Mandibular division', 'nerve'),
    (r'trigeminal', 'nerve', 'CN V Trigeminal', 'nerve'),
    (r'abducens', 'nerve', 'CN VI Abducens', 'nerve'),
    (r'vestibulocochlear', 'nerve', 'CN VIII Vestibulocochlear', 'nerve'),
    (r'nerve', None, None, None),  # any other nerve is not cranial
    # brain
    (r'nucleus of hypothalamus|preoptic nucleus|supraoptic|suprachiasmatic|periventricular nucleus|'
     r'hypothalamic nucleus', 'brain', 'Hypothalamic nuclei', 'nucleus'),
    (r'white matter|corpus callosum|internal capsule|fornix|commissure|septum of telencephalon',
     'brain', 'White matter and commissures', 'white'),
    (r'caudate|putamen|globus pallidus', 'brain', 'Basal ganglia', 'nucleus'),
    (r'midbrain|colliculus|red nucleus|substantia nigra', 'brain', 'Brainstem', 'nucleus'),
    (r'pons|medulla oblongata', 'brain', 'Brainstem', 'grey'),
    (r'cerebell', 'brain', 'Cerebellum', 'grey'),
    (r'thalam|geniculate|habenula|pineal|hypothalamus|tuber cinereum|mammill|pituitary|subthalamic',
     'brain', 'Thalamus and hypothalamus', 'nucleus'),
    (r'hippocampus|amygdala', 'brain', 'Limbic lobe and insula', 'limbic'),
    (r'cingulate|parahippocampal|insula', 'brain', 'Limbic lobe and insula', 'grey'),
    (r'frontal gyrus|precentral|orbital gyrus|straight gyrus', 'brain', 'Frontal lobe', 'grey'),
    (r'postcentral|parietal lobule|supramarginal|angular gyrus|precuneus', 'brain', 'Parietal lobe', 'grey'),
    (r'temporal gyrus|fusiform', 'brain', 'Temporal lobe', 'grey'),
    (r'cuneus|lingual gyrus|occipital gyrus', 'brain', 'Occipital lobe', 'grey'),
]]


def classify_cns(name):
    for pat, kind, group, tissue in CNS_RULES:
        if pat.search(name):
            return kind, group, tissue
    return None, None, None


def overlap(a, b):
    """Shared volume of two bounding boxes as a fraction of the smaller box."""
    inter, va, vb = 1.0, 1.0, 1.0
    for i in range(3):
        inter *= max(0.0, min(a[i + 3], b[i + 3]) - max(a[i], b[i]))
        va *= max(a[i + 3] - a[i], 0.5)
        vb *= max(b[i + 3] - b[i], 0.5)
    return inter / min(va, vb)


def cns_parts(raw):
    folder = os.path.join(raw, 'cns')
    if not os.path.isdir(folder):
        return []
    found = []
    for fj in sorted((f[:-4] for f in os.listdir(folder) if f.endswith('.obj')),
                     key=lambda i: (int(re.sub(r'\D', '', i)), i)):
        if fj in CNS_DROP:
            continue
        name, verts, faces = read_obj(os.path.join(folder, fj + '.obj'))
        if not verts or not faces:
            print('  empty %s' % fj)
            continue
        name = CNS_RENAME_BY_ID.get(fj, name)
        bb = bbox(verts)
        if name in CNS_SIDED:
            side = 'left' if (bb[0] + bb[3]) / 2 > 0 else 'right'
            name = CNS_SIDED[name].format(s=side, S=side.capitalize())
        name = re.sub(r'^Trunk of (left|right) ', lambda m: m.group(1).capitalize() + ' ', name)
        name = re.sub(r'^Trunk of ', '', name)
        name = name[0].upper() + name[1:]
        kind, group, tissue = classify_cns(name)
        if kind is None:
            if not re.search(r'nerve', name, re.I):
                print('  unclassified %s %s' % (fj, name))
            continue
        if bb[5] < CNS_FLOOR_Z:
            continue
        # Two generations of the orbit nerves: a later mesh with the same name in the same
        # place replaces the earlier one. (The six olfactory filaments share a name but not a place.)
        found = [q for q in found if not (q['name'] == name and overlap(q['bb'], bb) > 0.5
                                          and not print('  newer %-8s replaces %-8s %s' % (fj, q['fj'], name)))]
        found.append(dict(fj=fj, name=name, kind=kind, group=group, tissue=tissue, bb=bb,
                          verts=verts, faces=faces))

    # Number structures that still share a name (olfactory filaments).
    count = {}
    for q in found:
        count[q['name']] = count.get(q['name'], 0) + 1
    seen = {}
    for q in sorted(found, key=lambda q: q['bb'][1]):  # front to back
        if count[q['name']] > 1:
            seen[q['name']] = seen.get(q['name'], 0) + 1
            q['name'] = '%s, filament %d' % (q['name'], seen[q['name']])

    out = []
    for q in found:
        fj, name, verts, faces = q['fj'], q['name'], q['verts'], q['faces']
        base = dict(kind=q['kind'], tissue=q['tissue'], mirror=fj in CNS_MIRROR,
                    major=q['kind'] == 'nerve' and bool(MAJOR_NERVE.search(name)))
        if q['bb'][2] < CNS_FLOOR_Z:
            _, (verts, faces), bad = split_plane(verts, faces, 2, CNS_FLOOR_Z)
            print('  floor %-8s %s%s' % (fj, name, ', UNCAPPED' if bad else ''))
        if fj in HYPOGLOSSAL:
            verts, faces, did = reroute_hypoglossal(verts, faces, HYPOGLOSSAL[fj])
            print('  canal %-8s %s: rootlets leaned %.1f mm, %.1f mm of new nerve %.1f mm thick%s'
                  % (fj, name, did['shift'], did['length'], 2 * did['girth'][1],
                     ', NOT CLOSED' if did['open'] else ''))
        if fj in facial.NERVES:
            verts, faces, did = facial.reroute(verts, faces, facial.NERVES[fj])
            print('  IAC   %-8s %s: %.1f mm of new nerve, %.1f to %.1f mm thick%s'
                  % (fj, name, did['length'], 2 * did['girth'][0], 2 * did['girth'][1],
                     ', NOT CLOSED' if did['open'] else ''))
        group = q['group']
        if group == 'Spinal cord':
            out.append(dict(base, fj=fj, name='Cervical spinal cord', group=group, verts=verts, faces=faces))
            continue
        if group in NECK_NERVES:
            if group == 'CN XII Hypoglossal':
                head, neck, bad = split_neck(verts, faces)   # runs forward under the jaw
            else:                                            # these three simply descend
                neck, head, bad = split_plane(verts, faces, 2, NECK_Z)
                head = head if head[1] else None
                neck = neck if neck[1] else None
            if neck:
                if head is None:
                    group = 'Cranial nerves in the neck'
                else:
                    print('  neck  %-8s %s: cut, %d + %d triangles%s'
                          % (fj, name, len(head[1]), len(neck[1]), ', UNCAPPED' if bad else ''))
                    out.append(dict(base, fj=fj + '-neck', name=name + ', neck part',
                                    group='Cranial nerves in the neck', verts=neck[0], faces=neck[1]))
                    verts, faces = head
        out.append(dict(base, fj=fj, name=name, group=group, verts=verts, faces=faces))
    return out


DURA_SAC = 'FJ3890'   # the dura around the cerebral hemispheres: a closed shell about 2 mm thick
DURA_GAP = 0.6        # mm left between the brain surface and the inner face of the dura
DURA_REACH = 6.0      # mm: how far from the inner face a vertex is looked at, and the most it is moved
CEREBRUM = re.compile(r' lobe$|^Limbic lobe|^White matter')


def tuck_under_dura(parts):
    """Pull cerebral cortex that pokes through the dura back inside it.

    The dura and the brain come from different models in the dataset and overlap in places,
    so patches of gyrus would show on the outside of the dura. The dura's inner face is found
    first (the side with brain a few millimetres off it). Each cerebral vertex within reach of
    that face is then measured against it, and one that lies in or beyond the dura, or closer
    to it than DURA_GAP, is moved straight back in. The same position always moves the same
    way, so neighbouring gyri stay in contact.
    """
    import math
    dura = next((p for p in parts if p['fj'] == DURA_SAC), None)
    brain = [p for p in parts if p['kind'] == 'brain' and CEREBRUM.search(p['group'])]
    if dura is None or not brain:
        return
    dv, df = dura['verts'], dura['faces']
    # Vertex normals, pointing out of the dura's own substance.
    nrm = [[0.0, 0.0, 0.0] for _ in dv]
    for a, b, c in df:
        (ax, ay, az), (bx, by, bz), (ex, ey, ez) = dv[a], dv[b], dv[c]
        ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, ex - ax, ey - ay, ez - az
        n = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        for i in (a, b, c):
            nrm[i][0] += n[0]
            nrm[i][1] += n[1]
            nrm[i][2] += n[2]
    for n in nrm:
        k = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) or 1.0
        n[0] /= k
        n[1] /= k
        n[2] /= k
    # Where the cerebrum is, to 2 mm, grown by one cell.
    V = 2.0
    occ = set()
    for p in brain:
        for x, y, z in p['verts']:
            occ.add((int(x // V), int(y // V), int(z // V)))
    occ = dilate(occ)
    # Inner face: the side with more brain in front of it than behind it, sampled 3 to 12 mm
    # off the surface both ways. (One sample is not enough: where cortex pokes right through,
    # there is brain close to the outer face as well.) Hashed in cells of DURA_REACH.
    R = DURA_REACH
    grid = {}
    inner = 0
    steps = [3.0 + 1.5 * k for k in range(7)]
    for (x, y, z), n in zip(dv, nrm):
        front = back = 0
        for d in steps:
            if (int((x + d * n[0]) // V), int((y + d * n[1]) // V), int((z + d * n[2]) // V)) in occ:
                front += 1
            if (int((x - d * n[0]) // V), int((y - d * n[1]) // V), int((z - d * n[2]) // V)) in occ:
                back += 1
        if front >= 3 and front > back + 1:
            grid.setdefault((int(x // R), int(y // R), int(z // R)), []).append((x, y, z, n[0], n[1], n[2]))
            inner += 1
    print('  dura: %d of %d vertices on the inner face' % (inner, len(dv)))

    ring = [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)]
    memo = {}
    total, touched, deepest, skipped = 0, 0, 0.0, 0
    for p in brain:
        verts, n, far = p['verts'], 0, 0.0
        for i, v in enumerate(verts):
            w = memo.get(v, 0)
            if w == 0:
                w = None
                x, y, z = v
                cx, cy, cz = int(x // R), int(y // R), int(z // R)
                best, bd = None, R * R
                for di, dj, dk in ring:
                    for u in grid.get((cx + di, cy + dj, cz + dk), ()):
                        d = (x - u[0]) ** 2 + (y - u[1]) ** 2 + (z - u[2]) ** 2
                        if d < bd:
                            bd, best = d, u
                if best is not None:
                    # Height above the inner face, measured from the nearest point on it.
                    h = (x - best[0]) * best[3] + (y - best[1]) * best[4] + (z - best[2]) * best[5]
                    if h < DURA_GAP:
                        m = DURA_GAP - h
                        if m <= R:
                            w = (x + best[3] * m, y + best[4] * m, z + best[5] * m, m)
                        else:
                            skipped += 1
                memo[v] = w
            if w:
                verts[i] = w[:3]
                n += 1
                far = max(far, w[3])
        if n:
            touched += 1
            total += n
            deepest = max(deepest, far)
            print('  tuck  %-8s %-40s %5d of %5d vertices, up to %.1f mm' % (p['fj'], p['name'], n, len(verts), far))
    print('  tucked %d vertices of %d cerebral parts under the dura, at most %.1f mm; %d left alone'
          % (total, touched, deepest, skipped))


# ---------------------------------------------------------------- hypoglossal canal
# BodyParts3D has no hypoglossal canal: its occipital bone is solid between the foramen magnum
# and the jugular foramen, and its hypoglossal nerve leaves the skull through the jugular
# foramen with IX, X and XI. Both are put right here. A canal is bored through the condylar
# part of the occipital bone on each side, and each nerve is taken off its old course and led
# through its canal, to rejoin the mesh as it was below the skull base. The canal's course
# and size follow published measurements of dry skulls and CT (see the README).
#
# All positions are in viewer millimetres (X = patient left, Y = up, Z = anterior). The left
# side of this skull is the right side mirrored 1.3 mm off the midline, and so are these.
OCCIPITAL = 'FJ6411'
CANAL_RADIUS = 2.4
# Bone id -> the lines the canals follow. Each runs the way the canal does on CT: forward and
# outward at about 35 degrees to the midline and a little downhill, from the wall of the
# foramen magnum above the middle third of the condyle, through the bar of bone between the
# foramen magnum and the jugular foramen, to the front of that bar above the front third of
# the condyle, about 4 mm medial to the jugular foramen. Both ends of each line are out in
# the open; the bone between them, about 9 mm of it, is what gets bored.
CANALS = {
    OCCIPITAL: [((-12.8, -37.8, -16.4), (-22.9, -42.0, -2.1)),
                ((11.5, -37.8, -16.4), (21.6, -42.0, -2.1))],
}
# Nerve id -> how it is re-routed:
#   root_x  the nerve's innermost point, in the medulla; nothing medial to this moves
#   cut_x   where the rootlets have gathered into one trunk; the nerve is cut here, and the
#           rootlets lean over so that this point comes to the first point of `path`
#   ease    how the lean builds up from root_x to cut_x: 1 is evenly, more keeps it small
#           near the medulla, which holds the lowest rootlet clear of the marginal sinus
#   path    the new course: from beside the canal's inner opening into it, along the canal,
#           out at the front and down, passing in front of and medial to the glossopharyngeal
#           nerve and the jugular vein
#   join_y  the height at which the new course meets the old mesh again
HYPOGLOSSAL = {
    'FJ4027': dict(root_x=-7.4, cut_x=-12.2, ease=2.0, join_y=-54.0, path=[
        (-13.3, -37.3, -12.6), (-15.3, -38.9, -12.8), (-17.0, -39.6, -10.4), (-18.7, -40.3, -8.0),
        (-20.4, -41.0, -5.7), (-21.9, -41.7, -4.1), (-23.3, -43.0, -3.2), (-24.6, -44.8, -3.0),
        (-25.1, -47.0, -3.1), (-26.4, -49.0, -4.3), (-28.6, -51.0, -5.3)]),
    'FJ3941': dict(root_x=6.1, cut_x=10.9, ease=2.0, join_y=-54.0, path=[
        (12.0, -37.3, -12.6), (14.0, -38.9, -12.8), (15.7, -39.6, -10.4), (17.4, -40.3, -8.0),
        (19.1, -41.0, -5.7), (20.6, -41.7, -4.1), (22.0, -43.0, -3.2), (23.3, -44.8, -3.0),
        (23.8, -47.0, -3.1), (25.1, -49.0, -4.3), (27.3, -51.0, -5.3)]),
}
NERVE_SIDES = 12      # vertices round the new stretch of nerve
NERVE_STEP = 0.5      # mm between its rings


def raw_point(p):
    """Viewer millimetres to BodyParts3D coordinates."""
    return (p[0] + ORIGIN[0], -p[2] + ORIGIN[1], p[1] + ORIGIN[2])


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_add(a, b, k=1.0):
    return (a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2])


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def v_len(a):
    return math.sqrt(v_dot(a, a))


def v_unit(a):
    k = v_len(a) or 1.0
    return (a[0] / k, a[1] / k, a[2] / k)


def v_dist(a, b):
    return v_len(v_sub(a, b))


def seg_seg(p1, q1, p2, q2):
    """Shortest distance between the segments p1-q1 and p2-q2."""
    d1, d2, r = v_sub(q1, p1), v_sub(q2, p2), v_sub(p1, p2)
    a, e, f = v_dot(d1, d1), v_dot(d2, d2), v_dot(d2, r)
    if a <= 1e-12 and e <= 1e-12:
        return v_len(r)
    if a <= 1e-12:
        s, t = 0.0, min(1.0, max(0.0, f / e))
    else:
        c = v_dot(d1, r)
        if e <= 1e-12:
            t, s = 0.0, min(1.0, max(0.0, -c / a))
        else:
            b = v_dot(d1, d2)
            den = a * e - b * b
            s = min(1.0, max(0.0, (b * f - c * e) / den)) if den > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t, s = 0.0, min(1.0, max(0.0, -c / a))
            elif t > 1.0:
                t, s = 1.0, min(1.0, max(0.0, (b - c) / a))
    return v_dist(v_add(p1, d1, s), v_add(p2, d2, t))


def closed_surface(verts, faces):
    """Number of edges that do not have exactly one face on each side (0 for a closed, consistently
    oriented surface). Vertices at the same position count as one."""
    first = {}
    remap = [first.setdefault(v, i) for i, v in enumerate(verts)]
    seen = {}
    for f in faces:
        a, b, c = remap[f[0]], remap[f[1]], remap[f[2]]
        if a == b or b == c or a == c:
            continue
        for e in ((a, b), (b, c), (c, a)):
            seen[e] = seen.get(e, 0) + 1
    return sum(1 for (a, b), n in seen.items() if n != 1 or seen.get((b, a), 0) != 1)


def ear_clip(pts):
    """Triangles (index triples, in the polygon's own turning direction) of a simple polygon
    given as counter-clockwise 2D points."""
    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    idx = list(range(len(pts)))
    out = []
    while len(idx) > 3:
        best, score = None, None
        for k in range(len(idx)):
            i, j, l = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i], pts[j], pts[l]
            area = turn(a, b, c)
            if area <= 1e-12:
                continue
            ok = True
            for m in idx:
                if m in (i, j, l):
                    continue
                p = pts[m]
                if turn(a, b, p) >= -1e-12 and turn(b, c, p) >= -1e-12 and turn(c, a, p) >= -1e-12:
                    ok = False
                    break
            if not ok:
                continue
            # prefer the roundest ear, so the first triangulation is not all slivers
            per = math.dist(a, b) + math.dist(b, c) + math.dist(c, a)
            q = area / (per * per)
            if score is None or q > score:
                best, score = k, q
        if best is None:
            raise ValueError('canal wall: outline could not be triangulated')
        out.append((idx[best - 1], idx[best], idx[(best + 1) % len(idx)]))
        del idx[best]
    out.append(tuple(idx))
    return out


def improve(pts, tris, fixed, longest, make):
    """Tidy a 2D triangulation in place: swap diagonals towards Delaunay, then halve every
    free edge longer than `longest`, then swap again. `fixed` holds the edges of the outline,
    which are left alone; make(point) is told about each new point."""
    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def key(a, b):
        return (a, b) if a < b else (b, a)

    edges = {}

    def link(t):
        a, b, c = tris[t]
        for e in (key(a, b), key(b, c), key(c, a)):
            edges.setdefault(e, set()).add(t)

    def unlink(t):
        a, b, c = tris[t]
        for e in (key(a, b), key(b, c), key(c, a)):
            edges[e].discard(t)

    def opposite(t, e):
        return next(v for v in tris[t] if v not in e)

    def oriented(t, e):
        """The edge e as triangle t runs along it."""
        a, b, c = tris[t]
        for u, w in ((a, b), (b, c), (c, a)):
            if key(u, w) == e:
                return u, w

    def in_circle(a, b, c, d):
        ax, ay = a[0] - d[0], a[1] - d[1]
        bx, by = b[0] - d[0], b[1] - d[1]
        cx, cy = c[0] - d[0], c[1] - d[1]
        return ((ax * ax + ay * ay) * (bx * cy - cx * by) - (bx * bx + by * by) * (ax * cy - cx * ay)
                + (cx * cx + cy * cy) * (ax * by - bx * ay))

    def swap_all():
        todo = [e for e in edges if e not in fixed]
        guard = 0
        while todo and guard < 200000:
            guard += 1
            e = todo.pop()
            ts = edges.get(e)
            if not ts or len(ts) != 2 or e in fixed:
                continue
            t1, t2 = tuple(ts)
            a, b = oriented(t1, e)
            c, d = opposite(t1, e), opposite(t2, e)
            if in_circle(pts[a], pts[b], pts[c], pts[d]) <= 1e-9:
                continue
            if turn(pts[c], pts[a], pts[d]) <= 1e-9 or turn(pts[d], pts[b], pts[c]) <= 1e-9:
                continue
            unlink(t1)
            unlink(t2)
            del edges[e]
            tris[t1], tris[t2] = (a, d, c), (d, b, c)
            link(t1)
            link(t2)
            todo += [key(a, d), key(d, b), key(b, c), key(c, a)]

    for t in range(len(tris)):
        link(t)
    swap_all()
    heap = [(-math.dist(pts[a], pts[b]), a, b) for (a, b) in edges if (a, b) not in fixed]
    heapq.heapify(heap)
    while heap:
        neg, a, b = heapq.heappop(heap)
        e = key(a, b)
        ts = edges.get(e)
        if -neg <= longest or not ts or len(ts) != 2:
            continue
        m = len(pts)
        pts.append(((pts[a][0] + pts[b][0]) / 2, (pts[a][1] + pts[b][1]) / 2))
        make(pts[m])
        for t in tuple(ts):
            u, w = oriented(t, e)
            c = opposite(t, e)
            unlink(t)
            tris[t] = (u, m, c)
            tris.append((m, w, c))
            link(t)
            link(len(tris) - 1)
            heapq.heappush(heap, (-math.dist(pts[m], pts[c]), m, c))
        del edges[e]
        heapq.heappush(heap, (-math.dist(pts[a], pts[m]), a, m))
        heapq.heappush(heap, (-math.dist(pts[m], pts[b]), m, b))
    swap_all()


def drill(verts, faces, a, b, radius, grain=0.5, blind=False):
    """Bore a round hole through a closed mesh.

    Everything within `radius` of the straight line from a to b is taken out and the hole is
    lined with the wall of that cylinder, so the result is still one closed surface. Both a
    and b must lie out in the open, more than the radius clear of the mesh, with the mesh
    crossing the cylinder twice: once going in and once coming out.

    With blind=True the hole stops at b instead, which must lie inside the mesh with the
    whole end of the cylinder buried: the mesh crosses the cylinder once, and the hole is
    closed there with a shallow cone (the internal acoustic canal, tools/facial.py).

    The surface is first divided finer where the cylinder meets it (edges of `grain` mm), then
    cut exactly along the cylinder. The wall is flattened to a plane (angle round the axis
    against distance along it), triangulated there between the two cut outlines, and rolled
    back up. Returns (verts, faces, summary).
    """
    axis = v_unit(v_sub(b, a))
    length = v_dist(a, b)
    side = v_unit(v_cross(axis, (0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (1.0, 0.0, 0.0)))
    up = v_cross(axis, side)

    def polar(p):
        w = v_sub(p, a)
        x, y = v_dot(w, side), v_dot(w, up)
        return v_dot(w, axis), x, y

    def on_wall(theta, t):
        c, s = math.cos(theta) * radius, math.sin(theta) * radius
        return (a[0] + axis[0] * t + side[0] * c + up[0] * s,
                a[1] + axis[1] * t + side[1] * c + up[1] * s,
                a[2] + axis[2] * t + side[2] * c + up[2] * s)

    # Work on welded vertices: the source meshes have duplicated seams.
    pts = list(verts)
    first = {}
    weld = [first.setdefault(v, i) for i, v in enumerate(pts)]
    reach = radius + 2 * grain
    lo = [min(a[k], b[k]) - reach for k in range(3)]
    hi = [max(a[k], b[k]) + reach for k in range(3)]
    far, tri = [], {}
    for f in faces:
        w = (weld[f[0]], weld[f[1]], weld[f[2]])
        p = [pts[i] for i in w]
        if any(max(q[k] for q in p) < lo[k] or min(q[k] for q in p) > hi[k] for k in range(3)):
            far.append((f, w))
        elif len(set(w)) == 3:
            tri[len(tri)] = [w, f]          # welded corners, and the face as it came if untouched
    nxt = len(tri)

    def ekey(i, j):
        return (i, j) if i < j else (j, i)

    edges = {}
    for t, (w, _) in tri.items():
        for k in range(3):
            edges.setdefault(ekey(w[k], w[(k + 1) % 3]), set()).add(t)

    # 1. Divide edges that come near the wall of the cylinder until they are short.
    pol = {}

    def polar_of(i):
        if i not in pol:
            pol[i] = polar(pts[i])
        return pol[i]

    def deep(i):
        t, x, y = polar_of(i)
        return grain < t < length - grain and math.hypot(x, y) < radius - grain

    def wants_split(i, j):
        if v_dist(pts[i], pts[j]) <= grain or (deep(i) and deep(j)):
            return False
        return seg_seg(pts[i], pts[j], a, b) < radius + 0.6 * grain

    heap = [(-v_dist(pts[i], pts[j]), i, j) for (i, j) in edges if wants_split(i, j)]
    heapq.heapify(heap)
    splits = 0
    while heap:
        _, i, j = heapq.heappop(heap)
        e = ekey(i, j)
        if e not in edges or not edges[e]:
            continue
        m = len(pts)
        pts.append(tuple((pts[i][k] + pts[j][k]) / 2 for k in range(3)))
        splits += 1
        fresh = [(i, m), (m, j)]
        for t in tuple(edges[e]):
            w = tri[t][0]
            k = next(k for k in range(3) if ekey(w[k], w[(k + 1) % 3]) == e)
            u, v, c = w[k], w[(k + 1) % 3], w[(k + 2) % 3]
            for x in range(3):
                edges[ekey(w[x], w[(x + 1) % 3])].discard(t)
            del tri[t]
            for new in ((u, m, c), (m, v, c)):
                tri[nxt] = [new, None]
                for x in range(3):
                    edges.setdefault(ekey(new[x], new[(x + 1) % 3]), set()).add(nxt)
                nxt += 1
            fresh.append((m, c))
        del edges[e]
        for u, v in fresh:
            if wants_split(u, v):
                heapq.heappush(heap, (-v_dist(pts[u], pts[v]), u, v))

    # 2. A vertex that sits on the wall itself is moved just outside it, so every cut is clean.
    eps = 0.02
    moved = set()
    used = {i for w, _ in tri.values() for i in w}
    for i in used:
        t, x, y = polar_of(i)
        rho = math.hypot(x, y)
        if -grain < t < length + grain and abs(rho - radius) < eps:
            k = (radius + eps) / rho - 1.0
            pts[i] = v_add(pts[i], v_add(v_add((0, 0, 0), side, x), up, y), k)
            pol[i] = polar(pts[i])
            moved.add(i)

    def inside(i):
        t, x, y = polar_of(i)
        return 0.0 < t < length and x * x + y * y < radius * radius

    # The ends of the cylinder must be out in the open.
    for (i, j) in edges:
        if not edges[(i, j)]:
            continue
        (ti, xi, yi), (tj, xj, yj) = polar_of(i), polar_of(j)
        for end in (0.0, length):
            if (ti - end) * (tj - end) < 0:
                s = (end - ti) / (tj - ti)
                if math.hypot(xi + s * (xj - xi), yi + s * (yj - yi)) < radius:
                    raise ValueError('canal: the %s end of the line is not clear of the bone'
                                     % ('first' if end == 0.0 else 'second'))

    # 3. Cut along the wall, keeping what is outside.
    cuts = {}

    def cut(i, j):
        """New vertex where the edge from i (inside) to j (outside) meets the wall."""
        if (i, j) not in cuts:
            (ti, xi, yi), (tj, xj, yj) = polar_of(i), polar_of(j)
            dx, dy = xj - xi, yj - yi
            qa, qb, qc = dx * dx + dy * dy, 2 * (xi * dx + yi * dy), xi * xi + yi * yi - radius * radius
            s = (-qb + math.sqrt(max(0.0, qb * qb - 4 * qa * qc))) / (2 * qa)
            s = min(1.0, max(0.0, s))
            t = ti + s * (tj - ti)
            theta = math.atan2(yi + s * dy, xi + s * dx)
            cuts[(i, j)] = len(pts)
            pol[len(pts)] = (t, math.cos(theta) * radius, math.sin(theta) * radius)
            pts.append(on_wall(theta, t))
        return cuts[(i, j)]

    kept, after = [], {}          # after[v] = the next cut vertex round the hole, as the wall runs
    removed = 0
    for t in sorted(tri):
        w, orig = tri[t]
        ins = [inside(i) for i in w]
        n = sum(ins)
        if n == 0:
            kept.append(orig if orig is not None and not (moved & set(w)) else w)
        elif n == 3:
            removed += 1
        elif n == 1:
            k = ins.index(True)
            v0, v1, v2 = w[k], w[(k + 1) % 3], w[(k + 2) % 3]
            c1, c2 = cut(v0, v1), cut(v0, v2)
            if v_dist(pts[c1], pts[v2]) <= v_dist(pts[v1], pts[c2]):
                kept += [(c1, v1, v2), (c1, v2, c2)]
            else:
                kept += [(c1, v1, c2), (v1, v2, c2)]
            after[c1] = c2
        else:
            k = ins.index(False)
            v0, v1, v2 = w[k], w[(k + 1) % 3], w[(k + 2) % 3]
            c1, c2 = cut(v1, v0), cut(v2, v0)
            kept.append((v0, c1, c2))
            after[c2] = c1
    if not after:
        raise ValueError('canal: the line does not pass through the bone')

    # 4. The cut outlines, flattened: angle round the axis (unwound) against distance along it.
    def angle(i):
        _, x, y = pol[i]
        return math.atan2(y, x)

    def wrap(d):
        return (d + math.pi) % (2 * math.pi) - math.pi

    loops, left = [], set(after)
    while left:
        start = cur = min(left)
        ring = []
        while cur in left:
            left.discard(cur)
            ring.append(cur)
            cur = after.get(cur)
        if cur != start:
            raise ValueError('canal: a cut outline does not close')
        turn = sum(wrap(angle(ring[(k + 1) % len(ring)]) - angle(ring[k])) for k in range(len(ring)))
        loops.append((int(round(turn / (2 * math.pi))), ring))
    windings = sorted(n for n, _ in loops)
    if windings != [-1, 1] and not (blind and windings in ([-1], [1])):
        raise ValueError('canal: expected one way in%s, found outlines winding %s'
                         % ('' if blind else ' and one way out', windings))
    if blind:
        # The far end is buried: stand in a ring round the end of the cylinder, running the
        # other way round from the way in, for the wall to end on.
        n_in, ring_in = loops[0]
        end_ring = []
        steps = max(12, int(2 * math.pi * radius / grain))
        for k in range(steps):
            theta = -n_in * 2 * math.pi * k / steps
            pol[len(pts)] = (length, math.cos(theta) * radius, math.sin(theta) * radius)
            end_ring.append(len(pts))
            pts.append(on_wall(theta, length))
        ring_a, ring_b = (ring_in, end_ring) if n_in == 1 else (end_ring, ring_in)
    else:
        ring_a = next(r for n, r in loops if n == 1)
        ring_b = next(r for n, r in loops if n == -1)

    # Join the two outlines where they come closest, and walk: round one, across, back round
    # the other, and across again. Unrolled, that is one simple polygon.
    # Lengths along the axis count for less: a long triangle lying along the cylinder still
    # hugs it, one lying across it does not.
    squash = 0.3

    def gap(i, j):
        return math.hypot(radius * wrap(angle(j) - angle(i)), pol[j][0] - pol[i][0])

    def crosses(p, q, r, s):
        def turn(u, v, w):
            return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
        return turn(p, q, r) * turn(p, q, s) < 0 and turn(r, s, p) * turn(r, s, q) < 0

    def outline(i0, j0):
        ia, jb = ring_a.index(i0), ring_b.index(j0)
        poly, th = [], angle(i0)
        order = ring_a[ia:] + ring_a[:ia]
        for k, i in enumerate(order):
            if k:
                th += wrap(angle(i) - angle(order[k - 1]))
            poly.append((i, th))
        th += wrap(angle(i0) - angle(order[-1]))
        poly.append((i0, th))
        delta, steps = wrap(angle(j0) - angle(i0)), max(1, int(gap(i0, j0) / grain))
        bridge = []
        for k in range(1, steps):
            f = k / steps
            bridge.append((len(pts), f))
            pol[len(pts)] = None
            pts.append(on_wall(angle(i0) + f * delta, pol[i0][0] + f * (pol[j0][0] - pol[i0][0])))
        flat_t = {i: pol[i0][0] + f * (pol[j0][0] - pol[i0][0]) for i, f in bridge}
        poly += [(i, th + f * delta) for i, f in bridge]
        th += delta
        order = ring_b[jb:] + ring_b[:jb]
        for k, i in enumerate(order):
            if k:
                th += wrap(angle(i) - angle(order[k - 1]))
            poly.append((i, th))
        th += wrap(angle(j0) - angle(order[-1]))
        poly.append((j0, th))
        poly += [(i, th - (1 - f) * delta) for i, f in reversed(bridge)]
        flat = [(radius * th, squash * (flat_t[i] if i in flat_t else pol[i][0])) for i, th in poly]
        return [i for i, _ in poly], flat

    pairs = sorted((gap(i, j), i, j) for i in ring_a for j in ring_b)
    mark = len(pts)
    for _, i0, j0 in pairs[:50]:
        del pts[mark:]
        ids, flat = outline(i0, j0)
        n = len(flat)
        seg = [(flat[k], flat[(k + 1) % n]) for k in range(n)]
        if not any(crosses(seg[x][0], seg[x][1], seg[y][0], seg[y][1])
                   for x in range(n) for y in range(x + 2, n) if (x, y) != (0, n - 1)):
            break
    else:
        raise ValueError('canal: the two cut outlines could not be joined')
    area = sum(flat[k][0] * flat[(k + 1) % n][1] - flat[(k + 1) % n][0] * flat[k][1] for k in range(n))
    mirror = -1.0 if area < 0 else 1.0
    flat = [(mirror * x, y) for x, y in flat]
    wall = ear_clip(flat)
    fixed = {ekey(k, (k + 1) % n) for k in range(n)}

    def make(p):
        ids.append(len(pts))
        pts.append(on_wall(mirror * p[0] / radius, p[1] / squash))

    improve(flat, wall, fixed, 2.4 * grain, make)
    # The wall gets its own copies of the vertices round each opening, so the viewer shades
    # the rim as an edge instead of rounding it over.
    twin = {}
    for i in ring_a + ring_b:
        twin[i] = len(pts)
        pts.append(pts[i])
    ids = [twin.get(i, i) for i in ids]
    kept += [(ids[i], ids[j], ids[k]) for i, j, k in wall]
    if blind:
        # Close the far end: a fan from the wall's own copies of the end ring to a point a
        # little further on, each triangle running against the wall triangle it shares an edge with.
        rim = [twin[i] for i in end_ring]
        walled = {(f[x], f[(x + 1) % 3]) for f in kept[-len(wall):] for x in range(3)}
        tip = len(pts)
        pts.append(v_add(a, axis, length + 0.35 * radius))
        for k in range(len(rim)):
            p, q = rim[k], rim[(k + 1) % len(rim)]
            kept.append((q, p, tip) if (p, q) in walled else (p, q, tip))

    # 5. Drop vertices nothing uses any more.
    out_f = [f for f, _ in far] + kept
    new_id, out_v = {}, []
    for f in out_f:
        for i in f:
            if i not in new_id:
                new_id[i] = len(out_v)
                out_v.append(pts[i])
    out_f = [(new_id[i], new_id[j], new_id[k]) for i, j, k in out_f]
    summary = dict(splits=splits, removed=removed, outline=(len(ring_a), len(ring_b)), wall=len(wall),
                   span=(min(pol[i][0] for i in ring_a + ring_b), max(pol[i][0] for i in ring_a + ring_b)))
    return out_v, out_f, summary


def smooth_path(points, start_dir, end_dir, step):
    """Points every `step` mm along a smooth curve through `points` (a Catmull-Rom spline),
    leaving the first in the direction start_dir and reaching the last along end_dir."""
    ghost0 = v_add(points[0], start_dir, -v_dist(points[0], points[1]))
    ghost1 = v_add(points[-1], end_dir, v_dist(points[-1], points[-2]))
    p = [ghost0] + list(points) + [ghost1]
    fine = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        n = max(4, int(v_dist(p1, p2) / step * 8))
        for k in range(n):
            u = k / n
            fine.append(tuple(0.5 * (2 * p1[c] + (p2[c] - p0[c]) * u
                                     + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * u * u
                                     + (3 * p1[c] - p0[c] - 3 * p2[c] + p3[c]) * u ** 3) for c in range(3)))
    fine.append(points[-1])
    total = sum(v_dist(fine[i], fine[i + 1]) for i in range(len(fine) - 1))
    n = max(2, int(round(total / step)))
    out, want, run = [fine[0]], total / n, 0.0
    for i in range(len(fine) - 1):
        d = v_dist(fine[i], fine[i + 1])
        while run + d >= want * len(out) and len(out) < n:
            out.append(v_add(fine[i], v_sub(fine[i + 1], fine[i]), (want * len(out) - run) / d))
        run += d
    out.append(fine[-1])
    return out


def band(pts, ring1, ring2):
    """Triangles joining two rings of vertices that run the same way round, like a zip: they
    follow ring1 forwards and ring2 backwards."""
    n1, n2 = len(ring1), len(ring2)
    start = min(range(n2), key=lambda j: v_dist(pts[ring1[0]], pts[ring2[j]]))
    ring2 = ring2[start:] + ring2[:start]
    out, i, j = [], 0, 0
    while i < n1 or j < n2:
        a, b = ring1[i % n1], ring2[j % n2]
        a2, b2 = ring1[(i + 1) % n1], ring2[(j + 1) % n2]
        # step along whichever ring is behind, measured as a fraction of the way round
        if j >= n2 or (i < n1 and (i + 1) * n2 <= (j + 1) * n1):
            out.append((a, a2, b))
            i += 1
        else:
            out.append((a, b2, b))
            j += 1
    return out


def ring_turn(pts, ring, along):
    """+1 if the ring of vertices turns counter-clockwise about the direction `along`, else -1."""
    c = tuple(sum(pts[i][k] for i in ring) / len(ring) for k in range(3))
    area = (0.0, 0.0, 0.0)
    for k in range(len(ring)):
        area = v_add(area, v_cross(v_sub(pts[ring[k]], c), v_sub(pts[ring[(k + 1) % len(ring)]], c)))
    return 1 if v_dot(area, along) > 0 else -1


def reroute_hypoglossal(verts, faces, plan):
    """Take a hypoglossal nerve off its course through the jugular foramen and lead it through
    the hypoglossal canal. Returns (verts, faces, summary), in BodyParts3D coordinates.

    The nerve is cut twice: where its rootlets have gathered into a trunk beside the medulla,
    and below the skull base. The rootlets and everything below the second cut are kept, and
    the stretch between, which ran over the bone into the jugular foramen, is dropped. The
    rootlets are leaned over (each point by an amount that grows from nothing at the medulla
    to the full shift at the cut) so that they gather at the canal's inner opening instead of
    above it. A tube of the trunk's own thickness then follows plan['path'] from one cut to
    the other, sewn to both, so the nerve is still one closed surface.
    """
    rims = []
    (low_v, low_f), (high_v, high_f), bad = split_plane(verts, faces, 2, plan['join_y'] + ORIGIN[2], rims)
    if bad or len(rims) != 1:
        raise ValueError('hypoglossal: expected one clean cut below the skull base')
    low_rim = rims[0][0]
    rims = []
    lateral, medial, bad = split_plane(high_v, high_f, 0, plan['cut_x'], rims)
    k = 1
    if plan['cut_x'] > 0:
        lateral, medial, k = medial, lateral, 0
    if bad or len(rims) != 1:
        raise ValueError('hypoglossal: expected one clean cut through the trunk beside the medulla')
    root_v, root_f = list(medial[0]), medial[1]
    root_rim = rims[0][k]
    path = [raw_point(p) for p in plan['path']]

    def centre(pts, ring):
        return tuple(sum(pts[i][c] for i in ring) / len(ring) for c in range(3))

    def girth(pts, ring):
        c = centre(pts, ring)
        return sum(v_dist(pts[i], c) for i in ring) / len(ring)

    # Lean the rootlets over.
    shift = v_sub(path[0], centre(root_v, root_rim))
    span = plan['cut_x'] - plan['root_x']
    for i, p in enumerate(root_v):
        w = min(1.0, max(0.0, (p[0] - plan['root_x']) / span)) ** plan.get('ease', 1.0)
        root_v[i] = v_add(p, shift, w)

    # The new course, ending along the old nerve's own direction.
    end = centre(low_v, low_rim)
    near = [p for p in low_v if 1.0 < end[2] - p[2] < 4.0]
    end_dir = v_unit(v_sub(tuple(sum(p[c] for p in near) / len(near) for c in range(3)), end))
    line = smooth_path(path + [end], v_unit(v_sub(path[1], path[0])), end_dir, NERVE_STEP)
    r0, r1 = girth(root_v, root_rim), girth(low_v, low_rim)

    out_v = root_v + low_v
    out_f = list(root_f) + [(a + len(root_v), b + len(root_v), c + len(root_v)) for a, b, c in low_f]
    low_ring = [i + len(root_v) for i in low_rim]
    tangent = v_unit(v_sub(line[1], line[0]))
    turn = ring_turn(out_v, root_rim, tangent)
    if ring_turn(out_v, low_ring[::-1], end_dir) != turn:
        raise ValueError('hypoglossal: the two cut ends face the same way')
    e1 = v_unit(v_cross(tangent, (0.0, 0.0, 1.0)))
    rings, run = [root_rim], 0.0
    for i in range(1, len(line) - 1):
        run += v_dist(line[i - 1], line[i])
        tangent = v_unit(v_sub(line[i + 1], line[i - 1]))
        e1 = v_unit(v_sub(e1, tuple(tangent[c] * v_dot(e1, tangent) for c in range(3))))
        e2 = v_cross(tangent, e1)
        r = r1 + (r0 - r1) * max(0.0, 1.0 - run / 3.0) ** 2     # the gathered rootlets taper to the trunk
        ring = []
        for s in range(NERVE_SIDES):
            a = 2 * math.pi * s / NERVE_SIDES
            ring.append(len(out_v))
            out_v.append(v_add(v_add(line[i], e1, r * math.cos(a)), e2, turn * r * math.sin(a)))
        rings.append(ring)
    rings.append(low_ring[::-1])
    for i in range(len(rings) - 1):
        out_f += band(out_v, rings[i], rings[i + 1])
    return out_v, out_f, dict(shift=v_len(shift), length=run, rings=len(rings) - 2, girth=(r0, r1),
                              open=closed_surface(out_v, out_f))


def read_obj(path):
    name, verts, faces = None, [], []
    with open(path, errors='replace') as f:
        for line in f:
            if line.startswith('v '):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith('f '):
                idx = [int(tok.split('/')[0]) - 1 for tok in line.split()[1:]]
                for k in range(1, len(idx) - 1):  # fan-triangulate
                    faces.append((idx[0], idx[k], idx[k + 1]))
            elif line.startswith('#') and name is None:
                m = re.match(r'#\s*English name\s*:\s*(.+)', line)
                if m:
                    name = m.group(1).strip()
    return name, verts, faces


def bbox(verts):
    xs, ys, zs = zip(*verts)
    return [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)]


CELL = 1.0  # mm


def cells_of(verts):
    return {(int(x // CELL), int(y // CELL), int(z // CELL)) for (x, y, z) in verts}


def dilate(cells):
    out = set()
    for (i, j, k) in cells:
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                for c in (-1, 0, 1):
                    out.add((i + a, j + b, k + c))
    return out


def side_name(name, side):
    """Name for one side of a mirrored pair."""
    other = 'left' if side == 'L' else 'right'
    out = re.sub(r'\bright\b', other, name)
    out = re.sub(r'\bRight\b', other.capitalize(), out)
    if out == name and side == 'R' and not re.search(r'\bright\b', name, re.I):
        return 'Right ' + name[0].lower() + name[1:]
    if out == name and side == 'L':
        return 'Left ' + name[0].lower() + name[1:]
    return out


def collect(raw):
    """Every part of the atlas, read from the .obj files in raw, in BodyParts3D coordinates."""
    ids = sorted(f[:-4] for f in os.listdir(raw) if f.endswith('.obj'))
    parts = []
    kept = {'artery': [], 'vein': []}  # (name, dilated cell set) of vessels already kept

    def fj_num(i):
        return int(re.sub(r'\D', '', i))

    # Older generation first so its more specific names win when two meshes coincide.
    for fj in sorted(ids, key=fj_num):
        if fj.endswith('M') or fj in DROP:
            continue
        name, verts, faces = read_obj(os.path.join(raw, fj + '.obj'))
        if not verts or not faces:
            continue
        name = RENAME.get(name, name)
        name = RENAME_BY_ID.get(fj, name)
        bb = bbox(verts)
        cx = (bb[0] + bb[3]) / 2
        if fj in BONES:
            kind, group, mirror = 'bone', BONES[fj], False
            for a, b in CANALS.get(fj, ()):
                verts, faces, did = drill(verts, faces, raw_point(a), raw_point(b), CANAL_RADIUS)
                print('  canal %-8s %s: %.1f mm long, %d wall triangles%s'
                      % (fj, name, did['span'][1] - did['span'][0], did['wall'],
                         ', NOT CLOSED' if closed_surface(verts, faces) else ''))
            for a, b, r in facial.CANALS.get(fj, ()):
                verts, faces, did = drill(verts, faces, raw_point(a), raw_point(b), r, blind=True)
                print('  blind %-8s %s: %.1f mm of wall, %d wall triangles%s'
                      % (fj, name, did['span'][1] - did['span'][0], did['wall'],
                         ', NOT CLOSED' if closed_surface(verts, faces) else ''))
            hollow = labyrinth.shell(fj)
            if hollow:  # the labyrinth's wall, as an inner surface: the bone is hollow there
                base = len(verts)
                verts = verts + hollow[0]
                faces = faces + [(a + base, b + base, c + base) for a, b, c in hollow[1]]
                print('  inner %-8s %s: the labyrinth, %d triangles%s'
                      % (fj, name, len(hollow[1]), ', NOT CLOSED' if closed_surface(verts, faces) else ''))
        elif name.lower().endswith('tooth'):
            kind, group, mirror = 'bone', 'Teeth', False
        elif re.search(r'\b(bone|vertebra|maxilla|mandible|atlas|axis|ethmoid|vomer|concha)$', name, re.I):
            continue  # the other skeleton generation
        else:
            kind, group = classify_vessel(name)
            if cx > 1.5:
                continue  # left-only; produced by mirroring instead
            # The dataset holds two generations of the same vessels. Skip a mesh that
            # mostly retraces vessels already kept.
            mine = cells_of(verts)
            covered, by = 0.0, ''
            for other_name, other in kept[kind]:
                c = len(mine & other) / len(mine)
                if c > covered:
                    covered, by = c, other_name
            if covered > 0.8:
                print('  skip %-8s %3d%% inside %-45.45s %s' % (fj, covered * 100, by, name))
                continue
            if covered > 0.35:
                print('  keep %-8s %3d%% inside %-45.45s %s' % (fj, covered * 100, by, name))
            kept[kind].append((name, dilate(mine)))
            mirror = cx < -1.5 and fj not in MERGE_MIRROR
            if fj in NECK:
                group = 'Neck arteries'
            if fj in SPLIT:
                z0, low_name, high_name = SPLIT[fj]
                (lv, lf), (hv, hf), bad = split_plane(verts, faces, 2, z0)
                print('  split %s at z=%g: %d + %d triangles%s' % (fj, z0, len(lf), len(hf), ', UNCAPPED' if bad else ''))
                major = is_major(kind, name, fj)
                parts.append(dict(fj=fj + '-neck', name=low_name, kind=kind, group='Neck arteries',
                                  mirror=mirror, major=major, verts=lv, faces=lf))
                parts.append(dict(fj=fj + '-head', name=high_name, kind=kind, group=group,
                                  mirror=mirror, major=major, verts=hv, faces=hf))
                continue
            if fj not in NECK and fj not in MERGE_MIRROR and group not in NECK_GROUP.values():
                head, neck, bad = split_neck(verts, faces)
                if neck:
                    major = is_major(kind, name, fj)
                    if head is None:
                        print('  neck  %-8s %s' % (fj, name))
                        group = NECK_GROUP[kind]
                    else:
                        print('  neck  %-8s %s: cut, %d + %d triangles%s'
                              % (fj, name, len(head[1]), len(neck[1]), ', UNCAPPED' if bad else ''))
                        parts.append(dict(fj=fj + '-neck', name=name + ', neck part', kind=kind,
                                          group=NECK_GROUP[kind], mirror=mirror, major=major,
                                          verts=neck[0], faces=neck[1]))
                        verts, faces = head
            if fj in MERGE_MIRROR:  # midline structure modelled on one side only
                nv = len(verts)
                verts = verts + [(-x, y, z) for (x, y, z) in verts]
                faces = faces + [(a + nv, c + nv, b + nv) for (a, b, c) in faces]
        parts.append(dict(fj=fj, name=name, kind=kind, group=group, mirror=mirror,
                          major=kind != 'bone' and is_major(kind, name, fj),
                          verts=verts, faces=faces))

    parts += cns_parts(raw)
    parts += labyrinth.parts()
    tuck_under_dura(parts)
    return parts


def write(parts, out):
    """Pack the parts into out/atlas.bin and out/atlas.json."""
    parts.sort(key=lambda p: (GROUP_ORDER.index(p['group']), p['name']))
    blob = bytearray()
    meta = []
    for p in parts:
        ox, oy, oz = ORIGIN
        flat = []
        for (x, y, z) in p['verts']:
            flat += [x - ox, z - oz, -(y - oy)]
        assert len(p['verts']) < 65536
        while len(blob) % 4:
            blob.append(0)
        voff = len(blob)
        blob += struct.pack('<%df' % len(flat), *flat)
        ioff = len(blob)
        tri = [i for f in p['faces'] for i in f]
        blob += struct.pack('<%dH' % len(tri), *tri)
        name = p['name']
        entry = dict(id=p['fj'], kind=p['kind'], group=p['group'],
                     vOff=voff, vCount=len(p['verts']), iOff=ioff, iCount=len(tri))
        if p['major']:
            entry['major'] = 1
        if p['kind'] in ('artery', 'vein', 'nerve') and (not p['major'] or OCULOMOTOR_BRANCH.search(name)):
            entry['zone'] = zone(name, p['group'])   # small ones, and the branches among the large
        if p.get('tissue'):
            entry['tissue'] = p['tissue']
        if p['mirror']:
            entry['name'] = side_name(name, 'R')
            entry['mirrorName'] = side_name(name, 'L')
        else:
            entry['name'] = name
        meta.append(entry)

    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'atlas.bin'), 'wb') as f:
        f.write(blob)
    with open(os.path.join(out, 'atlas.json'), 'w') as f:
        json.dump(dict(units='mm', groups=GROUP_ORDER, defaultOff=sorted(DEFAULT_OFF),
                       source='BodyParts3D 4.3, (c) The Database Center for Life Science, CC BY-SA 2.1 Japan; '
                              'inner ear: Wuerzburg inner ear CT dataset (doi:10.5281/zenodo.8277159) and OpenEar '
                              '(doi:10.5281/zenodo.1473724), CC BY 4.0; brain fitted to MRI from OpenNeuro (ds000224, ds002872, ds004835, ds004894), CC0',
                       parts=meta), f, separators=(',', ':'))

    print('%d parts, %.1f MB' % (len(meta), len(blob) / 1e6))
    for g in GROUP_ORDER:
        ps = [m for m in meta if m['group'] == g]
        print('\n== %s (%d, %d tris)' % (g, len(ps), sum(m['iCount'] for m in ps) // 3))
        for m in ps:
            print('   %s %s%s%s' % (m['id'], m['name'], '  [+mirror]' if 'mirrorName' in m else '',
                                    '  [MAJOR]' if m.get('major') else ''))


def main():
    write(collect(sys.argv[1]), sys.argv[2])


if __name__ == '__main__':
    main()
