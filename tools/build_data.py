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
import json
import os
import re
import struct
import sys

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
DEFAULT_OFF = {'Cortical veins', 'Face, scalp and orbit veins', 'Cervical spine',
               'Neck arteries', 'Jugular and neck veins',
               'Hypothalamic nuclei', 'Spinal cord', 'Cranial nerves in the neck'}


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


def is_major(kind, name):
    return bool((MAJOR_ARTERY if kind == 'artery' else MAJOR_VEIN).search(name))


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


def split_plane(verts, faces, axis, d):
    """Cut a mesh with the plane verts[axis] = d. Returns (below, above, open_chains);
    below and above are (verts, faces), each closed with a flat cap so cross-section
    fills still work. open_chains counts cut outlines that could not be capped."""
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
                 r'stylomastoid|auricular|ascending pharyngeal|(?<!lateral )(?<!medial )occipital artery', n):
        return 'artery', 'External carotid artery'
    if re.search(r'lateral occipital|medial occipital|calcarine|splenial|thalamo|'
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
# I and II) and the three divisions of the trigeminal. Everything else is a branch.
MAJOR_NERVE = re.compile(
    r'^(left|right) (olfactory tract|optic nerve|optic tract|half of optic chiasm|oculomotor nerve|'
    r'trochlear nerve|trigeminal nerve|ophthalmic nerve|maxillary nerve|mandibular nerve|abducens nerve|'
    r'facial nerve|vestibulocochlear nerve|glossopharyngeal nerve|vagus nerve|accessory nerve|'
    r'hypoglossal nerve)$', re.I)
CNS_MIRROR = {'FJ7446'}   # right half of the tentorium
CNS_FLOOR_Z = 1380.0      # nothing is kept below this (the vagus runs on into the chest)
NECK_NERVES = {'CN IX Glossopharyngeal', 'CN X Vagus', 'CN XI Accessory', 'CN XII Hypoglossal'}

# (pattern, kind, group, tissue), first match wins. Tissue picks the viewer's material and
# cut colour: grey, white, nucleus, csf, plexus, dura, nerve.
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
    (r'hippocampus|amygdala', 'brain', 'Limbic lobe and insula', 'nucleus'),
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


def main():
    raw, out = sys.argv[1], sys.argv[2]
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
                major = is_major(kind, name)
                parts.append(dict(fj=fj + '-neck', name=low_name, kind=kind, group='Neck arteries',
                                  mirror=mirror, major=major, verts=lv, faces=lf))
                parts.append(dict(fj=fj + '-head', name=high_name, kind=kind, group=group,
                                  mirror=mirror, major=major, verts=hv, faces=hf))
                continue
            if fj not in NECK and fj not in MERGE_MIRROR and group not in NECK_GROUP.values():
                head, neck, bad = split_neck(verts, faces)
                if neck:
                    major = is_major(kind, name)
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
                          major=kind != 'bone' and is_major(kind, name),
                          verts=verts, faces=faces))

    parts += cns_parts(raw)
    tuck_under_dura(parts)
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
                       source='BodyParts3D 4.3, (c) The Database Center for Life Science, CC BY-SA 2.1 Japan',
                       parts=meta), f, separators=(',', ':'))

    print('%d parts, %.1f MB' % (len(meta), len(blob) / 1e6))
    for g in GROUP_ORDER:
        ps = [m for m in meta if m['group'] == g]
        print('\n== %s (%d, %d tris)' % (g, len(ps), sum(m['iCount'] for m in ps) // 3))
        for m in ps:
            print('   %s %s%s%s' % (m['id'], m['name'], '  [+mirror]' if 'mirrorName' in m else '',
                                    '  [MAJOR]' if m.get('major') else ''))


if __name__ == '__main__':
    main()
