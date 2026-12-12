"""Directory size helpers.

One `du` pass returns the size of a directory *and every subdirectory*,
so navigating deeper never re-walks the same bytes.
"""
import os
import shutil
import subprocess

HAS_DU = shutil.which('du') is not None


def _parse_du(output):
    """Parse `du -k` output into {path: bytes}."""
    sizes = {}
    for line in output.splitlines():
        raw_size, sep, path = line.partition('\t')
        if not sep:
            continue
        try:
            sizes[path] = int(raw_size) * 1024
        except ValueError:
            continue
    return sizes


def _walk_sizes(path):
    """Python fallback: post-order walk collecting per-directory sizes."""
    sizes = {}
    stack = [(path, False)]
    while stack:
        current, expanded = stack.pop()
        if expanded:
            total = 0
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                total += sizes.get(entry.path, 0)
                            elif not entry.is_symlink():
                                total += entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            pass
            except OSError:
                pass
            sizes[current] = total
            continue
        stack.append((current, True))
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((entry.path, False))
        except OSError:
            pass
    return sizes


def get_dir_sizes(path):
    """Return {directory: size} for path and all its subdirectories.

    A single `du -k` pass fills the whole subtree. Partial output is still
    useful (du exits non-zero on unreadable entries but prints what it saw),
    so the Python fallback only runs when du produced nothing at all.
    """
    path = os.path.abspath(path)
    if HAS_DU:
        try:
            proc = subprocess.run(['du', '-k', path], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True)
            sizes = _parse_du(proc.stdout)
            if path in sizes:
                return sizes
        except Exception:
            pass
    return _walk_sizes(path)


def get_single_dir_size(path):
    """Size of a single directory, for callers that only need the total."""
    sizes = get_dir_sizes(path)
    return sizes.get(os.path.abspath(path), 0)
