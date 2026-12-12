"""Backward-compatible import path for the web dashboard.

The implementation was split into the lib/web/ package to keep files
within the line budget; this shim keeps `from lib.web_server import ...`
working unchanged.
"""
from .web import (
    CHART_COLORS,
    DashboardHandler,
    THUMB_DIR,
    THUMB_MAX,
    do_clear_cache,
    do_delete,
    do_open,
    do_rescan,
    get_cache_folders,
    get_duplicates,
    get_extensions,
    get_folder_data,
    get_largest_files,
    get_stats,
    search_files,
    start_dashboard,
)

__all__ = [
    'CHART_COLORS', 'DashboardHandler', 'THUMB_DIR', 'THUMB_MAX',
    'do_clear_cache', 'do_delete', 'do_open', 'do_rescan',
    'get_cache_folders', 'get_duplicates', 'get_extensions',
    'get_folder_data', 'get_largest_files', 'get_stats', 'search_files',
    'start_dashboard',
]
