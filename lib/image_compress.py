"""Backward-compatible import path for image compression.

The implementation was split into the lib/image/ package to keep files
within the line budget; this shim keeps `from lib.image_compress import ...`
working unchanged.
"""
from .image import (
    EXCLUDED_DIR_NAMES,
    IMAGE_EXTENSIONS,
    SCANNING_MESSAGES,
    _fmt_bytes,
    _notify_progress,
    check_and_install_pillow,
    compress_single_image,
    compress_task,
    copy_creation_time_macos,
    default_workers,
    gather_images,
    get_creation_time,
    get_funny_loading_message,
    is_image_file,
)

__all__ = [
    'EXCLUDED_DIR_NAMES', 'IMAGE_EXTENSIONS', 'SCANNING_MESSAGES',
    '_fmt_bytes', '_notify_progress',
    'check_and_install_pillow', 'compress_single_image', 'compress_task',
    'copy_creation_time_macos', 'default_workers', 'gather_images',
    'get_creation_time', 'get_funny_loading_message', 'is_image_file',
]
