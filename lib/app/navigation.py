"""Navigation, filtering, sorting and theme keys for the curses app."""
import curses
import os

from ..curses_cache import du_cache
from ..theme import THEMES, apply_theme, save_theme_cache
from ..tui import get_string_input
from ..utils import open_file_explorer


def _move_selection(app, delta):
    if app.items:
        app.selected_idx = max(0, min(len(app.items) - 1, app.selected_idx + delta))


def _enter(app):
    """Enter: descend into the selected folder, or open the selected file."""
    item = app.selected_item()
    if item is None:
        return
    name, _, is_dir, _, _ = item
    target_path = os.path.realpath(os.path.join(app.current_dir, name))
    if is_dir:
        app.navigate(target_path)
    else:
        open_file_explorer(target_path, name)


def _go_up(app):
    parent = os.path.realpath(os.path.dirname(app.current_dir))
    if parent != app.current_dir:
        app.navigate(parent)


def _go_to(app):
    init_val = app.current_dir if app.current_dir.endswith('/') else app.current_dir + '/'
    dest = get_string_input(app.stdscr, "Go to folder path:",
                            autocomplete_path=True, initial_value=init_val)
    if dest is None:
        app.set_status("ℹ️ Go-to canceled.")
    elif dest:
        expanded = os.path.realpath(os.path.expanduser(dest))
        if os.path.isdir(expanded):
            app.navigate(expanded, f"📂 Switched to: {expanded}")
        else:
            app.set_status("❌ Invalid directory path.")


def _rescan(app):
    app.reload()
    app.selected_idx = 0
    app.scroll_offset = 0
    app.set_status("🔄 Directory rescan triggered.")
    app.stdscr.clear()


def _filter(app):
    query = get_string_input(app.stdscr, "Filter query (empty to clear):")
    du_cache.set_filter(query if query else None)
    app.reload()
    app.selected_idx = 0
    app.scroll_offset = 0
    app.set_status(f"🔍 Filter set to: '{query}'" if query else "🔍 Filter cleared.")


def _cycle_sort(app):
    sort_mode = du_cache.cycle_sort()
    app.reload()
    app.selected_idx = 0
    app.scroll_offset = 0
    app.set_status(f"🔀 Sort mode changed to: {sort_mode.upper()}")


def _cycle_theme(app, direction):
    app.theme_index = (app.theme_index + direction) % len(THEMES)
    apply_theme(app.theme_index, app.stdscr)
    save_theme_cache(app.theme_index)
    app.set_status(f"🎨 Theme changed to: {THEMES[app.theme_index][0]}")


def handle(app, ch):
    """Handle a navigation/filter/sort/theme key; True when consumed."""
    if ch == curses.KEY_DOWN:
        _move_selection(app, 1)
    elif ch == curses.KEY_UP:
        _move_selection(app, -1)
    elif ch in [curses.KEY_ENTER, 10, 13]:
        _enter(app)
    elif ch in [curses.KEY_BACKSPACE, 127, 8]:
        _go_up(app)
    elif ch in [ord('g'), ord('G')]:
        _go_to(app)
    elif ch in [ord('r'), ord('R')]:
        _rescan(app)
    elif ch in [ord('f'), ord('F'), ord('/')]:
        _filter(app)
    elif ch in [ord('s'), ord('S')]:
        _cycle_sort(app)
    elif ch == ord('v'):
        _cycle_theme(app, 1)
    elif ch == ord('V'):
        _cycle_theme(app, -1)
    elif ch == curses.KEY_RESIZE:
        app.stdscr.clear()
    else:
        return False
    return True
