"""Tests for lib/scan_db.py - persistent directory-size cache."""
import os
import unittest

from lib.scan_db import ScanDB
from tests.helpers import TempTreeMixin


class ScanDBTest(TempTreeMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db_path = os.path.join(self.tmp, 'state', 'scan.sqlite')

    def test_round_trip(self):
        db = ScanDB(self.db_path)
        self.addCleanup(db.close)
        db.save({'/x/a': (100.0, 500), '/x/b': (200.0, 700)})
        self.assertEqual(db.load({'/x/a': 100.0, '/x/b': 200.0}),
                         {'/x/a': (500, True), '/x/b': (700, True)})

    def test_stale_mtime_is_flagged_not_dropped(self):
        db = ScanDB(self.db_path)
        self.addCleanup(db.close)
        db.save({'/x/a': (100.0, 500)})
        self.assertEqual(db.load({'/x/a': 999.0}), {'/x/a': (500, False)})

    def test_persists_across_instances(self):
        db = ScanDB(self.db_path)
        db.save({'/x/a': (100.0, 500)})
        db.close()
        again = ScanDB(self.db_path)
        self.addCleanup(again.close)
        self.assertEqual(again.load({'/x/a': 100.0}), {'/x/a': (500, True)})

    def test_corrupt_db_is_silent(self):
        os.makedirs(os.path.dirname(self.db_path))
        with open(self.db_path, 'wb') as f:
            f.write(b'not a database at all')
        db = ScanDB(self.db_path)  # must not raise
        self.assertEqual(db.load({'/x/a': 1.0}), {})
        db.save({'/x/a': (1.0, 2)})  # must not raise
        db.close()

    def test_negative_sizes_are_not_stored(self):
        db = ScanDB(self.db_path)
        self.addCleanup(db.close)
        db.save({'/x/a': (100.0, -1)})
        self.assertEqual(db.load({'/x/a': 100.0}), {})


if __name__ == '__main__':
    unittest.main()
