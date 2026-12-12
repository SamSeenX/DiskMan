"""Tests for lib/system_cache.py - cache list contents and clearing."""
import os
import unittest
from unittest import mock

from lib import system_cache
from tests.helpers import TempTreeMixin


def _expanded_paths(tmp):
    with mock.patch.dict(os.environ, {'HOME': tmp}):
        return [system_cache.expand_path(p) for p, _ in system_cache.get_cache_paths()]


class CacheListTest(TempTreeMixin, unittest.TestCase):
    def test_no_user_data_folders(self):
        paths = _expanded_paths(self.tmp)
        joined = '\n'.join(paths)
        # User files / app data must never be offered for permanent clearing.
        self.assertNotIn('Downloads', joined)
        self.assertNotIn('Firefox', joined)
        self.assertNotIn('.mozilla', joined)
        self.assertNotIn('.docker', joined)
        self.assertNotIn(os.path.join(self.tmp, 'Library', 'Safari'), paths)
        # The system temp folder is still offered.
        self.assertIn('/tmp', paths)

    def test_trash_is_open_only(self):
        trash = os.path.join(self.tmp, '.Trash')
        os.makedirs(trash)
        with open(os.path.join(trash, 'junk.txt'), 'w') as f:
            f.write('junk')
        with mock.patch.dict(os.environ, {'HOME': self.tmp}), \
                mock.patch('lib.system_cache.start_spinner'), \
                mock.patch('lib.system_cache.stop_spinner'):
            results = system_cache.scan_cache_folders()
        by_name = {r[1]: r for r in results}
        self.assertIn('.Trash', by_name)
        self.assertEqual(by_name['.Trash'][5], system_cache.ACTION_OPEN)
        self.assertGreaterEqual(by_name['.Trash'][3], 4)
        # Everything that is not open-only is offered as clearable.
        for entry in results:
            if entry[1] != '.Trash':
                self.assertEqual(entry[5], system_cache.ACTION_CLEAR)


class ClearFolderTest(TempTreeMixin, unittest.TestCase):
    def test_clears_contents_but_keeps_folder(self):
        target = self.make_dir('clear_me')
        self.make_file('clear_me/top.bin', b'x' * 100)
        self.make_file('clear_me/sub/deep.bin', b'y' * 50)
        with mock.patch('lib.system_cache.start_spinner'), \
                mock.patch('lib.system_cache.stop_spinner'):
            success, _, freed = system_cache.clear_folder(target)
        self.assertTrue(success)
        self.assertEqual(freed, 150)
        self.assertTrue(os.path.isdir(target))
        self.assertEqual(os.listdir(target), [])

    def test_missing_folder(self):
        success, _, freed = system_cache.clear_folder(os.path.join(self.tmp, 'nope'))
        self.assertFalse(success)
        self.assertEqual(freed, 0)


if __name__ == '__main__':
    unittest.main()
