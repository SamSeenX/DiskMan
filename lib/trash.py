"""Trash-aware deletion of files and directories."""
import os
import shutil

from .utils import start_spinner, stop_spinner

try:
    from send2trash import send2trash
    TRASH_AVAILABLE = True
except ImportError:
    TRASH_AVAILABLE = False


def delete_item(item_path, use_trash=True):
    """Delete a file or directory.
    
    Args:
        item_path: Path to delete
        use_trash: If True, move to trash (if available). If False, permanent delete.
    
    Returns:
        tuple: (success: bool, message: str)
    """
    try:
        name = os.path.basename(item_path)
        is_dir = os.path.isdir(item_path)
        
        if use_trash and TRASH_AVAILABLE:
            start_spinner(f"Moving to Trash: {name}...")
            send2trash(item_path)
            stop_spinner()
            return True, "Moved to Trash"
        else:
            if is_dir:
                start_spinner(f"Permanently deleting directory: {name}...")
                shutil.rmtree(item_path)
            else:
                start_spinner(f"Permanently deleting file: {name}...")
                os.remove(item_path)
            stop_spinner()
            return True, "Permanently deleted"
    except Exception as e:
        stop_spinner()
        return False, str(e)
