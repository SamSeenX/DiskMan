"""Curses screen layout: frame borders, panes and footer."""
import curses

from .header import draw_header
from .items import draw_items
from .inspector import draw_inspector
from .footer import draw_footer


def draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg=None,
                status_segments=None):
    stdscr.erase()
    height, width = stdscr.getmaxyx()

    # Minimum terminal size check
    if height < 15 or width < 70:
        stdscr.addstr(0, 0, "Terminal too small!", curses.color_pair(5) | curses.A_BOLD)
        stdscr.addstr(1, 0, f"Current: {width}x{height}. Minimum: 70x15.", curses.color_pair(2))
        stdscr.refresh()
        return scroll_offset

    # Border attribute (Dimmed Border color pair)
    border_attr = curses.color_pair(6) | curses.A_DIM

    # Footer status rows: flat segments = 1 row (legacy layout, divider at
    # height-4); a list of rows renders multiline, with the divider rising
    # one row per extra status row (status rows end at height-3).
    if status_segments and isinstance(status_segments[0], list):
        status_rows = status_segments
    elif status_segments:
        status_rows = [status_segments]
    else:
        status_rows = None
    n_status_rows = len(status_rows) if status_rows else 1
    divider_y = height - 3 - n_status_rows

    # Calculate total size of directory contents
    total_size = sum(item[1] for item in items if item[1] > 0)

    # Split Column calculation (Left pane is 70% width)
    split_col = int(width * 0.70)

    # Safe drawing helper wrapper to suppress curses ERR code when writing to the bottom-right character
    def safe_addstr(y, x, s, attr=curses.A_NORMAL):
        try:
            stdscr.addstr(y, x, s, attr)
        except curses.error:
            pass

    # Draw horizontal borders
    safe_addstr(0, 0, '┌' + '─' * (width - 2) + '┐', border_attr)
    # Row 5 becomes a full-width divider separator, giving padding space below the column headers
    safe_addstr(3, 0, '├' + '─' * (split_col - 1) + '┬' + '─' * (width - split_col - 2) + '┤', border_attr)
    safe_addstr(5, 0, '├' + '─' * (split_col - 1) + '┼' + '─' * (width - split_col - 2) + '┤', border_attr)
    safe_addstr(divider_y, 0, '├' + '─' * (split_col - 1) + '┴' + '─' * (width - split_col - 2) + '┤', border_attr)
    safe_addstr(height - 1, 0, '└' + '─' * (width - 2) + '┘', border_attr)

    # Draw vertical border columns
    safe_addstr(1, 0, '│', border_attr)
    safe_addstr(1, width - 1, '│', border_attr)
    safe_addstr(2, 0, '│', border_attr)
    safe_addstr(2, width - 1, '│', border_attr)

    for y in range(4, divider_y):
        safe_addstr(y, 0, '│', border_attr)
        safe_addstr(y, split_col, '│', border_attr)
        safe_addstr(y, width - 1, '│', border_attr)

    for y in range(divider_y + 1, height - 1):
        safe_addstr(y, 0, '│', border_attr)
        safe_addstr(y, width - 1, '│', border_attr)

    # Top Header Box
    draw_header(stdscr, safe_addstr, width, current_dir, total_size, spinner_frame)

    # Left pane: column headers + scrolling items table
    scroll_offset = draw_items(safe_addstr, items, selected_idx, scroll_offset,
                               split_col, divider_y, total_size, border_attr)

    # Right pane: metadata inspector
    draw_inspector(safe_addstr, width, split_col, divider_y, items, selected_idx,
                   current_dir, border_attr)

    # Footer: status rows and action hints
    draw_footer(stdscr, safe_addstr, width, height, divider_y, status_rows, status_msg)

    stdscr.refresh()
    return scroll_offset
