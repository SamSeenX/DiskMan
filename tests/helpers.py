"""Shared fixtures for the DiskMan test suite."""
import os
import shutil
import tempfile


class TempTreeMixin:
    """Creates a throw-away directory tree per test and removes it afterwards."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='diskman-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        super().setUp()

    def make_file(self, rel, content=b'x'):
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(content)
        return path

    def make_dir(self, rel):
        path = os.path.join(self.tmp, rel)
        os.makedirs(path, exist_ok=True)
        return path
