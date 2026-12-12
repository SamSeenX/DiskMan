"""The curses main loop: terminal setup and key dispatch."""
import curses
import locale

from ..curses_cache import du_cache
from . import compression, file_actions, navigation, views
from .state import AppState


def curses_main(stdscr):
    # Setup standard locale for Unicode character rendering
    locale.setlocale(locale.LC_ALL, '')

    # Setup curses terminal settings
    curses.use_default_colors()
    curses.curs_set(0)  # Hide standard cursor block
    stdscr.keypad(True)
    stdscr.timeout(100)  # Key read loop timeout in ms (non-blocking updates)

    app = AppState(stdscr)
    app.apply_theme()

    while True:
        app.expire_status()
        app.tick()
        if app.dirty:
            app.draw()
            app.dirty = False

        try:
            ch = stdscr.getch()
        except KeyboardInterrupt:
            du_cache.shutdown()
            break

        if ch == -1:  # No key within the timeout - nothing to handle or redraw
            continue

        app.dirty = True  # Any key may change visible state; handlers below repaint

        if ch == ord('q') or ch == ord('Q'):
            du_cache.shutdown()
            break
        if navigation.handle(app, ch):
            continue
        if views.handle(app, ch):
            continue
        if file_actions.handle(app, ch):
            continue
        if ch in [ord('i'), ord('I')]:
            compression.run_compression(app)
