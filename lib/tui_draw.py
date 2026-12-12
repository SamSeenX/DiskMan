"""Backward-compatible import path for the TUI widgets.

The implementation was split into the lib/tui/ package to keep files
within the line budget; this shim keeps `from lib.tui_draw import ...`
working unchanged.
"""
from .tui import (
    INPUT_BACK,
    SPINNER_FRAMES,
    __version__,
    draw_screen,
    get_string_input,
    show_modal_list,
    show_wait_modal,
)

__all__ = [
    'INPUT_BACK', 'SPINNER_FRAMES', '__version__',
    'draw_screen', 'get_string_input', 'show_modal_list', 'show_wait_modal',
]
