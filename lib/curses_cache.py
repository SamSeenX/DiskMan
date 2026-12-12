import os
import threading
import time
from .cache import DirectoryCache
from .du_scan import get_dir_sizes
from .scan_db import ScanDB
from .scan_tasks import ScanTaskMixin
from .worker_pool import WorkerPool

_UNSET = object()
_default_db = None


def _default_scan_db():
    global _default_db
    if _default_db is None:
        _default_db = ScanDB()
    return _default_db


class CursesDirectoryCache(ScanTaskMixin, DirectoryCache):
    """Directory cache that sizes subdirectories in the background."""
    def __init__(self, scan_db=_UNSET):
        super().__init__()
        self.scanned_directories = set()
        self.cache_updated = False
        # Use RLock (Reentrant Lock) to prevent self-deadlocks
        self.cache_updated_lock = threading.RLock()
        self.calculating_dirs_lock = threading.RLock()
        self.calculating_dirs = set()
        self.scan_start_time = None
        self._scan_db = _UNSET if scan_db is _UNSET else scan_db
        # Sizing is I/O bound: a few more workers than cores helps, capped
        # to keep syscall pressure sane.
        self.pool = WorkerPool(min(8, os.cpu_count() or 2))

    @property
    def scan_db(self):
        if self._scan_db is _UNSET:
            self._scan_db = _default_scan_db()
        return self._scan_db

    @property
    def workers(self):
        return self.pool.workers

    def submit(self, fn):
        self.pool.submit(fn)

    def shutdown(self):
        self.pool.shutdown()

    def set_update_flag(self):
        with self.cache_updated_lock:
            self.cache_updated = True

    def is_scanning(self):
        """True while background size calculations are still running."""
        with self.calculating_dirs_lock:
            return bool(self.calculating_dirs)

    def check_and_clear_update_flag(self):
        with self.cache_updated_lock:
            if self.cache_updated:
                self.cache_updated = False
                return True
            return False

    def _ancestor_calculating(self, path):
        """True when a parent directory is already being sized.

        The parent's du pass fills the whole subtree, so scheduling this
        path too would duplicate the same walk. Caller holds the lock.
        """
        parent = os.path.dirname(path)
        root = self.scan_root
        while parent and root and parent.startswith(root):
            if parent in self.calculating_dirs:
                return True
            if parent == root:
                break
            parent = os.path.dirname(parent)
        return False

    def _dir_size_or_schedule(self, path, mtime, needs_size_calc):
        """Size for a directory child: memory, then scan_db, else schedule."""
        with self.sizes_lock:
            if path in self.sizes and self.sizes[path] >= 0:
                return self.sizes[path]
        size, fresh = -1, False
        db = self.scan_db
        if db is not None:
            hit = db.load({path: mtime}).get(path)
            if hit is not None:
                size, fresh = hit
                with self.sizes_lock:
                    self.sizes[path] = size  # show the old size while recomputing
        if not fresh:
            with self.calculating_dirs_lock:
                if (path not in self.calculating_dirs
                        and not self._ancestor_calculating(path)):
                    self.calculating_dirs.add(path)
                    if self.scan_start_time is None:
                        self.scan_start_time = time.time()
                    needs_size_calc.append(path)
        return size

    def scan_directory_tree(self, root_path):
        self.prune_mtimes()
        self.scan_root = os.path.realpath(root_path)
        self.scanned_directories.add(self.scan_root)

        items = []
        needs_size_calc = []

        try:
            for entry in os.scandir(self.scan_root):
                try:
                    name = entry.name
                    # self.scan_root is already realpath'd, so joining is enough.
                    # (realpath per entry lstat'd every path component - O(n) syscalls.)
                    path = os.path.join(self.scan_root, name)
                    is_dir = entry.is_dir(follow_symlinks=False)
                    is_hid = name.startswith('.')
                    stat = entry.stat(follow_symlinks=False)
                    mtime = stat.st_mtime

                    if is_dir:
                        size = self._dir_size_or_schedule(path, mtime, needs_size_calc)
                    else:
                        size = stat.st_size
                        with self.sizes_lock:
                            self.sizes[path] = size

                    self.mtimes[path] = mtime
                    items.append((name, size, is_dir, is_hid, mtime))
                except (OSError, PermissionError):
                    pass
        except (OSError, PermissionError):
            pass

        self.cache[self.scan_root] = self._apply_filters_and_sort(items)
        with self.sizes_lock:
            self.sizes[self.scan_root] = sum(item[1] for item in items if item[1] >= 0)

        for path in needs_size_calc:
            def make_task(p):
                def task():
                    # One du pass fills p *and every subdirectory* below it,
                    # so navigating deeper never re-walks the same bytes.
                    subtree = get_dir_sizes(p)
                    self._finish_task(p, subtree)
                    self._persist_subtree(subtree)
                return task
            self.submit(make_task(path))

        return self._apply_filters_and_sort(self.cache[self.scan_root])


du_cache = CursesDirectoryCache()
