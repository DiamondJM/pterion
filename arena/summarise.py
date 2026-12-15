#!/usr/bin/env python3
"""Collect every scored attempt into arena/results.json, which arena/report.html reads.

    python3 arena/summarise.py            (re-scores each run first, so the report is never stale)
"""
import json
import os
import re

import evaluate

ARENA = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(ARENA, 'runs')


def read(path, default=None):
    try:
        with open(path) as f:
            return json.load(f) if path.endswith('.json') else f.read()
    except OSError:
        return default


def main():
    review = read(os.path.join(ARENA, 'review.json'), {}) or {}
    attempts = []
    for name in sorted(os.listdir(RUNS)):
        folder = os.path.join(RUNS, name)
        if not re.fullmatch(r'\d+', name) or not os.path.exists(os.path.join(folder, 'product.json')):
            continue
        m, s, text = evaluate.evaluate(folder)
        product = read(os.path.join(folder, 'product.json'))
        attempts.append({
            'n': int(name), 'folder': 'runs/%s' % name,
            'score': s, 'measures': {k: v for k, v in m.items() if k != 'contacts'},
            'contacts': {k: {'strokes': v['strokes'], 'deepest_mm': v['deepest_mm']} for k, v in m['contacts'].items()},
            'feedback': text, 'comment': product.get('comment', ''),
            'seconds': product.get('seconds'), 'actions': len(product.get('actions', [])),
            'started': product.get('started'), 'build': product.get('build'), 'reloads': product.get('reloads', 0),
            'pictures': [p for p in product.get('pictures', []) if os.path.exists(os.path.join(folder, p))],
            'video': 'video.webm' if os.path.exists(os.path.join(folder, 'video.webm')) else None,
            'review': review.get(str(int(name))),
        })
    out = {
        'attempts': attempts,
        'notebook': read(os.path.join(ARENA, 'notebook.md'), ''),
        'findings': read(os.path.join(ARENA, 'findings.md'), ''),
        'points': evaluate.POINTS, 'caps': evaluate.CAPS, 'full': evaluate.FULL,
    }
    with open(os.path.join(ARENA, 'results.json'), 'w') as f:
        json.dump(out, f, indent=1)
    for a in attempts:
        s = a['score']
        print('attempt %2d  total %5.1f  bony %4.1f  safety %4.1f  %s' % (a['n'], s['total'], s['bony_work'], s['safety'],
              ('blind review %s' % a['review']['overall']) if a['review'] else ''))


if __name__ == '__main__':
    main()
