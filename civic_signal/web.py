"""Standalone HTTP application with bounded background research and cached reads."""
from __future__ import annotations

import json
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .analysis import overview
from .current import check_current
from .research import evidence, start, JOBS
from .source import NYC311Client
from .store import DEFAULT_DB, load_snapshot

STATIC_DIR = Path(__file__).resolve().parent / 'static'


def serve(host='127.0.0.1', port=8012, db=DEFAULT_DB):
    client = NYC311Client()
    cache = {}
    cache_lock = threading.Lock()
    key_locks = {}

    def cached(key, compute, ttl=1800):
        # Serialize upstream cache misses to avoid duplicating expensive public queries.
        with cache_lock:
            key_lock = key_locks.setdefault(key, threading.Lock())
        with key_lock:
            item = cache.get(key)
            if item and time.monotonic() - item[0] < ttl:
                return item[1]
            result = compute()
            cache[key] = (time.monotonic(), result)
            if len(cache) > 120:
                del cache[next(iter(cache))]
            return result

    def report(day):
        metadata, counts = load_snapshot(db)
        key = ('evidence', day.isoformat(), metadata['downloaded_at'])
        return cached(key, lambda: evidence(day, metadata, counts, client), 21600)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body, content_type, status=200):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'self'; frame-ancestors 'none'")
            self.end_headers()
            try:
                if self.command != 'HEAD':
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, value, status=200):
            self._send(json.dumps(value).encode(), 'application/json; charset=utf-8', status)

        def do_GET(self):
            parsed = urlsplit(self.path)
            try:
                if parsed.path == '/api/health':
                    return self._json({'status': 'ok', 'project': 'civic-signal'})
                if parsed.path == '/api/overview':
                    return self._json(overview(*load_snapshot(db)))
                if parsed.path == '/api/current':
                    metadata, counts = load_snapshot(db)
                    return self._json(cached(('current', metadata['downloaded_at']), lambda: check_current(metadata, counts, client, include_report=False)))
                if parsed.path in ('/api/evidence', '/api/investigate'):
                    day = date.fromisoformat(parse_qs(parsed.query).get('day', [''])[0])
                    return self._json(report(day))
                if parsed.path.startswith('/api/brief/'):
                    key = parsed.path.rsplit('/', 1)[-1]
                    return self._json(JOBS.get(key, {'status': 'missing'}), 200 if key in JOBS else 404)
                files = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'application/javascript'), '/style.css': ('style.css', 'text/css'), '/favicon.svg': ('favicon.svg', 'image/svg+xml')}
                if parsed.path in files:
                    filename, mime = files[parsed.path]
                    return self._send((STATIC_DIR / filename).read_bytes(), mime + '; charset=utf-8')
                self._json({'error': 'Not found'}, 404)
            except ValueError as exc:
                self._json({'error': str(exc)}, 400)
            except (RuntimeError, OSError):
                self._json({'error': 'The data source is temporarily unavailable. Please try again shortly.'}, 503)

        do_HEAD = do_GET

        def do_POST(self):
            if urlsplit(self.path).path != '/api/brief':
                return self._json({'error': 'Not found'}, 404)
            if self.headers.get('Sec-Fetch-Site') == 'cross-site':
                return self._json({'error': 'Open the project website to prepare a brief.'}, 403)
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size < 1 or size > 512:
                    return self._json({'error': 'Invalid request size'}, 400)
                data = json.loads(self.rfile.read(size))
                day = date.fromisoformat(data['day'])
                key = start(report(day))
                return self._json({'id': key, **JOBS[key]}, 202)
            except (ValueError, KeyError, TypeError):
                self._json({'error': 'Choose a valid date.'}, 400)
            except RuntimeError as exc:
                self._json({'error': str(exc)}, 429)

    server = ThreadingHTTPServer((host, port), Handler)
    print(f'Civic Signal: http://{host}:{port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
