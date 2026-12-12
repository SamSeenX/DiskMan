"""Every active (non-archive) Python file must stay within the line budget.

Skipped by default while the M6 split is in progress; set
DISKMAN_STRUCTURE_ENFORCE=1 to enforce it.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_LINES = 200
EXEMPT_DIRS = {'archive', 'thoughts', '.git', 'venv', '__pycache__', 'node_modules'}


def _active_py_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in EXEMPT_DIRS]
        for name in filenames:
            if name.endswith('.py'):
                yield os.path.join(dirpath, name)


@unittest.skipUnless(os.environ.get('DISKMAN_STRUCTURE_ENFORCE') == '1',
                     'enable with DISKMAN_STRUCTURE_ENFORCE=1 (M6 in progress)')
class StructureTest(unittest.TestCase):
    def test_active_files_within_line_budget(self):
        offenders = []
        for path in _active_py_files():
            with open(path, encoding='utf-8', errors='replace') as f:
                n = sum(1 for _ in f)
            if n > MAX_LINES:
                offenders.append(f'{os.path.relpath(path, ROOT)}: {n}')
        self.assertEqual(offenders, [], 'Files over %d lines:\n%s' % (
            MAX_LINES, '\n'.join(sorted(offenders))))


if __name__ == '__main__':
    unittest.main()
