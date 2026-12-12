"""Tests for lib/du_scan.py - one-pass directory sizing."""
import os
import unittest

from lib import du_scan
from tests.helpers import TempTreeMixin


class DuScanTest(TempTreeMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.make_file('a/f1.bin', b'x' * 100)
        self.make_file('a/sub/f2.bin', b'y' * 50)
        self.make_file('b/f3.bin', b'z' * 10)
        self.empty = self.make_dir('c')

    def test_python_walker_exact_sizes(self):
        sizes = du_scan._walk_sizes(self.tmp)
        self.assertEqual(sizes[os.path.join(self.tmp, 'a', 'sub')], 50)
        self.assertEqual(sizes[os.path.join(self.tmp, 'a')], 150)
        self.assertEqual(sizes[os.path.join(self.tmp, 'b')], 10)
        self.assertEqual(sizes[self.empty], 0)
        self.assertEqual(sizes[self.tmp], 160)

    def test_get_dir_sizes_covers_whole_subtree(self):
        sizes = du_scan.get_dir_sizes(self.tmp)
        root = os.path.realpath(self.tmp)
        for rel in ('a', 'a/sub', 'b', 'c'):
            self.assertIn(os.path.join(root, rel), sizes)
        # du counts allocated blocks, so only lower bounds are exact.
        self.assertGreaterEqual(sizes[root], 160)
        self.assertGreaterEqual(sizes[os.path.join(root, 'a')], 150)
        self.assertGreaterEqual(
            sizes[os.path.join(root, 'a')],
            sizes[os.path.join(root, 'a', 'sub')])

    def test_get_single_dir_size(self):
        self.assertGreaterEqual(du_scan.get_single_dir_size(self.tmp), 160)
        self.assertEqual(du_scan.get_single_dir_size(self.empty), 0)

    def test_missing_path_does_not_raise(self):
        sizes = du_scan.get_dir_sizes(os.path.join(self.tmp, 'missing'))
        self.assertIsInstance(sizes, dict)

    def test_symlinked_root_is_resolved(self):
        link = os.path.join(self.tmp, 'link')
        os.symlink(os.path.join(self.tmp, 'a'), link)
        sizes = du_scan.get_dir_sizes(link)
        self.assertIn(link, sizes)
        self.assertGreaterEqual(sizes[link], 150)
        self.assertGreaterEqual(du_scan.get_single_dir_size(link), 150)


if __name__ == '__main__':
    unittest.main()
