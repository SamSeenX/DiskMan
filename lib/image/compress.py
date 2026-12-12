"""Single-image compression: encode to a temp file, commit only if smaller."""
import os
import shutil
import threading

from .defaults import _fmt_bytes, _notify_progress
from .files import copy_creation_time_macos
from .operations import _extract_exif_icc, _prepare_for_save, _resize_to_max_width, _save_kwargs


def compress_single_image(filepath, out_format, quality, save_style='o', compression_root=None,
                          max_width=0, dry_run=False, progress_callback=None):
    """Compress one image to a temp file first; only commit if the result is smaller.

    Returns (success, saved_bytes, reason) with reason in
    'ok' | 'not_smaller' | 'backup_exists' | 'output_exists' | 'collision' | 'animated' | 'error'.
    A pre-existing backup or output file is never overwritten or deleted.

    `max_width` > 0 downscales wider images to that width (0 keeps original size).
    `dry_run` changes nothing on disk: it returns (True, would_save_bytes, 'ok')
    for images that would compress, so callers can preview totals.
    """
    from PIL import Image, ImageOps

    out_format = out_format.lower()
    temp_out = None
    try:
        parent_dir = os.path.dirname(filepath)
        filename = os.path.basename(filepath)
        stat = os.stat(filepath)
        orig_size = stat.st_size

        ext = '.jpg' if out_format == 'jpeg' else '.webp'
        base_name_no_ext = os.path.splitext(filename)[0]

        backup_path = None
        originals_dir = None
        target_dir = None
        if save_style == 'o':
            if compression_root:
                rel_dir = os.path.relpath(parent_dir, compression_root)
                if rel_dir == '.':
                    originals_dir = os.path.join(compression_root, "originals")
                else:
                    originals_dir = os.path.join(compression_root, "originals", rel_dir)
            else:
                originals_dir = os.path.join(parent_dir, "originals")
            backup_path = os.path.join(originals_dir, filename)
            out_filepath = os.path.join(parent_dir, base_name_no_ext + ext)
            # Skip rather than ever overwrite an existing backup (a re-run must
            # not clobber the only true original), or a different file that
            # already occupies the output path (e.g. photo.jpg next to photo.png).
            if os.path.exists(backup_path):
                return False, 0, 'backup_exists'
            if os.path.realpath(out_filepath) != os.path.realpath(filepath) and os.path.exists(out_filepath):
                return False, 0, 'collision'
        else:  # save_style == 'c': keep original, save compressed copy in jpeg/webp subfolder
            target_dir = os.path.join(parent_dir, 'jpeg' if out_format == 'jpeg' else 'webp')
            out_filepath = os.path.join(target_dir, base_name_no_ext + ext)
            if os.path.exists(out_filepath):
                return False, 0, 'output_exists'

        # Unique per process/thread so parallel workers never share a temp path.
        temp_out = os.path.join(parent_dir, f"{base_name_no_ext}{ext}.{os.getpid()}.{threading.get_ident()}.tmp")
        with Image.open(filepath) as img:
            if getattr(img, 'is_animated', False):
                return False, 0, 'animated'
            _notify_progress(progress_callback, 'reading', None,
                             f"{img.size[0]}×{img.size[1]} · {_fmt_bytes(orig_size)}")
            img = ImageOps.exif_transpose(img)
            img, resized = _resize_to_max_width(img, max_width)
            drop_tags = (274, 513, 514, 256, 257) if resized else (274, 513, 514)
            exif_bytes, icc_profile = _extract_exif_icc(img, drop_tags=drop_tags)
            img = _prepare_for_save(img, out_format)
            _notify_progress(progress_callback, 'saving', None,
                             f"{img.size[0]}×{img.size[1]} · {out_format.upper()} q{quality}"
                             + (f" · resized to {max_width}px" if resized else ""))
            img.save(temp_out, **_save_kwargs(out_format, quality, img.mode, exif_bytes, icc_profile))

        temp_size = os.path.getsize(temp_out)
        if temp_size >= orig_size:
            return False, 0, 'not_smaller'
        _notify_progress(progress_callback, 'done', 100.0,
                         f"{_fmt_bytes(orig_size)} → {_fmt_bytes(temp_size)}")

        if dry_run:
            # Preview only: temp is removed by the finally block, nothing committed.
            return True, (orig_size - temp_size), 'ok'

        if save_style == 'o':
            # Re-check right before creating the backup; compressing first means
            # a not-smaller result never creates (or deletes) any backup at all.
            if os.path.exists(backup_path):
                return False, 0, 'backup_exists'
            os.makedirs(originals_dir, exist_ok=True)
            shutil.copy2(filepath, backup_path)
            if os.path.realpath(filepath) != os.path.realpath(out_filepath) and os.path.exists(filepath):
                os.remove(filepath)
            shutil.move(temp_out, out_filepath)
            temp_out = None
            timestamp_src = backup_path
        else:
            if os.path.exists(out_filepath):
                return False, 0, 'output_exists'
            os.makedirs(target_dir, exist_ok=True)
            shutil.move(temp_out, out_filepath)
            temp_out = None
            timestamp_src = filepath

        os.utime(out_filepath, (stat.st_atime, stat.st_mtime))
        copy_creation_time_macos(timestamp_src, out_filepath)
        return True, (orig_size - temp_size), 'ok'
    except Exception:
        return False, 0, 'error'
    finally:
        if temp_out and os.path.exists(temp_out):
            try:
                os.remove(temp_out)
            except Exception:
                pass
