"""Web dashboard for DiskMan.

Split into submodules by concern; the public surface is re-exported here.
"""
from .data import CHART_COLORS, get_folder_data, search_files
from .stats import (
    get_cache_folders,
    get_duplicates,
    get_extensions,
    get_largest_files,
    get_stats,
)
from .actions import do_clear_cache, do_delete, do_open, do_rescan
from .handler import DashboardHandler
from .thumbs import THUMB_DIR, THUMB_MAX
from .server import start_dashboard

__all__ = [
    'CHART_COLORS', 'get_folder_data', 'search_files',
    'get_cache_folders', 'get_duplicates', 'get_extensions',
    'get_largest_files', 'get_stats',
    'do_clear_cache', 'do_delete', 'do_open', 'do_rescan',
    'DashboardHandler', 'THUMB_DIR', 'THUMB_MAX',
    'start_dashboard',
]
