"""Filesystem helpers: sizes and hidden-file detection."""
import os


def get_size(path):
    """Calculate the size of a file or directory."""
    if os.path.isfile(path):
        return os.path.getsize(path)

    total_size = 0
    for dirpath, _, filenames in os.walk(path):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            if not os.path.islink(fp):  # Skip symbolic links
                try:
                    total_size += os.path.getsize(fp)
                except (OSError, PermissionError):
                    pass  # Skip files that can't be accessed
    return total_size


def is_hidden(path):
    """Check if a file or directory is hidden."""
    name = os.path.basename(path)

    # Unix/Mac hidden files start with a dot
    if name.startswith('.'):
        return True

    # Windows hidden files have the hidden attribute
    if os.name == 'nt':
        try:
            import ctypes
            attrs = ctypes.windll.kernel32.GetFileAttributesW(path)
            if attrs != -1:  # -1 is returned on error
                return bool(attrs & 2)  # 2 is the hidden attribute
        except (AttributeError, ImportError, OSError):
            pass

    return False
