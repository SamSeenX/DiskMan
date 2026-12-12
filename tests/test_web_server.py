"""HTTP tests for the web dashboard server endpoints."""
import gzip
import json
import os
import time
import unittest
import urllib.parse
import urllib.request
from unittest import mock

from lib.curses_cache import du_cache
from lib.web import thumbs
from tests.web_test_base import WebServerTestCase


class WebServerTest(WebServerTestCase):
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
        with mock.patch.object(thumbs, 'THUMB_DIR', os.path.join(self.tmp, 'thumbs')), \
                mock.patch.object(thumbs, '_render_thumbnail', side_effect=fake_render):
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
