"""Codec/encoder choice: VideoToolbox detection, ffmpeg args and labels."""
import subprocess
import sys


_VIDEOTOOLBOX_CACHE = {}


def _normalize_encode_args(container, codec, sizing, target_pct):
    """Lower-case/validate the encode options and resolve container conflicts."""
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
    return container, codec, sizing, target_pct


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
