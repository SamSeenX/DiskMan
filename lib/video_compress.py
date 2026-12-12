import os
import json
import shutil
import subprocess
import sys
import threading
import time

try:
    from lib.image_compress import EXCLUDED_DIR_NAMES, copy_creation_time_macos
except ImportError:  # imported as a top-level module from within lib/
    from image_compress import EXCLUDED_DIR_NAMES, copy_creation_time_macos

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


def probe_video(filepath):
    """ffprobe the file; returns width/height/codecs/duration/bitrates.

    width/height/audio_codec/duration/bitrates are None when absent
    (bitrates are bits/sec from ffprobe and may be 0/missing on some files).
    Attached pictures (cover art) don't count as a video stream. Returns None
    if ffprobe fails. duration is in seconds (float), from the video stream
    or the format.
    """
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-print_format', 'json',
             '-show_streams', '-show_format', filepath],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
    except Exception:
        return None

    info = {'width': None, 'height': None, 'video_codec': None, 'audio_codec': None,
            'duration': None, 'video_bitrate': None, 'audio_bitrate': None}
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
                try:
                    info['duration'] = float(stream.get('duration') or 0) or None
                except (TypeError, ValueError):
                    info['duration'] = None
                try:
                    info['video_bitrate'] = int(stream.get('bit_rate') or 0) or None
                except (TypeError, ValueError):
                    info['video_bitrate'] = None
        elif codec_type == 'audio' and info['audio_codec'] is None:
            info['audio_codec'] = stream.get('codec_name')
            try:
                info['audio_bitrate'] = int(stream.get('bit_rate') or 0) or None
            except (TypeError, ValueError):
                info['audio_bitrate'] = None
    if info['duration'] is None:
        try:
            info['duration'] = float(data.get('format', {}).get('duration') or 0) or None
        except (TypeError, ValueError):
            info['duration'] = None
    return info


def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f"{n:.0f} {unit}" if unit == 'B' else f"{n:.1f} {unit}"
        n /= 1024


def _fmt_clock(seconds):
    seconds = int(max(0, round(float(seconds or 0))))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _notify(progress_callback, stage, percent, detail):
    """Report progress to the UI; a broken callback must never break an encode."""
    if progress_callback is None:
        return
    try:
        progress_callback(stage, percent, detail)
    except Exception:
        pass


def _run_ffmpeg(cmd, duration, progress_callback=None, cancel_event=None, size_limit=None):
    """Run ffmpeg, streaming its -progress key=value blocks to the callback.

    Returns (returncode, cancelled, oversize). `duration` (seconds, may be
    None) turns out_time_us into a percent. Setting `cancel_event`
    terminates ffmpeg; the caller then discards the partial temp file.
    When `size_limit` is given and ffmpeg's reported output size passes
    it, the encode is aborted early with oversize=True: the output file
    only grows, so it can never end up smaller than the limit.
    """
    if cancel_event is not None and cancel_event.is_set():
        return -1, True, False
    cancelled = False
    oversize = False
    proc = None
    try:
        # stdin=DEVNULL: ffmpeg reads single-key commands from an inherited
        # terminal stdin, which would steal keypresses (e.g. ESC-to-cancel)
        # from the calling TUI.
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1)

        def _drain_stderr():
            try:
                proc.stderr.read()
            except Exception:
                pass

        drain = threading.Thread(target=_drain_stderr, daemon=True)
        drain.start()

        start = time.monotonic()
        block = {}
        last_notify = 0.0
        last_pct = -1
        max_out_us = 0  # ffmpeg can emit out_time going backwards mid-encode; clamp it
        for line in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                proc.terminate()
                break
            line = line.strip()
            if '=' not in line:
                continue
            key, value = line.split('=', 1)
            block[key] = value
            if key != 'progress':
                continue
            percent = None
            try:
                out_us = int(block.get('out_time_us') or block.get('out_time_ms') or 0)
            except ValueError:
                out_us = 0
            max_out_us = max(max_out_us, out_us)
            out_us = max_out_us
            if duration and out_us:
                percent = min(100.0, max(0.0, out_us / 1_000_000 / duration * 100))
            details = []
            if duration:
                details.append(f"{_fmt_clock(out_us / 1_000_000)} / {_fmt_clock(duration)}")
            if block.get('speed') and block['speed'].strip() not in ('', 'N/A'):
                details.append(block['speed'].strip())
            oversize_now = False
            if block.get('total_size'):
                try:
                    total_size = int(block['total_size'])
                    details.append(f"out {_fmt_bytes(total_size)}")
                    if size_limit and total_size >= size_limit:
                        oversize_now = True
                    elif (size_limit and percent is not None and percent >= 10.0
                          and total_size / (percent / 100.0) > size_limit * 1.05):
                        # Projected final size already exceeds the input by
                        # a safety margin at >=10% through: this encode can
                        # never commit, so stop now instead of after an hour.
                        oversize_now = True
                except ValueError:
                    pass
            if percent and percent > 0.5:
                eta = (time.monotonic() - start) * (100 - percent) / percent
                details.append(f"ETA {_fmt_clock(eta)}")
            pct_key = int(percent) if percent is not None else -1
            now = time.monotonic()
            if value == 'end' or oversize_now or now - last_notify >= 0.2 or pct_key != last_pct:
                _notify(progress_callback, 'encoding', percent, ' · '.join(details))
                last_notify = now
                last_pct = pct_key
            block = {}
            if oversize_now:
                # Output already reached the input size and only grows from
                # here, so this encode can never commit. Stop it now.
                oversize = True
                proc.terminate()
                break
        if cancelled or oversize:
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        rc = proc.wait()
        drain.join(timeout=2)
        return rc, cancelled, oversize
    except Exception:
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
        return -1, cancelled, oversize


