"""Image discovery, metadata helpers and the worker-pool task unpacker."""
import os
import platform
import subprocess
from datetime import datetime

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff'}

# Directory names created by this tool (backups and c-mode outputs); never
# descend into them during a recursive scan, or a re-run would recompress
# its own backups/outputs. Only applies to subdirectories: pointing the
# tool directly at such a folder still scans that folder itself.
# (jpeg/webp = image c-mode outputs, mp4/webm/mkv = video c-mode outputs.)
EXCLUDED_DIR_NAMES = {'originals', 'jpeg', 'webp', 'mp4', 'webm', 'mkv'}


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
