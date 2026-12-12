"""Thumbnail rendering and on-disk cache for the dashboard."""
import hashlib
import io
import os
import threading

# Disk cache for generated thumbnails (keyed by path + mtime).
THUMB_DIR = os.path.join(os.path.expanduser('~'), '.diskman', 'thumbs')
THUMB_MAX = 400


def _render_thumbnail(file_path):
    """JPEG thumbnail bytes for file_path, or None when it can't be rendered."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(file_path) as img:
            img.thumbnail((THUMB_MAX, THUMB_MAX))
            if img.mode != 'RGB':
                img = img.convert('RGB')
            out = io.BytesIO()
            img.save(out, 'JPEG', quality=85)
            return out.getvalue()
    except Exception:
        return None  # SVG, corrupt image, etc. - stream the original instead.


def _cached_thumbnail(file_path):
    """Cached JPEG thumbnail for file_path, or None.

    Keyed by realpath + mtime + size under THUMB_DIR, so a changed file
    regenerates and unchanged files render once across requests.
    """
    try:
        st = os.stat(file_path)
    except OSError:
        return None
    key = f'{os.path.realpath(file_path)}|{st.st_mtime_ns}|{st.st_size}'
    cache_path = os.path.join(
        THUMB_DIR, hashlib.sha1(key.encode()).hexdigest() + '.jpg')
    try:
        with open(cache_path, 'rb') as f:
            return f.read()
    except OSError:
        pass
    data = _render_thumbnail(file_path)
    if data is None:
        return None
    try:
        os.makedirs(THUMB_DIR, exist_ok=True)
        tmp = f'{cache_path}.{os.getpid()}.{threading.get_ident()}.tmp'
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, cache_path)
    except OSError:
        pass  # Cache is best-effort; still serve the rendered bytes.
    return data
