"""Shared server state and small helpers for the web dashboard."""
import os
import threading

# Reference to the cache will be set when server starts
_cache = None
_current_dir = None
# Per-session token required on POST endpoints (set in start_dashboard).
_auth_token = None
# Paths currently being scanned in the background (see get_folder_data).
_scanning = set()
_scanning_lock = threading.Lock()


def _background_scan(path):
    """Scan path in a daemon thread; clear the in-progress marker when done."""
    try:
        _cache.scan_directory_tree(path)
    except Exception:
        pass
    finally:
        with _scanning_lock:
            _scanning.discard(path)


def _start_background_scan(path):
    """Start one background scan per path (no duplicates)."""
    with _scanning_lock:
        if path in _scanning:
            return
        _scanning.add(path)
    threading.Thread(target=_background_scan, args=(path,), daemon=True).start()


def _is_within(path, root):
    """True if path is root or inside it (prefix-safe: /a/bc is not in /a/b)."""
    return bool(root) and (path == root or path.startswith(root + os.sep))


def _contained_path(path):
    """Realpath of path if it is inside the current scan root, else None."""
    if not path or not _cache:
        return None
    root = _cache.get_scan_root()
    if not root:
        return None
    real = os.path.realpath(path)
    return real if _is_within(real, os.path.realpath(root)) else None


def _int_param(params, name, default):
    """Parse a query parameter as int, falling back to the default."""
    try:
        return int(params.get(name, [str(default)])[0])
    except (ValueError, TypeError):
        return default


def _is_cache_folder(path):
    """True if path is one of the known system cache folders."""
    if not path:
        return False
    from ..system_cache import get_cache_paths, expand_path
    real = os.path.realpath(path)
    return any(real == os.path.realpath(expand_path(t)) for t, _ in get_cache_paths())


def _stream_range(src, dst, length, chunk_size=64 * 1024):
    """Copy at most `length` bytes from src to dst in chunks (memory stays flat)."""
    while length > 0:
        chunk = src.read(min(chunk_size, length))
        if not chunk:
            break
        dst.write(chunk)
        length -= len(chunk)
