"""HTTP tests for the web dashboard server endpoints."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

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
