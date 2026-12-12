"""Persistent directory-size cache backed by sqlite.

Stores {path: (mtime, size)} so a relaunch can show sizes immediately
instead of re-walking the tree. Every operation is best effort: a
corrupt or unwritable database must never break scanning.
"""
import os
import sqlite3
import threading


def default_db_path():
    return os.path.join(os.path.expanduser('~'), '.diskman', 'scan_cache.sqlite')


class ScanDB:
    """Thread-safe, failure-tolerant store for directory sizes."""

    def __init__(self, path=None):
        self.path = path or default_db_path()
        self._lock = threading.Lock()
        self._conn = None
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=5)
            self._conn.execute('PRAGMA journal_mode=WAL')
            self._conn.execute(
                'CREATE TABLE IF NOT EXISTS dir_sizes ('
                'path TEXT PRIMARY KEY, mtime REAL NOT NULL, size INTEGER NOT NULL)')
            self._conn.commit()
        except (sqlite3.Error, OSError):
            self._conn = None

    def load(self, mtimes):
        """Return {path: (size, fresh)} for known paths.

        fresh is False when the directory mtime changed since the size was
        stored - the caller should recompute but may still show the old size.
        """
        if self._conn is None or not mtimes:
            return {}
        result = {}
        try:
            with self._lock:
                for path, mtime in mtimes.items():
                    row = self._conn.execute(
                        'SELECT mtime, size FROM dir_sizes WHERE path = ?',
                        (path,)).fetchone()
                    if row and row[1] >= 0:
                        result[path] = (row[1], abs(row[0] - mtime) < 1e-6)
        except sqlite3.Error:
            pass
        return result

    def save(self, entries):
        """Persist {path: (mtime, size)}; never raises."""
        if self._conn is None or not entries:
            return
        rows = [(p, m, s) for p, (m, s) in entries.items() if s >= 0]
        try:
            with self._lock:
                self._conn.executemany(
                    'INSERT OR REPLACE INTO dir_sizes (path, mtime, size) '
                    'VALUES (?, ?, ?)', rows)
                self._conn.commit()
        except sqlite3.Error:
            pass

    def close(self):
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except sqlite3.Error:
                    pass
                self._conn = None
