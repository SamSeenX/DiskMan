"""POST actions: rescan, open, delete, clear cache."""
import os

from . import state


def do_rescan(path):
    """Trigger a rescan of the given path."""
    if not state._cache:
        return False, "Cache not initialized"

    try:
        state._cache.scan_directory_tree(path)
        return True, "Scan complete"
    except Exception as e:
        return False, str(e)


def do_open(path):
    """Open item in Finder."""
    from ..utils import open_file_explorer

    if not os.path.exists(path):
        return False, "Path not found"

    try:
        open_file_explorer(path, os.path.basename(path))
        return True, "Opened in Finder"
    except Exception as e:
        return False, str(e)


def do_delete(path):
    """Move item to trash."""
    from ..file_operations import delete_item, remove_from_cache

    if not os.path.exists(path):
        return False, "Path not found"

    success, msg = delete_item(path, use_trash=True)
    if success:
        remove_from_cache(path)

    return success, msg


def do_clear_cache(path):
    """Clear a cache folder."""
    from ..system_cache import clear_folder

    if not os.path.exists(path):
        return False, "Path not found", 0

    return clear_folder(path)
