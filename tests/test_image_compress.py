"""Tests for media compression helpers."""
import os
import unittest
from unittest import mock

from lib import image_compress


class DefaultWorkersTest(unittest.TestCase):
    def test_capped_at_four(self):
        with mock.patch('os.cpu_count', return_value=16):
            self.assertEqual(image_compress.default_workers(), 4)

    def test_uses_available_cpus_when_few(self):
        with mock.patch('os.cpu_count', return_value=2):
            self.assertEqual(image_compress.default_workers(), 2)

    def test_never_zero(self):
        with mock.patch('os.cpu_count', return_value=None):
            self.assertEqual(image_compress.default_workers(), 1)
        with mock.patch('os.cpu_count', return_value=0):
            self.assertEqual(image_compress.default_workers(), 1)

    def test_real_default_is_sane(self):
        self.assertEqual(image_compress.default_workers(),
                         max(1, min(4, os.cpu_count() or 1)))


if __name__ == '__main__':
    unittest.main()
