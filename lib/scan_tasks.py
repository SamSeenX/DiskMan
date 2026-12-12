"""Applying finished background size calculations to the directory cache."""
import os


class ScanTaskMixin:
    """Methods used by CursesDirectoryCache workers when a du pass finishes.

    The host class provides: sizes, cache, scan_root, calculating_dirs,
    calculating_dirs_lock, cache_updated(_lock), scan_start_time, scan_db.
    """

    def _finish_task(self, p, subtree):
        sz = subtree.get(p, 0)
        with self.sizes_lock:
            for d, s in subtree.items():
                self.sizes[d] = s
        with self.calculating_dirs_lock:
            for d in subtree:
                self.calculating_dirs.discard(d)
            self.calculating_dirs.discard(p)
            if not self.calculating_dirs:
                self.scan_start_time = None
        self._refresh_lists(p, subtree, sz)

    def _refresh_lists(self, p, subtree, sz):
        target_dir = os.path.dirname(p)
        # Lock order is always cache_updated -> sizes (see _finish_task).
        with self.cache_updated_lock, self.sizes_lock:
            changed_visible = False
            # Refresh cached listings inside the subtree: -1 placeholders
            # become real and stale values are replaced.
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
            # Update p in its parent's listing; re-sum the visible total
            # (folding a delta could double-count a du-authoritative total).
            curr_items = self.cache.get(target_dir)
            if curr_items:
                for i, (name, size, is_dir, is_hid, mtime) in enumerate(curr_items):
                    if os.path.join(target_dir, name) == p:
                        curr_items[i] = (name, sz, is_dir, is_hid, mtime)
                        if target_dir == self.scan_root:
                            self.sizes[target_dir] = sum(
                                s for _, s, _, _, _ in curr_items if s >= 0)
                            changed_visible = True
                        break
            if changed_visible:
                self.cache_updated = True  # direct assignment: lock is held

    def _persist_subtree(self, subtree):
        db = self.scan_db
        if db is None:
            return
        entries = {}
        for d in subtree:
            try:
                entries[d] = (os.stat(d).st_mtime, subtree[d])
            except OSError:
                continue
        db.save(entries)