def _videotoolbox_available(ffmpeg, encoder='h264_videotoolbox'):
    """True when this ffmpeg build lists the given VideoToolbox encoder.

    The result is cached per (ffmpeg path, encoder): a batch may compress
    many files, and asking `ffmpeg -encoders` once per encoder is enough.
    Listing the encoder does not guarantee a hardware session for every odd
    input, so callers still fall back to a software encoder if a hardware
    encode fails to start/complete.
    """
    if sys.platform != 'darwin':
        return False
    cache_key = (ffmpeg, encoder)
    if cache_key in _VIDEOTOOLBOX_CACHE:
        return _VIDEOTOOLBOX_CACHE[cache_key]
    available = False
    try:
        result = subprocess.run(
            [ffmpeg, '-hide_banner', '-encoders'],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
        )
        available = encoder in result.stdout
    except Exception:
        available = False
    _VIDEOTOOLBOX_CACHE[cache_key] = available
    return available


def _videotoolbox_quality(crf):
    """Map an x264-style CRF (0-51) to VideoToolbox `-q:v` quality (5-98).

    VideoToolbox has no CRF knob. This mapping was calibrated against
    libx264 on a noisy 640x360 fixture: CRF 23 lands near q62, a little
    above the size-equivalent point (q58) so hardware output keeps roughly
    the quality the user asked for while running several times faster.
    """
    crf = max(0, min(51, int(crf)))
    return max(5, min(98, round(108 - 2 * crf)))


def _bitrate_args(target_kbps):
    """Capped bitrate args shared by the bitrate-target sizing mode."""
    target_kbps = max(50, int(target_kbps or 0))
    return ['-b:v', f'{target_kbps}k',
            '-maxrate', f'{max(60, int(target_kbps * 1.25))}k',
            '-bufsize', f'{max(100, int(target_kbps * 2.2))}k']


def _min_bitrate_kbps(info):
    """Resolution-aware floor for the bitrate sizing mode.

    A flat 250k floor lets a 1080p source be squeezed down to a few hundred
    kbps and turn to mush. Below ~0.02 bits/pixel at 30fps even a good
    encode looks blurry, so use that as the floor when the probe knows the
    dimensions, falling back to the old flat floor otherwise.
    """
    width, height = info.get('width'), info.get('height')
    if not width or not height:
        return 250
    return max(250, int(width * height * 30 * 0.02 / 1000))


