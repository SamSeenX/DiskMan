"""Backward-compatible import path for video compression.

The implementation was split into the lib/video/ package to keep files
within the line budget; this shim keeps `from lib.video_compress import ...`
working unchanged.
"""
from .video import (
    CONTAINER_EXTENSIONS,
    VIDEO_EXTENSIONS,
    compress_single_video,
    compress_task,
    ffmpeg_available,
    gather_videos,
    is_video_file,
    probe_video,
)

__all__ = [
    'CONTAINER_EXTENSIONS', 'VIDEO_EXTENSIONS',
    'compress_single_video', 'compress_task',
    'ffmpeg_available', 'gather_videos', 'is_video_file', 'probe_video',
]
