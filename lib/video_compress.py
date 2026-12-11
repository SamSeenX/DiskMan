import os
import json
import shutil
import subprocess
import threading

try:
    from lib.image_compress import EXCLUDED_DIR_NAMES, copy_creation_time_macos
except ImportError:  # imported as a top-level module from within lib/
    from image_compress import EXCLUDED_DIR_NAMES, copy_creation_time_macos

VIDEO_EXTENSIONS = {
    '.mp4', '.mov', '.mkv', '.webm', '.avi', '.m4v', '.ts', '.mts', '.m2ts',
    '.flv', '.wmv', '.mpg', '.mpeg', '.3gp', '.ogv',
}

CONTAINER_EXTENSIONS = {'mp4': '.mp4', 'mov': '.mov', 'mkv': '.mkv', 'webm': '.webm'}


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


def probe_video(filepath):
    """ffprobe the file; returns {'width', 'height', 'video_codec', 'audio_codec'} or None.

    width/height/audio_codec are None when absent. Attached pictures (cover
    art) don't count as a video stream. Returns None if ffprobe fails.
    """
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-print_format', 'json',
             '-show_streams', '-show_format', filepath],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
    except Exception:
        return None

    info = {'width': None, 'height': None, 'video_codec': None, 'audio_codec': None}
    for stream in data.get('streams', []):
        codec_type = stream.get('codec_type')
        if codec_type == 'video' and stream.get('disposition', {}).get('attached_pic') != 1:
            if info['video_codec'] is None:
                info['video_codec'] = stream.get('codec_name')
                try:
                    info['width'] = int(stream.get('width') or 0) or None
                except (TypeError, ValueError):
                    info['width'] = None
                try:
                    info['height'] = int(stream.get('height') or 0) or None
                except (TypeError, ValueError):
                    info['height'] = None
        elif codec_type == 'audio' and info['audio_codec'] is None:
            info['audio_codec'] = stream.get('codec_name')
    return info


def _video_codec_args(container, crf):
    if container == 'webm':
        # VP9 CRF mode requires -b:v 0.
        return ['-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', str(crf),
                '-deadline', 'good', '-pix_fmt', 'yuv420p']
    return ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', str(crf), '-preset', 'medium']


def _audio_args(container, audio, audio_codec):
    """ffmpeg audio args: drop, or copy where the container accepts the codec
    (re-encode to a compatible codec otherwise, e.g. PCM audio in an mp4)."""
    if audio == 'drop' or audio_codec is None:
        return ['-an']
    if container == 'mkv':
        return ['-c:a', 'copy']
    if container == 'webm':
        if audio_codec in ('opus', 'vorbis'):
            return ['-c:a', 'copy']
        return ['-c:a', 'libopus', '-b:a', '128k']
    # mp4 / mov
    if audio_codec == 'aac':
        return ['-c:a', 'copy']
    return ['-c:a', 'aac', '-b:a', '160k']


def _build_ffmpeg_cmd(ffmpeg, filepath, temp_out, container, crf, audio, info, max_width):
    cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', filepath]
    cmd += _video_codec_args(container, crf)
    if max_width and info['width'] and info['width'] > max_width:
        # -2 keeps the scaled height even, which yuv420p requires; the comma
        # inside min() must be escaped, it separates filters in filtergraph syntax.
        cmd += ['-vf', f'scale=min({max_width}\\,iw):-2']
    cmd += _audio_args(container, audio, info['audio_codec'])
    if container in ('mp4', 'mov'):
        cmd += ['-movflags', '+faststart']
    # The temp name ends in .tmp (unique per worker), so name the muxer explicitly.
    muxer = {'mp4': 'mp4', 'mov': 'mov', 'mkv': 'matroska', 'webm': 'webm'}.get(container, 'mp4')
    cmd += ['-f', muxer, temp_out]
    return cmd


def compress_single_video(filepath, container, crf, audio='copy', save_style='o',
                          compression_root=None, max_width=0, dry_run=False):
    """Compress one video to a temp file first; only commit if the result is smaller.

    Returns (success, saved_bytes, reason) with reason in
    'ok' | 'not_smaller' | 'backup_exists' | 'output_exists' | 'collision'
    | 'no_video' | 'no_ffmpeg' | 'error'.
    A pre-existing backup or output file is never overwritten or deleted.

    `max_width` > 0 downscales wider videos to that width (0 keeps original size).
    `audio` is 'copy' (keep, re-encoded only if the container can't hold the
    codec) or 'drop'. `dry_run` changes nothing on disk.
    """
    container = container.lower()
    temp_out = None
    try:
        ffmpeg = shutil.which('ffmpeg')
        if ffmpeg is None or shutil.which('ffprobe') is None:
            return False, 0, 'no_ffmpeg'

        parent_dir = os.path.dirname(filepath)
        filename = os.path.basename(filepath)
        stat = os.stat(filepath)
        orig_size = stat.st_size

        info = probe_video(filepath)
        if info is None:
            return False, 0, 'error'
        if info['video_codec'] is None:
            return False, 0, 'no_video'

        ext = CONTAINER_EXTENSIONS.get(container, '.mp4')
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
            # Same guards as images: never clobber a backup or a different file
            # already sitting at the output path.
            if os.path.exists(backup_path):
                return False, 0, 'backup_exists'
            if os.path.realpath(out_filepath) != os.path.realpath(filepath) and os.path.exists(out_filepath):
                return False, 0, 'collision'
        else:  # save_style == 'c': keep original, save compressed copy in container subfolder
            target_dir = os.path.join(parent_dir, container)
            out_filepath = os.path.join(target_dir, base_name_no_ext + ext)
            if os.path.exists(out_filepath):
                return False, 0, 'output_exists'

        # Unique per process/thread so parallel workers never share a temp path.
        # The temp carries the output extension so ffmpeg infers the muxer.
        temp_out = os.path.join(parent_dir, f"{base_name_no_ext}{ext}.{os.getpid()}.{threading.get_ident()}.tmp")
        cmd = _build_ffmpeg_cmd(ffmpeg, filepath, temp_out, container, crf, audio, info, max_width)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not os.path.exists(temp_out):
            return False, 0, 'error'

        temp_size = os.path.getsize(temp_out)
        if temp_size >= orig_size:
            return False, 0, 'not_smaller'

        if dry_run:
            # Preview only: temp is removed by the finally block, nothing committed.
            return True, (orig_size - temp_size), 'ok'

        if save_style == 'o':
            # Re-check right before creating the backup; encoding first means
            # a not-smaller result never creates (or deletes) any backup at all.
            if os.path.exists(backup_path):
                return False, 0, 'backup_exists'
            os.makedirs(originals_dir, exist_ok=True)
            shutil.copy2(filepath, backup_path)
            if os.path.realpath(filepath) != os.path.realpath(out_filepath) and os.path.exists(filepath):
                os.remove(filepath)
            os.replace(temp_out, out_filepath)
            temp_out = None
            timestamp_src = backup_path
        else:
            if os.path.exists(out_filepath):
                return False, 0, 'output_exists'
            os.makedirs(target_dir, exist_ok=True)
            os.replace(temp_out, out_filepath)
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
    """Unpack a plain tuple for worker pools:
    (filepath, container, crf, audio, save_style, compression_root, max_width, dry_run).
    Top-level so it stays picklable if a process pool is ever used.
    """
    filepath, container, crf, audio, save_style, compression_root, max_width, dry_run = task
    return compress_single_video(
        filepath, container, crf, audio=audio,
        save_style=save_style, compression_root=compression_root,
        max_width=max_width, dry_run=dry_run,
    )
