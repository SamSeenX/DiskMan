"""Shared mutable state for the curses app loop and its key handlers."""
import os
import time

from ..curses_cache import du_cache
from ..theme import apply_theme, load_theme_cache
from ..tui import SPINNER_FRAMES, draw_screen


class AppState:
    """Everything the main loop and the handlers mutate."""

    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.theme_index = load_theme_cache()
        self.current_dir = os.path.realpath(os.getcwd())
        self.selected_idx = 0
        self.scroll_offset = 0
        self.spinner_frame = 0
        self.status_msg = None
        self.status_msg_time = 0
        self.items = du_cache.scan_directory_tree(self.current_dir)
        self.dirty = True  # Force the first paint, then repaint only on changes

    def set_status(self, msg):
        """Show msg in the footer for a few seconds."""
        self.status_msg = msg
        self.status_msg_time = time.time()

    def expire_status(self):
        """Clear the status message after 4 seconds."""
        if self.status_msg and time.time() - self.status_msg_time > 4:
            self.status_msg = None
            self.dirty = True

    def tick(self):
        """Pick up background scan updates and advance the spinner."""
        if du_cache.check_and_clear_update_flag():
            self.items = du_cache.scan_directory_tree(self.current_dir)
            self.dirty = True
        if du_cache.is_scanning():
            self.spinner_frame = (self.spinner_frame + 1) % len(SPINNER_FRAMES)
            self.dirty = True

    def draw(self, status_segments=None):
        """Paint the screen from the current state."""
        self.scroll_offset = draw_screen(
            self.stdscr, self.current_dir, self.items, self.selected_idx,
            self.scroll_offset, self.spinner_frame, self.status_msg,
            status_segments=status_segments)

    def reload(self):
        """Rescan the current directory."""
        self.items = du_cache.scan_directory_tree(self.current_dir)

    def navigate(self, path, message=None):
        """Switch to path, reset the selection and hard-refresh the screen."""
        self.current_dir = path
        self.reload()
        self.selected_idx = 0
        self.scroll_offset = 0
        self.status_msg = message
        self.stdscr.clear()

    def select(self, index):
        """Select item index and scroll to the top."""
        self.selected_idx = index
        self.scroll_offset = 0

    def selected_item(self):
        """The selected (name, size, is_dir, is_hidden, mtime) tuple, or None."""
        if not self.items:
            return None
        return self.items[self.selected_idx]

    def selected_path(self):
        """Realpath of the selected item, or None when the list is empty."""
        item = self.selected_item()
        if item is None:
            return None
        return os.path.realpath(os.path.join(self.current_dir, item[0]))

    def apply_theme(self):
        apply_theme(self.theme_index, self.stdscr)
