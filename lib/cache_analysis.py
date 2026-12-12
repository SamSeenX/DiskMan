"""Read-only analysis of a DirectoryCache: extension stats, ages, search.

Mixed into DirectoryCache in lib/cache.py - methods use the host's
sizes/cache/mtimes/scan_root attributes and sizes_lock.
"""
import os
from datetime import datetime, timedelta

from .utils import is_hidden, start_spinner, stop_spinner


class CacheAnalysisMixin:
    """Search and statistics methods for DirectoryCache."""

    def _apply_filters_and_sort(self, items):
        """Apply current filter and sort settings to items."""
        result = list(items)

        # Filter hidden files
        if not self.show_hidden:
            result = [item for item in result if not item[3]]

        # Filter by text
        if self.filter_text:
            filter_lower = self.filter_text.lower()
            result = [item for item in result if filter_lower in item[0].lower()]

        # Sort
        if self.sort_mode == 'size':
            result.sort(key=lambda x: x[1], reverse=True)
        elif self.sort_mode == 'name':
            result.sort(key=lambda x: x[0].lower())
        elif self.sort_mode == 'date':
            result.sort(key=lambda x: x[4], reverse=True)

        return result

    def get_extension_stats(self, dir_path=None):
        """Get breakdown of sizes by file extension.
        This is now fast - just iterates through cached sizes dict.
        """
        target = dir_path or self.scan_root
        if not target:
            return {}

        ext_sizes = {}
        with self.sizes_lock:
            for path, size in self.sizes.items():
                if path.startswith(target) and path not in self.cache:  # Not a directory
                    ext = os.path.splitext(path)[1].lower() or 'no extension'
                    ext_sizes[ext] = ext_sizes.get(ext, 0) + size

        # Sort by size
        return dict(sorted(ext_sizes.items(), key=lambda x: x[1], reverse=True)[:15])

    def get_age_color(self, mtime):
        """Get age category based on modification time."""
        if mtime == 0:
            return 'unknown'

        age = datetime.now() - datetime.fromtimestamp(mtime)
        if age > timedelta(days=365):
            return 'old'      # > 1 year
        elif age > timedelta(days=90):
            return 'medium'   # 3-12 months
        else:
            return 'recent'   # < 3 months

    def search_files(self, search_text, dir_path=None):
        """Search for files by name across all cached subdirectories.

        Returns list of tuples: (full_path, name, size, is_dir, mtime, relative_path)
        """
        target = dir_path or self.scan_root
        if not target or not search_text:
            return []

        start_spinner(f"Searching for '{search_text}'...")

        search_lower = search_text.lower()
        matches = []
        # Collect cheap name matches under the lock; syscalls after it.
        with self.sizes_lock:
            for path, size in self.sizes.items():
                if not path.startswith(target):
                    continue
                name = os.path.basename(path)
                if search_lower in name.lower():
                    matches.append((path, name, size))

        results = []
        for path, name, size in matches:
            is_dir = os.path.isdir(path)
            mtime = self.mtimes.get(path, 0)
            is_hid = is_hidden(path)
            # Get relative path from target
            rel_path = os.path.dirname(path).replace(target, '.', 1)
            results.append((path, name, size, is_dir, is_hid, mtime, rel_path))

        # Sort by size (largest first)
        results.sort(key=lambda x: x[2], reverse=True)

        stop_spinner()
        return results[:100]  # Limit to 100 results

    def get_largest_files(self, dir_path=None, limit=50, show_progress=True):
        """Get the largest files in the cached tree, sorted by size.

        Args:
            dir_path: Directory to search (defaults to scan_root)
            limit: Maximum number of results
            show_progress: Whether to show CLI spinner (disable for web server)

        Returns list of tuples: (full_path, name, size, mtime, relative_path)
        """
        target = dir_path or self.scan_root
        if not target:
            return []

        if show_progress:
            start_spinner("Finding largest files...")

        files = []
        # Collect file entries under the lock (cheap ops); build the
        # result tuples outside it.
        with self.sizes_lock:
            for path, size in self.sizes.items():
                if not path.startswith(target):
                    continue
                # Only include files, not directories (directories are keys in self.cache)
                if path not in self.cache:
                    files.append((path, size))

        results = []
        for path, size in files:
            name = os.path.basename(path)
            mtime = self.mtimes.get(path, 0)
            is_hid = is_hidden(path)
            rel_path = os.path.dirname(path).replace(target, '.', 1)
            results.append((path, name, size, is_hid, mtime, rel_path))

        # Sort by size (largest first)
        results.sort(key=lambda x: x[2], reverse=True)

        if show_progress:
            stop_spinner()
        return results[:limit]
