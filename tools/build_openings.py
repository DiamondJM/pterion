#!/usr/bin/env python3
"""The pictures of each approach in the lobby: the bone as a real operation leaves it.

They used to be drawn by taking away every cell of the scoring zones, which left edges that look
ground away. Now each is the bone at the end of a run, a surgeon's own flap cut with the
craniotome, replayed from its recording on the score service:

    python3 tools/build_openings.py

writes data/compete/<operation>-opening.bin for each run in RUNS: the cells that were cut, in
the form a recording keeps one stroke (see encode in src/compete/film.js), so the page puts it
on the head with film.js's apply. The cut is smoothed a little first (SMOOTH), so that the bites
of the burr and single cells left standing do not show as a ragged edge; the shape stays the
surgeon's.

The temporal lobectomy's is not made here. data/compete/temporal-lobectomy-opening.json is the end of a session of
DiamondJM's in Training (2026-12-23), which is on no server, so that file is the only copy. It holds bone, dura, brain and
pia (`cut`, `dura`, `brain`, `pia`, each as encode() writes it, in base64), the vessels that were closed, and the names of
those taken off the display. It was cleaned by hand: edges smoothed, crumbs and one shred of brain taken away, a burr hole into
the orbit filled, the opening into the temporal horn closed with a wall of brain, which DiamondJM then trimmed, and the pia
of the base taken away.
"""

import base64, gzip, json, sys, urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCORES = 'https://pterion-scores.pterion.workers.dev'

# The run whose end is the picture, for each operation: DiamondJM's best of each, 2026-12-18.
RUNS = {
    'pterional': '4f49d55d-eba1-4306-98ba-b24ada91e176',
    'orbitozygomatic': 'aced7c7d-f60d-48b3-ba65-0a91fa0d0195',
    'far-lateral': '61184f5f-3d63-4cd1-a7a3-37273a9d1d8a',
}


def evidence(run_id):
    req = urllib.request.Request(f'{SCORES}/runs/{run_id}', headers={'Origin': 'https://pterion.online', 'User-Agent': 'pterion-build'})
    with urllib.request.urlopen(req) as res:
        body = json.load(res)
    return json.loads(gzip.decompress(base64.b64decode(body['evidence'])))


def replay(ev):
    nx, ny, nz = ev['film']['grid']['size']
    d = np.zeros(nx * ny * nz, np.uint8)
    for step in ev['film']['steps']:
        s = base64.b64decode(step.get('cut') or '')
        at = 0
        while at < len(s):
            i = int.from_bytes(s[at:at + 4], 'little')
            n = s[at + 4]
            d[i:i + n] = np.frombuffer(s[at + 5:at + 5 + n], np.uint8)
            at += 5 + n
    return d, (nx, ny, nz)


SMOOTH = 1.6  # cells (0.8 mm): spread of the Gaussian the cut is blurred with


def smooth(d, size, sigma=SMOOTH):
    """Blur how much of each cell is cut, within the box around the cut, and put it back."""
    nx, ny, nz = size
    v = d.reshape(nz, ny, nx)
    zs, ys, xs = np.nonzero(v)
    pad = int(3 * sigma) + 2
    z0, y0, x0 = max(zs.min() - pad, 1), max(ys.min() - pad, 1), max(xs.min() - pad, 1)
    z1, y1, x1 = min(zs.max() + pad, nz - 2), min(ys.max() + pad, ny - 2), min(xs.max() + pad, nx - 2)
    f = v[z0:z1 + 1, y0:y1 + 1, x0:x1 + 1].astype(np.float32) / 255
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    for axis in range(3):
        f = np.apply_along_axis(lambda line: np.convolve(line, k, mode='same'), axis, f)
    out = np.clip(np.round(f * 255), 0, 255).astype(np.uint8)
    out[out < 8] = 0  # a trace of a cut is no cut
    v[z0:z1 + 1, y0:y1 + 1, x0:x1 + 1] = out
    return v.reshape(-1)


def encode(d, size):
    """Every cut cell, as runs of at most 255 along x: index (4 bytes), count, values."""
    nx = size[0]
    cut = np.flatnonzero(d)
    out = bytearray()
    k = 0
    while k < len(cut):
        i = int(cut[k])
        n = 1
        while k + n < len(cut) and n < 255 and cut[k + n] == i + n and (i + n) % nx != 0:
            n += 1
        out += i.to_bytes(4, 'little') + bytes([n]) + d[i:i + n].tobytes()
        k += n
    return bytes(out)


def main():
    only = sys.argv[1:] or list(RUNS)
    for op in only:
        ev = evidence(RUNS[op])
        d, size = replay(ev)
        d[d == 254] = 255  # lifted or drilled, it is gone either way
        d = smooth(d, size)
        data = encode(d, size)
        path = ROOT / 'data' / 'compete' / f'{op}-opening.bin'
        path.write_bytes(data)
        print(f'{op}: {int((d > 127).sum())} cells cut, {len(data)} bytes -> {path.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
