"""Image compression helpers.

Split into submodules by concern; everything is re-exported here so
`from lib.image_compress import X` (via lib/image_compress.py) keeps working.
"""
from .files import (
    EXCLUDED_DIR_NAMES,
    IMAGE_EXTENSIONS,
    compress_task,
    copy_creation_time_macos,
    gather_images,
    get_creation_time,
    is_image_file,
)
from .defaults import _fmt_bytes, _notify_progress, default_workers
from .messages import SCANNING_MESSAGES, get_funny_loading_message
from .pillow import check_and_install_pillow
from .operations import (
    _extract_exif_icc,
    _prepare_for_save,
    _resize_to_max_width,
    _save_kwargs,
)
from .compress import compress_single_image

__all__ = [
    'EXCLUDED_DIR_NAMES', 'IMAGE_EXTENSIONS',
    'compress_task', 'copy_creation_time_macos', 'gather_images',
    'get_creation_time', 'is_image_file',
    '_fmt_bytes', '_notify_progress', 'default_workers',
    'SCANNING_MESSAGES', 'get_funny_loading_message',
    'check_and_install_pillow',
    '_extract_exif_icc', '_prepare_for_save', '_resize_to_max_width',
    '_save_kwargs',
    'compress_single_image',
]
