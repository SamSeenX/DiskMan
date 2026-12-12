"""Top header box: title, folder size/scan state, disk usage and path."""
import shutil

import curses
import humanize

from ..curses_cache import du_cache
from ..image_compress import get_funny_loading_message
from .constants import SPINNER_FRAMES, __version__


def draw_header(stdscr, safe_addstr, width, current_dir, total_size, spinner_frame):
    # Top Header Box
    stdscr.attron(curses.A_BOLD)
    safe_addstr(1, 2, f" DISKMAN V4 CURSES  (V{__version__}) │ Sort: {du_cache.sort_mode.upper()} ", curses.color_pair(1))
    stdscr.attroff(curses.A_BOLD)

    # Check if there are active calculating directories in cache
    is_scanning = du_cache.is_scanning()

    total_size_str = humanize.naturalsize(total_size)
    spinner_char = SPINNER_FRAMES[spinner_frame]
    status_core = f"[ {total_size_str} │ {spinner_char} SCANNING... ]" if is_scanning else f"[ {total_size_str} │ ✓ SCAN COMPLETE ]"
    status_color = curses.color_pair(4) if is_scanning else curses.color_pair(3)

    # Row 1 right: current folder size + scan state.
    status_x = width - len(status_core) - 3
    if status_x > 35: # Make sure it doesn't overlap title on very narrow screens
        safe_addstr(1, status_x, status_core, status_color | curses.A_BOLD)

    # Row 2 right: disk usage as its own line so the header stays readable
    # on narrow terminals - free space left on the disk and how much of the
    # used space this folder accounts for. Hidden while scanning: the funny
    # loading message owns that spot then.
    disk_text = ''
    if not is_scanning:
        try:
            usage = shutil.disk_usage(du_cache.scan_root or current_dir)
            if usage.total and usage.used:
                free_str = humanize.naturalsize(usage.free)
                free_pct = usage.free / usage.total * 100
                folder_pct = total_size / usage.used * 100
                folder_str = ('<0.1' if 0 < folder_pct < 0.1
                              else f'{folder_pct:.1f}')
                for candidate in (
                        f"[ Free {free_str}/{humanize.naturalsize(usage.total)}"
                        f" │ folder {folder_str}% ]",
                        f"[ Free {free_pct:.0f}% │ folder {folder_str}% ]"):
                    if width - len(candidate) - 3 > 35:
                        disk_text = candidate
                        break
        except OSError:
            pass

    # Path line inside header box (truncated to leave room for the disk line)
    safe_addstr(2, 2, "📁 ", curses.color_pair(1))
    max_path_len = width - 8
    if disk_text:
        max_path_len = min(max_path_len, width - len(disk_text) - 8)
    if max_path_len < 20:  # Too narrow for both: keep the path readable
        disk_text = ''
        max_path_len = width - 8
    path_display = current_dir
    if len(path_display) > max_path_len:
        path_display = "..." + path_display[-max_path_len+3:]
    safe_addstr(2, 5, path_display, curses.color_pair(2) | curses.A_BOLD)
    if disk_text:
        safe_addstr(2, width - len(disk_text) - 3, disk_text, status_color)

    # Draw funny loading easter egg message if scanning
    if is_scanning and du_cache.scan_start_time is not None:
        funny_msg = get_funny_loading_message(du_cache.scan_start_time)
        if funny_msg:
            funny_x = width - len(funny_msg) - 3
            path_end_x = 5 + len(path_display)
            if funny_x > path_end_x + 3:
                safe_addstr(2, funny_x, funny_msg, curses.color_pair(4))
