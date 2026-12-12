"""Single-video compression: encode to a temp file, commit only if smaller."""
import os
import shutil
import threading

from ..image_compress import copy_creation_time_macos
from .codecs import _build_ffmpeg_cmd, _encoder_label, _normalize_encode_args, _videotoolbox_available
from .files import CONTAINER_EXTENSIONS
from .probe import probe_video
from .progress import _fmt_bytes, _fmt_clock, _notify
from .runner import _run_ffmpeg


def compress_single_video(filepath, container, crf, audio='copy', save_style='o',
                          compression_root=None, max_width=0, dry_run=False,
                          progress_callback=None, cancel_event=None,
                          codec='avc', sizing='crf', target_pct=75, allow_larger=False):
    """Compress one video to a temp file first; only commit if the result is smaller.

    With `allow_larger=True` a larger result is kept anyway (saved_bytes is
    then negative): the opt-in for compatibility re-encodes such as
    HEVC→H.264 for a TV, where the universal codec can legitimately come
    out bigger than an efficient HEVC source.

    Returns (success, saved_bytes, reason) with reason in
    'ok' | 'not_smaller' | 'backup_exists' | 'output_exists' | 'collision'
    | 'no_video' | 'no_ffmpeg' | 'cancelled' | 'error'.
    A pre-existing backup or output file is never overwritten or deleted.

    `max_width` > 0 downscales wider videos to that width (0 keeps original size).
    `audio` is 'copy' (keep, re-encoded only if the container can't hold the
    codec) or 'drop'. `dry_run` changes nothing on disk.
    `codec` is 'avc' (universal H.264), 'hevc' (smaller Mac/Apple-optimized
    encodes; some TVs/older devices cannot play them), or 'vp9' (forces a
    WebM container). `sizing` is 'crf' (use `crf`) or 'bitrate' (target
    `target_pct`% of the probed source video bitrate, never below a
    resolution-aware floor).
    `progress_callback(stage, percent, detail)` reports 'probing' info, live
    'encoding' percent (position/duration, speed, output size, ETA) and 'done'
    sizes. Setting `cancel_event` mid-encode aborts with reason 'cancelled'
    and the partial temp file is discarded.
    """
    container, codec, sizing, target_pct = _normalize_encode_args(
        container, codec, sizing, target_pct)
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

        probe_parts = []
        if info['width'] and info['height']:
            probe_parts.append(f"{info['width']}×{info['height']}")
        if info['video_codec']:
            probe_parts.append(info['video_codec'])
        probe_parts.append(_fmt_bytes(orig_size))
        if info.get('duration'):
            probe_parts.append(_fmt_clock(info['duration']))
        _notify(progress_callback, 'probing', None, ' · '.join(probe_parts))

        target_kbps = None
        if sizing == 'bitrate':
            src_video_kbps = int((info.get('video_bitrate') or 0) / 1000)
            if src_video_kbps <= 0 and info.get('duration') and orig_size:
                total_kbps = int(orig_size * 8 / info['duration'] / 1000)
                audio_kbps = int((info.get('audio_bitrate') or 0) / 1000)
                if info.get('audio_codec') and audio_kbps <= 0:
                    audio_kbps = 128
                src_video_kbps = max(1, total_kbps - audio_kbps)
            if src_video_kbps > 0:
                target_kbps = max(_min_bitrate_kbps(info),
                                  int(src_video_kbps * target_pct / 100))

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
        # Hardware acceleration is opportunistic: the matching macOS
        # VideoToolbox encoder when this ffmpeg offers it, otherwise (or if
        # the hardware encode fails to start/complete) the software encoder
        # for the chosen codec. WebM always stays VP9 software.
        hw_encoder = {'hevc': 'hevc_videotoolbox', 'avc': 'h264_videotoolbox'}.get(codec)
        use_hw = bool(hw_encoder) and container != 'webm' and _videotoolbox_available(ffmpeg, hw_encoder)
        attempts = (True, False) if use_hw else (False,)
        returncode = -1
        encode_cancelled = False
        encode_oversize = False
        for attempt_index, attempt_hw in enumerate(attempts):
            cmd = _build_ffmpeg_cmd(ffmpeg, filepath, temp_out, container, crf, audio,
                                    info, max_width, use_hw=attempt_hw, codec=codec,
                                    sizing=sizing, target_kbps=target_kbps)
            _notify(progress_callback, 'encoding', 0.0,
                    f"→ {container} {_encoder_label(container, crf, attempt_hw, codec=codec, sizing=sizing, target_kbps=target_kbps)}"
                    + (" · audio dropped" if audio == 'drop' else ""))
            returncode, encode_cancelled, encode_oversize = _run_ffmpeg(
                cmd, info.get('duration'), progress_callback, cancel_event,
                size_limit=None if allow_larger else orig_size)
            if encode_cancelled or (cancel_event is not None and cancel_event.is_set()):
                return False, 0, 'cancelled'
            if encode_oversize:
                # Output reached the input size before finishing, so this
                # attempt can never commit. A hardware oversize still gets
                # its one software attempt (same limit); a final oversize
                # is simply 'not smaller' — the temp is discarded below.
                if attempt_index < len(attempts) - 1:
                    continue
                return False, 0, 'not_smaller'
            if returncode == 0 and os.path.exists(temp_out):
                break
            # A failed hardware attempt falls through to the software retry;
            # ffmpeg's -y overwrites any partial temp on the next attempt.
        if returncode != 0 or not os.path.exists(temp_out):
            return False, 0, 'error'

        temp_size = os.path.getsize(temp_out)
        if temp_size >= orig_size and not allow_larger:
            return False, 0, 'not_smaller'
        done_detail = f"{_fmt_bytes(orig_size)} → {_fmt_bytes(temp_size)}"
        if temp_size >= orig_size:
            done_detail += " · ⚠️ larger than input"
        _notify(progress_callback, 'done', 100.0, done_detail)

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
