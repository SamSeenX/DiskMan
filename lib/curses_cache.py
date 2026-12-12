import os
import sys
import threading
import queue
import time
from .cache import DirectoryCache
from .du_scan import get_dir_sizes, get_single_dir_size, HAS_DU  # noqa: F401 (re-exported)


class CursesDirectoryCache(DirectoryCache):
    """DuDirectoryCache that calculates subdirectory sizes one-by-one with request deduplication."""
    def __init__(self):
        super().__init__()
        self.scanned_directories = set()
        self.queue = queue.Queue()
        self.cache_updated = False
        # Use RLock (Reentrant Lock) to prevent self-deadlocks
        self.cache_updated_lock = threading.RLock()
        self.calculating_dirs_lock = threading.RLock()
        self.calculating_dirs = set()
        self.scan_start_time = None
        
        # Start worker threads - sizing is I/O bound, so a few more than the
        # core count helps, but cap it to keep syscall pressure sane.
        self.workers = []
        for _ in range(min(8, os.cpu_count() or 2)):
            t = threading.Thread(target=self._worker, daemon=True)
            t.start()
            self.workers.append(t)
            
    def _worker(self):
        while True:
            try:
                task = self.queue.get()
                if task is None:
                    break
                task()
            except Exception:
                pass
            finally:
                self.queue.task_done()
                
    def submit(self, fn):
        self.queue.put(fn)

    def shutdown(self):
        # Clear queue and stop workers
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
                self.queue.task_done()
            except queue.Empty:
                break
        for _ in self.workers:
            self.queue.put(None)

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

    def scan_directory_tree(self, root_path):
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
                        if path in self.sizes and self.sizes[path] >= 0:
                            size = self.sizes[path]
                        else:
                            size = -1
                            # Deduplicate background tasks: only scan if not already in progress
                            with self.calculating_dirs_lock:
                                if (path not in self.calculating_dirs
                                        and not self._ancestor_calculating(path)):
                                    self.calculating_dirs.add(path)
                                    if self.scan_start_time is None:
                                        self.scan_start_time = time.time()
                                    needs_size_calc.append(path)
                    else:
                        size = stat.st_size
                        self.sizes[path] = size
                    
                    self.mtimes[path] = mtime
                    items.append((name, size, is_dir, is_hid, mtime))
                except (OSError, PermissionError):
                    pass
        except (OSError, PermissionError):
            pass
            
        self.cache[self.scan_root] = self._apply_filters_and_sort(items)
        self.sizes[self.scan_root] = sum(item[1] for item in items if item[1] >= 0)
 
        # Submit individual size calculations one-by-one to the worker pool
        for path in needs_size_calc:
            def make_task(p):
                def task():
                    # One du pass fills p *and every subdirectory* below it,
                    # so navigating deeper never re-walks the same bytes.
                    subtree = get_dir_sizes(p)
                    sz = subtree.get(p, 0)
                    for d, s in subtree.items():
                        self.sizes[d] = s
                    
                    # Remove from active calculation tracking
                    with self.calculating_dirs_lock:
                        for d in subtree:
                            self.calculating_dirs.discard(d)
                        self.calculating_dirs.discard(p)
                        if not self.calculating_dirs:
                            self.scan_start_time = None
                    
                    target_dir = os.path.dirname(p)
                    with self.cache_updated_lock:
                        changed_visible = False
                        # Refresh every cached listing inside the subtree with
                        # the exact du sizes (a -1 placeholder becomes real,
                        # or a stale value is replaced).
                        for d in subtree:
                            curr_items = self.cache.get(d)
                            if not curr_items:
                                continue
                            for i, (name, size, is_dir, is_hid, mtime) in enumerate(curr_items):
                                if not is_dir:
                                    continue
                                new_size = self.sizes.get(os.path.join(d, name))
                                if new_size is None or new_size == size:
                                    continue
                                curr_items[i] = (name, new_size, is_dir, is_hid, mtime)
                                if d == self.scan_root:
                                    changed_visible = True

                        # Fold p's size into its parent's partial total. Only
                        # when that parent is the visible dir: otherwise the
                        # total may already be du-authoritative.
                        curr_items = self.cache.get(target_dir)
                        if curr_items:
                            for i, (name, size, is_dir, is_hid, mtime) in enumerate(curr_items):
                                if os.path.join(target_dir, name) == p:
                                    curr_items[i] = (name, sz, is_dir, is_hid, mtime)
                                    if target_dir == self.scan_root:
                                        # Re-sum instead of folding a delta:
                                        # the total may already be du-authoritative.
                                        self.sizes[target_dir] = sum(
                                            s for _, s, _, _, _ in curr_items if s >= 0)
                                        changed_visible = True
                                    break

                        if changed_visible:
                            self.cache_updated = True # Direct assignment since we already hold the lock
                return task
            
            self.submit(make_task(path))

        return self._apply_filters_and_sort(self.cache[self.scan_root])


du_cache = CursesDirectoryCache()
