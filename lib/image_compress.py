import os
import sys
import platform
import subprocess
import time
from datetime import datetime
import shutil
import curses
import threading

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff'}

# Directory names created by this tool (backups and c-mode outputs); never
# descend into them during a recursive scan, or a re-run would recompress
# its own backups/outputs. Only applies to subdirectories: pointing the
# tool directly at such a folder still scans that folder itself.
# (jpeg/webp = image c-mode outputs, mp4/webm/mkv = video c-mode outputs.)
EXCLUDED_DIR_NAMES = {'originals', 'jpeg', 'webp', 'mp4', 'webm', 'mkv'}


def default_workers():
    """Parallel workers for media compression unless the user chose a value.

    Media work is largely spent in native encoders, so a few parallel jobs
    help; more than four mostly adds memory pressure.
    """
    return max(1, min(4, os.cpu_count() or 1))


def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f"{n:.0f} {unit}" if unit == 'B' else f"{n:.1f} {unit}"
        n /= 1024


def _notify_progress(progress_callback, stage, percent, detail):
    """Report progress to the UI; a broken callback must never break a save."""
    if progress_callback is None:
        return
    try:
        progress_callback(stage, percent, detail)
    except Exception:
        pass

SCANNING_MESSAGES = [
    (0, "Starting up... 🚀"),
    (1, "Counting your files... 🧛"),
    (2, "Still working... 😊"),
    (3, "This folder is bigger than expected..."),
    (4, "Wow, you really have a lot of stuff..."),
    (5, "Did you ever delete anything? 🤔"),
    (7, "I've seen smaller hard disks..."),
    (10, "Making coffee while we wait... ☕"),
    (15, "Maybe time for a snack break? 🍕"),
    (20, "I'm not stuck, it's just... you have too many files! 😅"),
    (30, "Still going... you might want to sit down 🪑"),
    (40, "This is taking forever. Literally. ⏳"),
    (50, "I'm starting to question my life choices... 🤷"),
    (60, "We're still friends, right? 🥺")
]


def get_funny_loading_message(start_time):
    if start_time is None:
        return ""
    elapsed = int(time.time() - start_time)
    message = SCANNING_MESSAGES[0][1]
    for t, msg in SCANNING_MESSAGES:
        if elapsed >= t:
            message = msg
    return message


def is_image_file(path):
    """Checks if the file extension corresponds to a supported image type."""
    ext = os.path.splitext(path)[1].lower()
    return ext in IMAGE_EXTENSIONS


def gather_images(directory, recursive=False):
    """Gathers all image file paths from a directory, excluding originals backups."""
    images = []
    try:
        if recursive:
            for root, dirs, files in os.walk(directory):
                # Prune tool-created dirs (originals backups, jpeg/webp outputs)
                # at any depth, so re-runs don't recompress our own output.
                dirs[:] = [d for d in dirs if d not in EXCLUDED_DIR_NAMES]
                for f in files:
                    p = os.path.join(root, f)
                    if is_image_file(p):
                        images.append(os.path.realpath(p))
        else:
            for entry in os.scandir(directory):
                if entry.is_file() and is_image_file(entry.path):
                    images.append(os.path.realpath(entry.path))
    except Exception:
        pass
    return images


def get_creation_time(path):
    """Retrieves file creation time (st_birthtime on macOS/BSD, st_mtime on others)."""
    try:
        stat = os.stat(path)
        return getattr(stat, 'st_birthtime', stat.st_mtime)
    except Exception:
        return 0


def copy_creation_time_macos(src_path, dst_path):
    """Copies creation and modification dates to output file using macOS SetFile."""
    if platform.system() == 'Darwin':
        try:
            stat = os.stat(src_path)
            birthtime = getattr(stat, 'st_birthtime', None)
            if birthtime:
                dt = datetime.fromtimestamp(birthtime)
                date_str = dt.strftime("%m/%d/%Y %H:%M:%S")
                # Set creation date
                subprocess.run(["SetFile", "-d", date_str, dst_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                # Set modification date
                mod_str = datetime.fromtimestamp(stat.st_mtime).strftime("%m/%d/%Y %H:%M:%S")
                subprocess.run(["SetFile", "-m", mod_str, dst_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass


def check_and_install_pillow(stdscr, safe_addstr_fn):
    """Verifies Pillow library exists, installing it via pip if missing."""
    try:
        import PIL
        from PIL import Image
        return True
    except ImportError:
        height, width = stdscr.getmaxyx()
        stdscr.attron(curses.A_BOLD)
        safe_addstr_fn(height - 3, 2, "📦 Pillow missing. Installing Pillow library via pip... Please wait...", curses.color_pair(4))
        stdscr.attroff(curses.A_BOLD)
        stdscr.refresh()

        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "Pillow"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            import PIL
            from PIL import Image
            return True
        except Exception:
            return False


def _extract_exif_icc(img, drop_tags=(274, 513, 514)):
    """Capture EXIF and ICC profile for re-saving.

    Orientation (274) and thumbnail offset/length (513, 514) tags are dropped:
    pixels have already been transposed, so keeping them would double-rotate
    the image (or point at stale thumbnail data) in EXIF-aware viewers.
    Callers that resized the image also pass 256/257 (width/height), since
    the stored dimensions would no longer match the pixels.
    """
    icc_profile = img.info.get('icc_profile')
    exif_bytes = None
    try:
        exif = img.getexif()
        if exif:
            for tag in drop_tags:
                exif.pop(tag, None)
            exif_bytes = exif.tobytes()
    except Exception:
        exif_bytes = None
    return exif_bytes, icc_profile


def _resize_to_max_width(img, max_width):
    """Downscale (never upscale) so width <= max_width, preserving aspect. Returns (img, resized)."""
    if not max_width or max_width <= 0:
        return img, False
    width, height = img.size
    if width <= max_width:
        return img, False
    from PIL import Image
    resample = getattr(Image, 'Resampling', Image).LANCZOS
    new_height = max(1, int(round(height * max_width / width)))
    return img.resize((max_width, new_height), resample), True


def _prepare_for_save(img, out_format):
    """Flatten alpha onto white for JPEG; plain convert('RGB') composites transparency on black."""
    if out_format == 'jpeg' and img.mode in ('RGBA', 'LA', 'P'):
        from PIL import Image
        rgba = img.convert('RGBA')
        background = Image.new('RGB', rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return img


def _save_kwargs(out_format, quality, img_mode, exif_bytes, icc_profile):
    """Pillow save options: optimisation flags on top of format+quality, metadata preserved when present."""
    kwargs = {'format': out_format.upper(), 'quality': quality}
    if out_format == 'jpeg':
        kwargs.update({'optimize': True, 'progressive': True})
        if img_mode == 'RGB':
            kwargs['subsampling'] = 2
    else:
        kwargs['method'] = 6
    if exif_bytes:
        kwargs['exif'] = exif_bytes
    if icc_profile:
        kwargs['icc_profile'] = icc_profile
    return kwargs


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


def compress_task(task):
    """Unpack a plain tuple for worker pools: (filepath, out_format, quality, save_style, compression_root, max_width, dry_run).

    Top-level (not a closure/lambda) so it stays picklable if a process pool
    is ever used; currently called from a thread pool.
    """
    filepath, out_format, quality, save_style, compression_root, max_width, dry_run = task
    return compress_single_image(
        filepath, out_format, quality,
        save_style=save_style, compression_root=compression_root,
        max_width=max_width, dry_run=dry_run,
    )
