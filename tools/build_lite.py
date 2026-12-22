"""Lighter meshes for phones: data/atlas-lite.bin and data/atlas-lite.json.

    python3 -I tools/build_lite.py path/to/simplify

after tools/build_data.py and the other steps that write data/atlas.bin (see tools/simplify.cpp
for building `simplify`). Each part gets a second index buffer into its own vertices, with the
fewest triangles that keep the surface within ERROR mm of the whole one (less for thin tubes,
so a vessel keeps its round section). Only phones draw from it; the tools, the grids and Compete
work from the whole meshes, so nothing they do or score changes. atlas-lite.json records the
atlas it was made from, and the page ignores it for any other.
"""
import json
import struct
import subprocess
import sys

ERROR = 0.2       # mm, the most a lighter surface may stray from the whole one
TUBE_SHARE = 0.25  # of a tube's radius (estimated as 2 x volume / area), when that is less


def tube_radius(pos, idx):
    vol = area = 0.0
    for t in range(0, len(idx), 3):
        a, b, c = idx[t] * 3, idx[t + 1] * 3, idx[t + 2] * 3
        ax, ay, az = pos[a], pos[a + 1], pos[a + 2]
        ux, uy, uz = pos[b] - ax, pos[b + 1] - ay, pos[b + 2] - az
        vx, vy, vz = pos[c] - ax, pos[c + 1] - ay, pos[c + 2] - az
        cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        area += 0.5 * (cx * cx + cy * cy + cz * cz) ** 0.5
        vol += (ax * cx + ay * cy + az * cz) / 6
    return 2 * abs(vol) / area if area else 0.0


def main():
    simp = sys.argv[1]
    meta = json.load(open('data/atlas.json'))
    buf = open('data/atlas.bin', 'rb').read()
    errors, blob = [], bytearray()
    for m in meta['parts']:
        pos = struct.unpack_from('<%df' % (m['vCount'] * 3), buf, m['vOff'])
        idx = struct.unpack_from('<%dH' % m['iCount'], buf, m['iOff'])
        err = min(ERROR, max(0.03, TUBE_SHARE * tube_radius(pos, idx)))
        errors.append(err)
        blob += struct.pack('<IIff', m['vCount'], m['iCount'], 0.0, err)
        blob += buf[m['vOff']:m['vOff'] + m['vCount'] * 12]
        blob += struct.pack('<%dI' % len(idx), *idx)
    out = subprocess.run([simp], input=bytes(blob), capture_output=True, check=True).stdout
    lite, parts, at, full, kept = bytearray(), [], 0, 0, 0
    for m, err in zip(meta['parts'], errors):
        n, _ = struct.unpack_from('<If', out, at)
        idx = struct.unpack_from('<%dI' % n, out, at + 8)
        at += 8 + 4 * n
        parts.append({'id': m['id'], 'vCount': m['vCount'], 'off': len(lite), 'count': n, 'error': round(err, 3)})
        lite += struct.pack('<%dH' % n, *idx)
        k = 2 if m.get('mirrorName') else 1
        full += m['iCount'] // 3 * k
        kept += n // 3 * k
    open('data/atlas-lite.bin', 'wb').write(lite)
    json.dump({'atlasBytes': len(buf), 'error': ERROR, 'triangles': kept, 'of': full, 'parts': parts},
              open('data/atlas-lite.json', 'w'), separators=(',', ':'))
    print(f'{kept} of {full} triangles ({kept / full:.0%}), {len(lite) / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
