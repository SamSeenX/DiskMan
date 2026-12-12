"""Statistics, largest files, duplicates and cache folders for the API."""
import os

import humanize

from . import state


def get_stats():
    """Get overall scan statistics."""
    if not state._cache:
        return None

    scan_root = state._cache.get_scan_root()
    if not scan_root:
        return None

    # Count all files and folders
    total_files = 0
    total_folders = 0

    # Each entry appears exactly once in its parent's list, so counting
    # entries is safe - but summing every entry's size would count a
    # subtree once as a directory entry and again as its children.
    for dir_path, items in state._cache.cache.items():
        for name, size, is_dir, is_hidden, mtime in items:
            if is_dir:
                total_folders += 1
            else:
                total_files += 1

    # The maintained scan-root total already includes everything below it
    total_size = state._cache.sizes.get(scan_root)
    if total_size is None:
        total_size = sum(item[1] for item in state._cache.cache.get(scan_root, []) if item[1] >= 0)

    return {
        'scan_root': scan_root,
        'scan_root_name': os.path.basename(scan_root) or scan_root,
        'total_size': total_size,
        'total_size_human': humanize.naturalsize(total_size),
        'file_count': total_files,
        'folder_count': total_folders
    }


def get_extensions(folder_path=None):
    """Get file extension breakdown for a specific folder."""
    if not state._cache:
        return []

    target_path = folder_path or state._cache.get_scan_root()
    if not target_path:
        return []

    stats = state._cache.get_extension_stats(target_path)
    total = sum(stats.values())

    result = []
    for ext, size in sorted(stats.items(), key=lambda x: x[1], reverse=True)[:15]:
        percentage = (size / total * 100) if total > 0 else 0
        result.append({
            'extension': ext or '(no ext)',
            'size': size,
            'size_human': humanize.naturalsize(size),
            'percentage': round(percentage, 1)
        })

    return result


def get_largest_files(folder_path=None, limit=20):
    """Get the largest files in a specific folder."""
    if not state._cache:
        return []

    files = state._cache.get_largest_files(dir_path=folder_path, limit=limit, show_progress=False)

    result = []
    for full_path, name, size, is_hidden, mtime, rel_path in files:
        result.append({
            'path': full_path,
            'name': name,
            'size': size,
            'size_human': humanize.naturalsize(size),
            'relative_path': rel_path,
            'mtime': mtime
        })

    return result


def get_duplicates():
    """Get duplicate files."""
    if not state._cache:
        return []

    dups = state._cache.find_duplicates()

    result = []
    for dup in dups:
        files = []
        for path in dup['files']:
            files.append({
                'path': path,
                'name': os.path.basename(path),
                'dir': os.path.dirname(path)
            })

        result.append({
            'files': files,
            'file_size': dup['size'],
            'file_size_human': humanize.naturalsize(dup['size']),
            'wasted_space': dup['wasted'],
            'wasted_space_human': humanize.naturalsize(dup['wasted']),
            'count': dup['count']
        })

    return result


def get_cache_folders():
    """Get system cache folders."""
    from ..system_cache import scan_cache_folders

    folders = scan_cache_folders()

    result = []
    for path, name, description, size, clearable in folders:
        result.append({
            'path': path,
            'name': name,
            'description': description,
            'size': size,
            'size_human': humanize.naturalsize(size),
            'clearable': clearable
        })

    return result
