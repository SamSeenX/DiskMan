"""Tests for lib/cache.py DirectoryCache."""
import os
import unittest
from unittest import mock

from lib.cache import DirectoryCache
from tests.helpers import TempTreeMixin


class DirectoryCacheTest(TempTreeMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.f1 = self.make_file('a/file1.bin', b'x' * 100)
        self.f2 = self.make_file('a/sub/file2.bin', b'y' * 50)
        self.f3 = self.make_file('b/file3.txt', b'z' * 10)
        self.f4 = self.make_file('.hidden/h.bin', b'h' * 5)

    def _scan(self):
        with mock.patch('lib.cache.start_spinner'), \
                mock.patch('lib.cache.stop_spinner'), \
                mock.patch('lib.cache.update_spinner_folder'):
            cache = DirectoryCache()
            items = cache.scan_directory_tree(self.tmp)
        return cache, items

    def test_sizes_bottom_up(self):
        cache, items = self._scan()
        by_name = {item[0]: item[1] for item in items}
        self.assertEqual(by_name['a'], 150)
        self.assertEqual(by_name['b'], 10)
        self.assertEqual(by_name['.hidden'], 5)
        self.assertEqual(cache.sizes[self.tmp], 165)
        self.assertEqual(cache.sizes[os.path.join(self.tmp, 'a', 'sub')], 50)

    def test_default_sort_is_size_desc(self):
        _, items = self._scan()
        sizes = [item[1] for item in items]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertEqual(items[0][0], 'a')

    def test_filter_text(self):
        cache, _ = self._scan()
        cache.set_filter('file3')
        # The filter applies to entries of the listing, not nested files.
        self.assertEqual(cache.get_directory(self.tmp), [])
        names = [item[0] for item in cache.get_directory(os.path.join(self.tmp, 'b'))]
        self.assertEqual(names, ['file3.txt'])

    def test_toggle_hidden(self):
        cache, _ = self._scan()
        cache.toggle_hidden()  # show_hidden starts True -> False
        names = [item[0] for item in cache.get_directory(self.tmp)]
        self.assertNotIn('.hidden', names)
        cache.toggle_hidden()
        names = [item[0] for item in cache.get_directory(self.tmp)]
        self.assertIn('.hidden', names)

    def test_sort_by_name_and_date(self):
        cache, _ = self._scan()
        cache.cycle_sort()  # size -> name
        self.assertEqual(cache.sort_mode, 'name')
        names = [item[0] for item in cache.get_directory(self.tmp)]
        self.assertEqual(names, sorted(names, key=str.lower))
        cache.cycle_sort()  # name -> date
        self.assertEqual(cache.sort_mode, 'date')
        mtimes = [item[4] for item in cache.get_directory(self.tmp)]
        self.assertEqual(mtimes, sorted(mtimes, reverse=True))

    def test_remove_item_updates_ancestors(self):
        cache, _ = self._scan()
        cache.remove_item(self.f1)
        self.assertNotIn(self.f1, cache.sizes)
        self.assertEqual(cache.sizes[os.path.join(self.tmp, 'a')], 50)
        self.assertEqual(cache.sizes[self.tmp], 65)
        names = [item[0] for item in cache.get_directory(os.path.join(self.tmp, 'a'))]
        self.assertEqual(names, ['sub'])

    def test_extension_stats(self):
        cache, _ = self._scan()
        stats = cache.get_extension_stats(self.tmp)
        self.assertEqual(stats['.bin'], 155)
        self.assertEqual(stats['.txt'], 10)

    def test_find_duplicates_cancel(self):
        import threading
        self.make_file('dup/x.bin', b'q' * 2048)
        self.make_file('dup/y.bin', b'q' * 2048)
        cache, _ = self._scan()
        with mock.patch('lib.cache.start_spinner'), \
                mock.patch('lib.cache.stop_spinner'), \
                mock.patch('lib.cache.update_spinner_folder'):
            self.assertEqual(len(cache.find_duplicates(self.tmp)), 1)
            event = threading.Event()
            event.set()
            self.assertEqual(cache.find_duplicates(self.tmp, cancel_event=event), [])

    def test_prune_mtimes_bounds_growth(self):
        cache, _ = self._scan()
        self.assertIn(self.f1, cache.mtimes)
        cache.max_mtimes = 3
        cache.prune_mtimes()
        # File entries are dropped, directory entries kept.
        self.assertNotIn(self.f1, cache.mtimes)
        self.assertIn(self.tmp, cache.mtimes)
        self.assertLessEqual(len(cache.mtimes), len(cache.cache))

    def test_readers_survive_concurrent_size_writes(self):
        import threading
        cache, _ = self._scan()
        stop = threading.Event()

        def mutate():
            i = 0
            while not stop.is_set():
                with cache.sizes_lock:
                    cache.sizes[f'/mut/{i % 50}'] = i
                    cache.sizes.pop(f'/mut/{(i + 25) % 50}', None)
                i += 1

        thread = threading.Thread(target=mutate)
        thread.start()
        try:
            with mock.patch('lib.cache.start_spinner'), \
                    mock.patch('lib.cache.stop_spinner'), \
                    mock.patch('lib.cache.update_spinner_folder'):
                for _ in range(50):
                    cache.get_extension_stats(self.tmp)
                    cache.get_largest_files(self.tmp)
                    cache.search_files('file', self.tmp)
                    cache.find_duplicates(self.tmp)
        finally:
            stop.set()
            thread.join()


if __name__ == '__main__':
    unittest.main()
