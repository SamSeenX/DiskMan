"""Shared HTTP server harness for the web dashboard tests."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from lib.curses_cache import du_cache
from lib.web import state
from lib.web.handler import DashboardHandler


class WebServerTestCase(unittest.TestCase):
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

        self._old_cache, self._old_dir = state._cache, state._current_dir
        self._old_token = state._auth_token
        du_cache.scan_directory_tree(self.root)
        state._cache = du_cache
        state._current_dir = self.root
        state._auth_token = 'test-token'
        self.server = ThreadingHTTPServer(('localhost', 0), DashboardHandler)
        self.base = f'http://localhost:{self.server.server_address[1]}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        state._cache, state._current_dir = self._old_cache, self._old_dir
        state._auth_token = self._old_token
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
