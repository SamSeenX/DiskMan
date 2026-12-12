#!/usr/bin/env python3
"""
Enhanced directory cache for DiskMan V3.
Provides efficient caching with filtering, sorting, and analysis capabilities.
"""
import os
import threading
from .utils import is_hidden, start_spinner, stop_spinner, update_spinner_folder
from .cache_analysis import CacheAnalysisMixin
from .cache_duplicates import CacheDuplicatesMixin


class DirectoryCache(CacheAnalysisMixin, CacheDuplicatesMixin):
    """Cache for directory contents with hierarchical size calculation and analysis."""

    def __init__(self):
        self.scan_root = None
        self.cache = {}        # {directory_path: [(name, size, is_dir, is_hidden, mtime), ...]}
        self.sizes = {}        # {path: size}
        self.mtimes = {}       # {path: modification_time}
        # Guards self.sizes for readers while background workers write it.
        # Readers iterate in place under this lock instead of copying the
        # whole dict (which can hold millions of entries).
        self.sizes_lock = threading.RLock()
        self.show_hidden = True
        self.sort_mode = 'size'  # 'size', 'name', 'date'
        self.filter_text = None
        # Upper bound for self.mtimes before file entries are pruned.
        self.max_mtimes = 500_000

    def scan_directory_tree(self, root_path):
        """Deep scan from root, caching all directories with metadata."""
        self.cache = {}
        self.sizes = {}
        self.mtimes = {}
        self.scan_root = os.path.abspath(root_path)

        start_spinner(f"Deep scanning {os.path.basename(root_path)}...")

        dir_contents = {}

        try:
            for dirpath, dirnames, filenames in os.walk(self.scan_root):
                # Update spinner with current folder
                update_spinner_folder(dirpath)

                dir_contents[dirpath] = []

                for filename in filenames:
                    file_path = os.path.join(dirpath, filename)
                    try:
                        if not os.path.islink(file_path):
                            stat = os.stat(file_path)
                            self.sizes[file_path] = stat.st_size
                            self.mtimes[file_path] = stat.st_mtime
                        else:
                            self.sizes[file_path] = 0
                            self.mtimes[file_path] = 0
                    except (OSError, PermissionError):
                        self.sizes[file_path] = 0
                        self.mtimes[file_path] = 0
                    dir_contents[dirpath].append((filename, file_path, False))

                for dirname in dirnames:
                    dir_path = os.path.join(dirpath, dirname)
                    dir_contents[dirpath].append((dirname, dir_path, True))
        except (OSError, PermissionError):
            pass

        # Calculate directory sizes bottom-up
        sorted_dirs = sorted(dir_contents.keys(), key=lambda x: x.count(os.sep), reverse=True)

        for dirpath in sorted_dirs:
            dir_size = 0
            dir_mtime = 0
            items = []

            for name, item_path, is_dir in dir_contents[dirpath]:
                try:
                    if is_dir:
                        size = self.sizes.get(item_path, 0)
                        mtime = self.mtimes.get(item_path, 0)
                    else:
                        size = self.sizes.get(item_path, 0)
                        mtime = self.mtimes.get(item_path, 0)

                    is_hidden_item = is_hidden(item_path)
                    items.append((name, size, is_dir, is_hidden_item, mtime))
                    dir_size += size
                    dir_mtime = max(dir_mtime, mtime)
                except (OSError, PermissionError):
                    pass

            self.sizes[dirpath] = dir_size
            self.mtimes[dirpath] = dir_mtime
            self.cache[dirpath] = items

        stop_spinner()
        return self._apply_filters_and_sort(self.cache.get(self.scan_root, []))

    def get_directory(self, dir_path):
        """Get cached directory contents with filters applied."""
        abs_path = os.path.abspath(dir_path)
        raw_items = self.cache.get(abs_path)
        if raw_items is None:
            return None
        return self._apply_filters_and_sort(raw_items)

    def is_in_scope(self, dir_path):
        """Check if path is within the scan root."""
        if self.scan_root is None:
            return False
        abs_path = os.path.abspath(dir_path)
        return abs_path == self.scan_root or abs_path.startswith(self.scan_root + os.sep)

    def invalidate(self):
        """Clear the cache."""
        self.cache = {}
        self.sizes = {}
        self.mtimes = {}
        self.scan_root = None

    def remove_item(self, item_path):
        """Remove a specific item (and everything under it) from cache."""
        abs_path = os.path.abspath(item_path)
        prefix = abs_path + os.sep
        item_size = self.sizes.get(abs_path, 0)
        parent_dir = os.path.dirname(abs_path)
        item_name = os.path.basename(abs_path)

        # Purge the item and any cached descendants: deleting a directory
        # must not leave its children behind in sizes/mtimes/cache.
        for store in (self.sizes, self.mtimes, self.cache):
            for key in [k for k in store if k == abs_path or k.startswith(prefix)]:
                del store[key]

        if parent_dir in self.cache:
            self.cache[parent_dir] = [
                item for item in self.cache[parent_dir]
                if item[0] != item_name
            ]

        current = parent_dir
        while current and self.is_in_scope(current):
            if current in self.sizes:
                self.sizes[current] -= item_size
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent

    def prune_mtimes(self):
        """Bound memory: drop file mtimes once the dict grows too large.

        Directory mtimes are kept (they are the invalidation key for the
        persistent scan cache). Pruned files show an 'unknown' age.
        """
        if len(self.mtimes) <= self.max_mtimes:
            return
        with self.sizes_lock:
            self.mtimes = {p: m for p, m in self.mtimes.items() if p in self.cache}

    def set_filter(self, text):
        """Set filter text (None to clear)."""
        self.filter_text = text

    def toggle_hidden(self):
        """Toggle showing hidden files."""
        self.show_hidden = not self.show_hidden
        return self.show_hidden

    def cycle_sort(self):
        """Cycle through sort modes."""
        modes = ['size', 'name', 'date']
        current_idx = modes.index(self.sort_mode)
        self.sort_mode = modes[(current_idx + 1) % len(modes)]
        return self.sort_mode

    def get_scan_root(self):
        """Get the current scan root path."""
        return self.scan_root


# Global cache instance
_directory_cache = DirectoryCache()


def get_cache():
    """Get the global directory cache instance."""
    return _directory_cache
