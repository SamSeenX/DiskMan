"""Duplicate detection for a DirectoryCache, mixed into it in lib/cache.py."""
import hashlib

from .utils import start_spinner, stop_spinner, update_spinner_folder


def _file_hash(path, max_bytes=None):
    """BLAKE2b hash of a file (or its first max_bytes); None if unreadable."""
    digest = hashlib.blake2b()
    try:
        with open(path, 'rb') as f:
            remaining = max_bytes
            while remaining is None or remaining > 0:
                chunk = f.read(65536 if remaining is None else min(65536, remaining))
                if not chunk:
                    break
                digest.update(chunk)
                if remaining is not None:
                    remaining -= len(chunk)
    except (OSError, PermissionError):
        return None
    return digest.hexdigest()


class CacheDuplicatesMixin:
    """Duplicate finder for DirectoryCache."""

    def find_duplicates(self, dir_path=None, min_size=1024, cancel_event=None):
        """Find potential duplicate files by size, then verify with hash.

        Args:
            dir_path: Directory to search (defaults to scan_root)
            min_size: Minimum file size to consider (default 1KB)
            cancel_event: threading.Event; checked between hash groups

        Returns sorted by wasted space (largest first).
        """
        target = dir_path or self.scan_root
        if not target:
            return []

        start_spinner("Finding duplicates...")

        # Group by size under the lock (cheap dict ops only); hashing runs
        # outside it so background workers are not blocked for minutes.
        size_groups = {}
        with self.sizes_lock:
            for path, size in self.sizes.items():
                if path.startswith(target) and size >= min_size:
                    # Only consider files, not directories
                    if path not in self.cache:  # Not a directory
                        if size not in size_groups:
                            size_groups[size] = []
                        size_groups[size].append(path)

        # Only keep groups with potential duplicates
        potential_dups = {k: v for k, v in size_groups.items() if len(v) > 1}

        duplicates = []
        total_groups = len(potential_dups)
        processed = 0

        for size, paths in potential_dups.items():
            if cancel_event is not None and cancel_event.is_set():
                break
            processed += 1
            update_spinner_folder(f"Checking {processed}/{total_groups} groups")

            # Quick pass: hash the first 64KB of each file
            quick_groups = {}
            for path in paths:
                file_hash = _file_hash(path, max_bytes=65536)
                if file_hash is not None:
                    quick_groups.setdefault(file_hash, []).append(path)

            # Same size and same first 64KB is not proof of a duplicate -
            # verify each candidate group with a full-file hash.
            for quick_paths in quick_groups.values():
                if len(quick_paths) < 2:
                    continue
                full_groups = {}
                for path in quick_paths:
                    file_hash = _file_hash(path)
                    if file_hash is not None:
                        full_groups.setdefault(file_hash, []).append(path)

                for hash_paths in full_groups.values():
                    if len(hash_paths) > 1:
                        wasted = size * (len(hash_paths) - 1)
                        duplicates.append({
                            'size': size,
                            'files': hash_paths,
                            'wasted': wasted,
                            'count': len(hash_paths)
                        })

        # Sort by wasted space (largest first)
        duplicates.sort(key=lambda x: x['wasted'], reverse=True)

        stop_spinner()
        return duplicates
