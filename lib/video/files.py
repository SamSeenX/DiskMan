"""Video file discovery and the worker-pool task unpacker."""
import os
import shutil

try:
    from lib.image_compress import EXCLUDED_DIR_NAMES
except ImportError:  # imported as a top-level module from within lib/
    from image_compress import EXCLUDED_DIR_NAMES

VIDEO_EXTENSIONS = {
    '.mp4', '.mov', '.mkv', '.webm', '.avi', '.m4v', '.ts', '.mts', '.m2ts',
    '.flv', '.wmv', '.mpg', '.mpeg', '.3gp', '.ogv',
}

CONTAINER_EXTENSIONS = {'mp4': '.mp4', 'mov': '.mov', 'mkv': '.mkv', 'webm': '.webm'}

_VIDEOTOOLBOX_CACHE = {}


def is_video_file(path):
    """Checks if the file extension corresponds to a supported video type."""
    ext = os.path.splitext(path)[1].lower()
    return ext in VIDEO_EXTENSIONS


def gather_videos(directory, recursive=False):
    """Gathers all video file paths from a directory, excluding tool-created dirs."""
    videos = []
    try:
        if recursive:
            for root, dirs, files in os.walk(directory):
                # Prune tool-created dirs (originals backups, container outputs)
                # at any depth, so re-runs don't recompress our own output.
                dirs[:] = [d for d in dirs if d not in EXCLUDED_DIR_NAMES]
                for f in files:
                    p = os.path.join(root, f)
                    if is_video_file(p):
                        videos.append(os.path.realpath(p))
        else:
            for entry in os.scandir(directory):
                if entry.is_file() and is_video_file(entry.path):
                    videos.append(os.path.realpath(entry.path))
    except Exception:
        pass
    return videos


def ffmpeg_available():
    """True when both ffmpeg and ffprobe are on PATH."""
    return shutil.which('ffmpeg') is not None and shutil.which('ffprobe') is not None



def compress_task(task):
    """Unpack a plain tuple for worker pools:
    (filepath, container, crf, audio, save_style, compression_root, max_width,
    dry_run[, codec, sizing, target_pct[, allow_larger]]).
    The trailing items are optional for backward compatibility with older
    8-tuples. Top-level so it stays picklable if a process pool is ever used.
    """
    task = tuple(task) + ('avc', 'crf', 75, False)
    (filepath, container, crf, audio, save_style, compression_root, max_width,
     dry_run, codec, sizing, target_pct, allow_larger) = task[:12]
    return compress_single_video(
        filepath, container, crf, audio=audio,
        save_style=save_style, compression_root=compression_root,
        max_width=max_width, dry_run=dry_run,
        codec=codec, sizing=sizing, target_pct=target_pct,
        allow_larger=allow_larger,
    )
