"""Tests for lib/curses_cache.py - one-pass subtree sizing."""
import os
import time
import unittest

from lib.curses_cache import CursesDirectoryCache
from lib.scan_db import ScanDB
from tests.helpers import TempTreeMixin


class CursesCacheOnePassTest(TempTreeMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.make_file('a/sub/deep.bin', b'x' * 100)
        self.make_file('a/top.bin', b'y' * 20)
        self.root = os.path.realpath(self.tmp)
        self.cache = CursesDirectoryCache()
        self.addCleanup(self.cache.shutdown)

    def _scan_and_wait(self, path):
        self.cache.scan_directory_tree(path)
        deadline = time.time() + 10
        while self.cache.is_scanning() and time.time() < deadline:
            time.sleep(0.02)
        self.assertFalse(self.cache.is_scanning(), 'background sizing timed out')

    def test_one_pass_fills_whole_subtree(self):
        self._scan_and_wait(self.root)
        # The single du pass over 'a' also sized its grandchild.
        self.assertIn(os.path.join(self.root, 'a'), self.cache.sizes)
        self.assertIn(os.path.join(self.root, 'a', 'sub'), self.cache.sizes)
        self.assertGreaterEqual(
            self.cache.sizes[os.path.join(self.root, 'a', 'sub')], 100)

    def test_navigation_into_child_needs_no_new_task(self):
        self._scan_and_wait(self.root)
        child = os.path.join(self.root, 'a')
        with self.cache.calculating_dirs_lock:
            before = set(self.cache.calculating_dirs)
        items = self.cache.scan_directory_tree(child)
        with self.cache.calculating_dirs_lock:
            after = set(self.cache.calculating_dirs)
        self.assertEqual(before, after)
        by_name = {item[0]: item[1] for item in items}
        self.assertGreaterEqual(by_name['sub'], 100)

    def test_ancestor_dedupe(self):
        self.cache.scan_root = self.root
        child = os.path.join(self.root, 'a')
        grandchild = os.path.join(child, 'sub')
        with self.cache.calculating_dirs_lock:
            self.cache.calculating_dirs.add(child)
            try:
                self.assertTrue(self.cache._ancestor_calculating(grandchild))
                self.assertFalse(self.cache._ancestor_calculating(
                    os.path.join(self.root, 'missing')))
            finally:
                self.cache.calculating_dirs.discard(child)

    def test_worker_count_bounded(self):
        expected = min(8, os.cpu_count() or 2)
        self.assertEqual(len(self.cache.workers), expected)

    def test_scan_db_warm_start_and_staleness(self):
        tree = os.path.realpath(os.path.join(self.tmp, 'tree'))
        sub = os.path.join(tree, 'a', 'sub')
        os.makedirs(sub)
        with open(os.path.join(sub, 'deep.bin'), 'wb') as f:
            f.write(b'x' * 400)
        root = os.path.realpath(tree)
        db_path = os.path.join(self.tmp, 'state', 'scan.sqlite')

        first = CursesDirectoryCache(scan_db=ScanDB(db_path))
        first.scan_directory_tree(root)
        deadline = time.time() + 10
        while first.is_scanning() and time.time() < deadline:
            time.sleep(0.02)
        first.shutdown()

        second = CursesDirectoryCache(scan_db=ScanDB(db_path))
        self.addCleanup(second.shutdown)
        items = second.scan_directory_tree(root)
        by_name = {i[0]: i[1] for i in items}
        self.assertGreaterEqual(by_name['a'], 400)
        self.assertFalse(second.is_scanning(), 'warm start scheduled a rescan')

        # Changing a deep file makes sub stale: its old size is shown while
        # a background pass recomputes it.
        with open(os.path.join(sub, 'new.bin'), 'wb') as f:
            f.write(b'y' * 5000)
        items = second.scan_directory_tree(os.path.join(root, 'a'))
        shown = {i[0]: i[1] for i in items}['sub']
        self.assertTrue(second.is_scanning())
        deadline = time.time() + 10
        while second.is_scanning() and time.time() < deadline:
            time.sleep(0.02)
        self.assertGreater(second.sizes[sub], shown)


if __name__ == '__main__':
    unittest.main()
