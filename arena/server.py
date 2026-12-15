#!/usr/bin/env python3
"""The arena's web server.

    python3 arena/server.py            (from the Pterion folder; serves http://127.0.0.1:8138)

It serves the atlas as a surgical arena and does three things an ordinary static server does not:

* The viewer's own files (index.html, src/, vendor/, data/) are read once, when the server
  starts, and served from memory after that. Every attempt in a series therefore runs against
  the same build of the app, whatever is edited in the folder meanwhile, and an open page is
  never told that a newer version is ready.
* The page gets one extra script, arena/harness.js: the action interface, the video recorder
  and the product export. Nothing under src/ is changed.
* POST /arena/save?attempt=N&name=FILE writes the request body to arena/runs/NN/FILE. That is
  how a finished attempt (video, tool log, bone volume, pictures) leaves the browser.

Files under arena/ are read from disk on every request, so the harness and the report can be
edited while the server runs. It listens on the loopback address only.
"""
import hashlib
import json
import mimetypes
import os
import re
import subprocess
import sys
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARENA = os.path.join(ROOT, 'arena')
RUNS = os.path.join(ARENA, 'runs')
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8138
PINNED_DIRS = ('src', 'vendor', 'data')
INJECT = b'<script type="module" src="arena/harness.js"></script>\n</body>'
MAX_UPLOAD = 600 * 1024 * 1024
STARTED = time.time()

mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('video/webm', '.webm')
mimetypes.add_type('application/octet-stream', '.bin')


def pin():
    """Read the viewer's files into memory: { url path: (bytes, content type) }."""
    files = {}
    with open(os.path.join(ROOT, 'index.html'), 'rb') as f:
        page = f.read().replace(b'</body>', INJECT, 1)
    files['index.html'] = (page, 'text/html; charset=utf-8')
    for top in PINNED_DIRS:
        for folder, _, names in os.walk(os.path.join(ROOT, top)):
            for name in names:
                if name.startswith('.'):
                    continue
                full = os.path.join(folder, name)
                rel = os.path.relpath(full, ROOT).replace(os.sep, '/')
                with open(full, 'rb') as f:
                    files[rel] = (f.read(), mimetypes.guess_type(name)[0] or 'application/octet-stream')
    return files


def build_id(files):
    """What build of the app is pinned: the git commit, and a hash of the files actually served."""
    h = hashlib.sha256()
    for rel in sorted(files):
        if rel.startswith('data/'):
            continue
        h.update(rel.encode())
        h.update(files[rel][0])
    try:
        commit = subprocess.run(['git', '-C', ROOT, 'rev-parse', '--short', 'HEAD'],
                                capture_output=True, text=True, timeout=5).stdout.strip()
        dirty = bool(subprocess.run(['git', '-C', ROOT, 'status', '--porcelain', '--', 'index.html', 'src', 'vendor', 'data'],
                                    capture_output=True, text=True, timeout=5).stdout.strip())
    except Exception:
        commit, dirty = '', False
    return {'commit': commit, 'dirty': dirty, 'files': h.hexdigest()[:16],
            'pinned': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(STARTED))}


FILES = pin()
BUILD = build_id(FILES)
STAMP = formatdate(STARTED, usegmt=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        if self.command == 'POST' or (args and str(args[1]) not in ('200', '206', '304')):
            sys.stderr.write('%s %s\n' % (time.strftime('%H:%M:%S'), fmt % args))

    def send_bytes(self, body, ctype, status=200, extra=None, head=False):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def serve(self, head=False):
        path = urlparse(self.path).path.lstrip('/')
        if path == '':
            path = 'index.html'
        if path == 'arena/build':
            return self.send_bytes(json.dumps(BUILD).encode(), 'application/json', head=head)
        if path in FILES:
            body, ctype = FILES[path]
            return self.send_bytes(body, ctype, extra={'Last-Modified': STAMP}, head=head)
        if path.startswith('arena/'):
            full = os.path.normpath(os.path.join(ROOT, path))
            if full.startswith(ARENA + os.sep) and os.path.isfile(full):
                return self.send_file(full, head)
        self.send_bytes(b'Not found', 'text/plain', 404, head=head)

    def send_file(self, full, head):
        """A file from arena/, with byte ranges so a video can be played and searched."""
        size = os.path.getsize(full)
        ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        start, end, status = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)$', self.headers.get('Range', ''))
        if m and size:
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            if start > end or start >= size:
                return self.send_bytes(b'', ctype, 416, {'Content-Range': 'bytes */%d' % size}, head)
            status = 206
        length = end - start + 1 if size else 0
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(length))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Last-Modified', formatdate(os.path.getmtime(full), usegmt=True))
        if status == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, size))
        self.end_headers()
        if head or not length:
            return
        with open(full, 'rb') as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def do_GET(self):
        self.serve()

    def do_HEAD(self):
        self.serve(head=True)

    def do_POST(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        length = int(self.headers.get('Content-Length') or 0)
        attempt = (q.get('attempt') or [''])[0]
        name = (q.get('name') or [''])[0]
        ok = (url.path == '/arena/save' and re.fullmatch(r'[0-9]{1,3}|pilot[0-9]?', attempt)
              and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,60}', name) and 0 < length <= MAX_UPLOAD)
        if not ok:
            self.rfile.read(min(length, MAX_UPLOAD))
            return self.send_bytes(b'Refused', 'text/plain', 400)
        folder = os.path.join(RUNS, attempt.zfill(2) if attempt.isdigit() else attempt)
        os.makedirs(folder, exist_ok=True)
        tmp = os.path.join(folder, name + '.part')
        with open(tmp, 'wb') as f:
            left = length
            while left > 0:
                chunk = self.rfile.read(min(1 << 16, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            os.remove(tmp)
            return self.send_bytes(b'Incomplete', 'text/plain', 400)
        os.replace(tmp, os.path.join(folder, name))
        self.send_bytes(json.dumps({'saved': name, 'bytes': length}).encode(), 'application/json')


if __name__ == '__main__':
    os.makedirs(RUNS, exist_ok=True)
    httpd = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print('Arena on http://127.0.0.1:%d  (app build %s%s, %d files pinned)'
          % (PORT, BUILD['commit'], '+changes' if BUILD['dirty'] else '', len(FILES)), flush=True)
    httpd.serve_forever()
