"""Curses TUI widgets and screen drawing for DiskMan.

Split into submodules by concern; everything is re-exported here so
`from lib.tui_draw import X` (via lib/tui_draw.py shim) keeps working.
"""
from .constants import INPUT_BACK, SPINNER_FRAMES, __version__
from .input import get_string_input
from .modals import show_modal_list, show_wait_modal
from .screen import draw_screen

__all__ = [
    'INPUT_BACK', 'SPINNER_FRAMES', '__version__',
    'get_string_input',
    'show_modal_list', 'show_wait_modal',
    'draw_screen',
]
