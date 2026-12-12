"""Utility functions for DiskMan.

Split into submodules by concern; everything is re-exported here so
`from lib.utils import X` keeps working unchanged.
"""
import sys

try:
    from colorama import init
except ImportError:
    sys.exit("The 'colorama' package is required. Install it with: pip install -r requirements.txt")

init(autoreset=True)  # Initialize colorama

from .spinner import (  # noqa: E402
    SPINNER_MESSAGES,
    start_spinner,
    stop_spinner,
    update_spinner_folder,
)
from .paths import get_size, is_hidden  # noqa: E402
from .terminal import clear_screen, set_terminal_size  # noqa: E402
from .display import (  # noqa: E402
    detect_terminal,
    get_optimal_display_settings,
    optimize_terminal_view,
    set_iterm_font_size,
)
from .explorer import open_file_explorer  # noqa: E402
from .metadata import get_file_metadata  # noqa: E402

__all__ = [
    'SPINNER_MESSAGES',
    'start_spinner', 'stop_spinner', 'update_spinner_folder',
    'get_size', 'is_hidden',
    'clear_screen', 'set_terminal_size',
    'detect_terminal', 'get_optimal_display_settings',
    'optimize_terminal_view', 'set_iterm_font_size',
    'open_file_explorer',
    'get_file_metadata',
]
