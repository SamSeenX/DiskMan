"""Video compression helpers.

Split into submodules by concern; everything is re-exported here so
`from lib.video_compress import X` (via lib/video_compress.py) keeps working.
"""
from .files import (
    CONTAINER_EXTENSIONS,
    VIDEO_EXTENSIONS,
    compress_task,
    ffmpeg_available,
    gather_videos,
    is_video_file,
)
from .probe import probe_video
from .progress import _fmt_bytes, _fmt_clock, _notify
from .runner import _run_ffmpeg
from .codecs import (
    _audio_args,
    _bitrate_args,
    _build_ffmpeg_cmd,
    _encoder_label,
    _min_bitrate_kbps,
    _normalize_encode_args,
    _video_codec_args,
    _videotoolbox_available,
    _videotoolbox_quality,
)
from .compress import compress_single_video

__all__ = [
    'CONTAINER_EXTENSIONS', 'VIDEO_EXTENSIONS',
    'compress_task', 'ffmpeg_available', 'gather_videos', 'is_video_file',
    'probe_video',
    '_fmt_bytes', '_fmt_clock', '_notify', '_run_ffmpeg',
    '_audio_args', '_bitrate_args', '_build_ffmpeg_cmd', '_encoder_label',
    '_min_bitrate_kbps', '_normalize_encode_args', '_video_codec_args',
    '_videotoolbox_available', '_videotoolbox_quality',
    'compress_single_video',
]
