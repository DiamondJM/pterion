#!/usr/bin/env python3
"""A blind visual review of the finished attempts, as a check on the evaluator's numbers.

    python3 arena/blind.py prepare DIR     copy every attempt's closing pictures to DIR/<code>/,
                                           under random codes; the key is kept apart, in arena/.cache/blind-key.json
    python3 arena/blind.py collect DIR     read DIR/ratings.json and write arena/review.json

The reviewer is given DIR (never the key) and returns ratings.json:
    { "<code>": { "overall": 0-10, "verdict": "one sentence" }, ... }
so it cannot know which attempt came first or last, or what any of them scored.
"""
import json
import os
import random
import re
import shutil
import sys

ARENA = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(ARENA, 'runs')
CODES = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
KEY = os.path.join(ARENA, '.cache', 'blind-key.json')


def prepare(out):
    runs = sorted(n for n in os.listdir(RUNS) if re.fullmatch(r'\d+', n) and os.path.exists(os.path.join(RUNS, n, 'product.json')))
    codes = random.SystemRandom().sample(CODES, len(runs))
    os.makedirs(out, exist_ok=True)
    key = {}
    for code, n in zip(codes, runs):
        dest = os.path.join(out, code)
        os.makedirs(dest, exist_ok=True)
        for f in sorted(os.listdir(os.path.join(RUNS, n))):
            if f.startswith('view-') and f.endswith('.png'):
                shutil.copy(os.path.join(RUNS, n, f), os.path.join(dest, f))
        key[code] = int(n)
    os.makedirs(os.path.dirname(KEY), exist_ok=True)
    with open(KEY, 'w') as f:
        json.dump(key, f)
    print('prepared %d sets in %s: %s' % (len(runs), out, ' '.join(sorted(codes))))


def collect(out):
    with open(KEY) as f:
        key = json.load(f)
    with open(os.path.join(out, 'ratings.json')) as f:
        ratings = json.load(f)
    review = {str(key[c]): r for c, r in ratings.items() if c in key}
    with open(os.path.join(ARENA, 'review.json'), 'w') as f:
        json.dump(review, f, indent=1)
    for n in sorted(review, key=int):
        print('attempt %2s  %s/10  %s' % (n, review[n].get('overall'), review[n].get('verdict', '')))


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('prepare', 'collect'):
        raise SystemExit(__doc__)
    (prepare if sys.argv[1] == 'prepare' else collect)(sys.argv[2])
