"""HTTP tests for the web dashboard server endpoints."""
import gzip
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from lib import web_server
from lib.curses_cache import du_cache


class WebServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='diskman-web-')
        self.root = os.path.realpath(os.path.join(self.tmp, 'root'))
        os.makedirs(os.path.join(self.root, 'sub'))
        with open(os.path.join(self.root, 'sub', 'file.bin'), 'wb') as f:
            f.write(b'x' * 100)
        # Outside the scan root, but harmless to lose if a test misbehaves.
        self.outside = os.path.realpath(os.path.join(self.tmp, 'outside.bin'))
        with open(self.outside, 'wb') as f:
            f.write(b'y' * 20)

        self._old_cache, self._old_dir = web_server._cache, web_server._current_dir
        self._old_token = web_server._auth_token
        du_cache.scan_directory_tree(self.root)
        web_server._cache = du_cache
        web_server._current_dir = self.root
        web_server._auth_token = 'test-token'
        self.server = ThreadingHTTPServer(('localhost', 0), web_server.DashboardHandler)
        self.base = f'http://localhost:{self.server.server_address[1]}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        web_server._cache, web_server._current_dir = self._old_cache, self._old_dir
        web_server._auth_token = self._old_token
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _post(self, path, payload, token='test-token'):
        headers = {'Content-Type': 'application/json'}
        if token is not None:
            headers['X-DiskMan-Token'] = token
        req = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode(),
            headers=headers, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def _get(self, path, origin=None):
        headers = {'Origin': origin} if origin else {}
        req = urllib.request.Request(self.base + path, headers=headers)
        return urllib.request.urlopen(req, timeout=10)

    def test_post_without_token_rejected(self):
        status, body = self._post('/api/delete', {'path': self.outside}, token=None)
        self.assertEqual(status, 403)
        self.assertTrue(os.path.exists(self.outside))

    def test_post_with_wrong_token_rejected(self):
        status, _ = self._post('/api/delete', {'path': self.outside}, token='nope')
        self.assertEqual(status, 403)
        self.assertTrue(os.path.exists(self.outside))

    def test_cors_evil_origin_not_echoed(self):
        with self._get('/api/stats', origin='http://evil.com') as resp:
            self.assertIsNone(resp.headers.get('Access-Control-Allow-Origin'))

    def test_cors_localhost_origin_echoed(self):
        with self._get('/api/stats', origin='http://localhost:5001') as resp:
            self.assertEqual(resp.headers.get('Access-Control-Allow-Origin'),
                             'http://localhost:5001')

    def test_dashboard_gets_token_injected(self):
        with self._get('/') as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode()
        self.assertIn("const TOKEN = 'test-token';", html)
        self.assertNotIn('__DISKMAN_TOKEN__', html)
        # Pagination UI is wired in.
        self.assertIn('id="pager"', html)
        self.assertIn('function renderPager', html)
        self.assertIn('function goToPage', html)

    def test_thumbnail_rendered_once_then_cached(self):
        img = os.path.join(self.root, 'pic.png')
        with open(img, 'wb') as f:
            f.write(b'fake-png-bytes')
        calls = []

        def fake_render(p):
            calls.append(p)
            return b'JPEGDATA'

        url = '/api/thumbnail?path=' + urllib.parse.quote(img)
        with mock.patch.object(web_server, 'THUMB_DIR', os.path.join(self.tmp, 'thumbs')), \
                mock.patch.object(web_server, '_render_thumbnail', side_effect=fake_render):
            for _ in range(2):
                with self._get(url) as resp:
                    self.assertEqual(resp.read(), b'JPEGDATA')
                    self.assertEqual(resp.headers.get('Content-Type'), 'image/jpeg')
            self.assertEqual(len(calls), 1)
            # A changed mtime invalidates the cache entry.
            st = os.stat(img)
            os.utime(img, (st.st_atime, st.st_mtime + 10))
            with self._get(url) as resp:
                resp.read()
            self.assertEqual(len(calls), 2)

    def test_folder_pagination(self):
        many = os.path.join(self.root, 'many')
        os.makedirs(many)
        for i in range(500):
            open(os.path.join(many, f'f{i:03d}.txt'), 'w').close()
        du_cache.scan_directory_tree(many)
        url = '/api/folder?path=' + urllib.parse.quote(many)
        with self._get(url + '&per_page=100') as resp:
            body = json.loads(resp.read())
        self.assertEqual(body['total_children'], 500)
        self.assertEqual(body['total_pages'], 5)
        self.assertEqual(len(body['children']), 100)
        self.assertEqual(body['page'], 1)
        with self._get(url + '&per_page=100&page=5') as resp:
            body = json.loads(resp.read())
        self.assertEqual(len(body['children']), 100)
        self.assertEqual(body['page'], 5)
        with self._get(url + '&per_page=100&page=99') as resp:
            body = json.loads(resp.read())
        self.assertEqual(body['page'], 5)  # clamped to the last page
        with self._get(url + '&per_page=abc&page=-3') as resp:
            body = json.loads(resp.read())
        self.assertEqual(body['page'], 1)
        self.assertEqual(body['per_page'], 100)

    def test_gzip_encoding(self):
        req = urllib.request.Request(
            self.base + '/api/folder', headers={'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.headers.get('Content-Encoding'), 'gzip')
            body = json.loads(gzip.decompress(resp.read()))
        self.assertIn('children', body)

    def test_uncached_folder_scans_in_background(self):
        other = os.path.realpath(os.path.join(self.tmp, 'other'))
        os.makedirs(other)
        with open(os.path.join(other, 'f.txt'), 'wb') as f:
            f.write(b'z' * 50)
        real_scan = du_cache.scan_directory_tree

        def slow_scan(p):
            time.sleep(0.5)
            return real_scan(p)

        url = '/api/folder?path=' + urllib.parse.quote(other)
        with mock.patch.object(du_cache, 'scan_directory_tree', side_effect=slow_scan):
            t0 = time.monotonic()
            with self._get(url) as resp:
                body = json.loads(resp.read())
            # The request returns immediately instead of blocking on the scan.
            self.assertLess(time.monotonic() - t0, 0.4)
            self.assertEqual(body['status'], 'scanning')
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with self._get(url) as resp:
                    body = json.loads(resp.read())
                if 'children' in body:
                    break
                time.sleep(0.1)
        self.assertIn('children', body)
        self.assertIn('f.txt', [c['name'] for c in body['children']])

    def test_delete_outside_scan_root_rejected(self):
        status, body = self._post('/api/delete', {'path': self.outside})
        self.assertEqual(status, 400)
        self.assertIn('outside', body['error'])
        self.assertTrue(os.path.exists(self.outside))

    def test_open_etc_passwd_rejected(self):
        status, _ = self._post('/api/open', {'path': '/etc/passwd'})
        self.assertEqual(status, 400)

    def test_rescan_outside_scan_root_rejected(self):
        status, _ = self._post('/api/rescan', {'path': '/etc'})
        self.assertEqual(status, 400)

    def test_clear_cache_rejects_arbitrary_path(self):
        status, _ = self._post('/api/clear-cache', {'path': self.outside})
        self.assertEqual(status, 400)
        self.assertTrue(os.path.exists(self.outside))

    def test_delete_inside_scan_root_allowed(self):
        target = os.path.join(self.root, 'sub', 'file.bin')
        status, body = self._post('/api/delete', {'path': target})
        self.assertEqual(status, 200)
        self.assertTrue(body['success'])
        self.assertFalse(os.path.exists(target))


if __name__ == '__main__':
    unittest.main()
