"""Tests for DiskMan CLI flags (--help, --version)."""
import subprocess
import sys
import unittest

from lib.tui.constants import __version__


class TestCliFlags(unittest.TestCase):
    def test_help_flag(self):
        result = subprocess.run(
            [sys.executable, "DiskMan.py", "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("Usage:", result.stdout)
        self.assertIn("--web", result.stdout)
        self.assertIn("--help", result.stdout)

    def test_version_flag(self):
        result = subprocess.run(
            [sys.executable, "DiskMan.py", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn(__version__, result.stdout)


if __name__ == "__main__":
    unittest.main()