def _video_codec_args(container, crf, use_hw=False, codec='avc', sizing='crf', target_kbps=None):
    """ffmpeg video-codec args for one encode attempt.

    codec: 'avc' (universal H.264), 'hevc' (Mac/Apple-optimized; the
    smaller option, but not every TV/older device plays it), or 'vp9'.
    sizing: 'crf' (quality-based; VideoToolbox maps CRF to -q:v) or
    'bitrate' (explicit capped target_kbps, from the user's scripts).
    Defaults preserve the historical H.264/CRF behaviour for API callers;
    the wizard passes the user's current choices explicitly.
    """
    if codec == 'vp9' or container == 'webm':
        # VP9 CRF mode requires -b:v 0. There is no VideoToolbox VP9 encoder.
        if sizing == 'bitrate' and target_kbps:
            return (['-c:v', 'libvpx-vp9'] + _bitrate_args(target_kbps) +
                    ['-deadline', 'good', '-pix_fmt', 'yuv420p'])
        return ['-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', str(crf),
                '-deadline', 'good', '-pix_fmt', 'yuv420p']
    if codec == 'hevc':
        if use_hw:
            args = ['-c:v', 'hevc_videotoolbox', '-pix_fmt', 'yuv420p']
            if sizing == 'bitrate' and target_kbps:
                args += _bitrate_args(target_kbps)
            else:
                args += ['-q:v', str(_videotoolbox_quality(crf))]
            # `-allow_sw 0` makes failures honest: if no hardware session
            # is possible, ffmpeg errors and the caller retries in software
            # instead of silently burning CPU.
            return args + ['-allow_sw', '0', '-prio_speed', '1']
        args = ['-c:v', 'libx265', '-pix_fmt', 'yuv420p']
        if sizing == 'bitrate' and target_kbps:
            args += _bitrate_args(target_kbps)
        else:
            args += ['-crf', str(crf)]
        return args + ['-preset', 'medium']
    if use_hw:
        args = ['-c:v', 'h264_videotoolbox', '-pix_fmt', 'yuv420p']
        if sizing == 'bitrate' and target_kbps:
            args += _bitrate_args(target_kbps)
        else:
            args += ['-q:v', str(_videotoolbox_quality(crf))]
        return args + ['-allow_sw', '0', '-prio_speed', '1']
    args = ['-c:v', 'libx264', '-pix_fmt', 'yuv420p']
    if sizing == 'bitrate' and target_kbps:
        args += _bitrate_args(target_kbps)
    else:
        args += ['-crf', str(crf)]
    return args + ['-preset', 'medium']


def _encoder_label(container, crf, use_hw, codec='avc', sizing='crf', target_kbps=None):
    if codec == 'vp9' or container == 'webm':
        return f'VP9 {target_kbps}k' if sizing == 'bitrate' and target_kbps else f'VP9 CRF {crf}'
    if codec == 'hevc':
        if use_hw:
            mode = f'{target_kbps}k' if sizing == 'bitrate' and target_kbps else f'q{_videotoolbox_quality(crf)}'
            return f'HEVC VideoToolbox {mode}'
        mode = f'{target_kbps}k' if sizing == 'bitrate' and target_kbps else f'CRF {crf}'
        return f'libx265 {mode}'
    if use_hw:
        mode = f'{target_kbps}k' if sizing == 'bitrate' and target_kbps else f'q{_videotoolbox_quality(crf)}'
        return f'H264 VideoToolbox {mode}'
    mode = f'{target_kbps}k' if sizing == 'bitrate' and target_kbps else f'CRF {crf}'
    return f'libx264 {mode}'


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


def _build_ffmpeg_cmd(ffmpeg, filepath, temp_out, container, crf, audio, info, max_width,
                      use_hw=False, codec='avc', sizing='crf', target_kbps=None):
    cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-progress', 'pipe:1', '-nostats',
           '-y', '-i', filepath]
    cmd += _video_codec_args(container, crf, use_hw=use_hw, codec=codec,
                             sizing=sizing, target_kbps=target_kbps)
    if codec == 'hevc' and container in ('mp4', 'mov'):
        # hvc1 tagging is what Apple players expect for HEVC in MP4/MOV.
        cmd += ['-tag:v', 'hvc1']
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
    container = container.lower()
    codec = (codec or 'avc').lower()
    sizing = (sizing or 'crf').lower()
    if codec == 'vp9':
        container = 'webm'
    elif codec == 'hevc' and container == 'webm':
        container = 'mp4'
    if sizing not in ('crf', 'bitrate'):
        sizing = 'crf'
    try:
        target_pct = max(10, min(100, int(target_pct)))
    except (TypeError, ValueError):
        target_pct = 75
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
