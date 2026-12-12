"""Modal overlays: list picker and cancellable wait spinner."""
import curses

from .constants import SPINNER_FRAMES


def show_modal_list(stdscr, title, options, draw_bg_fn):
    """Draws an interactive modal selection overlay dialog."""
    selected = 0
    height, width = stdscr.getmaxyx()

    if not options:
        options = ["<No items>"]
        is_empty = True
    else:
        is_empty = False

    while True:
        draw_bg_fn() # Draw current background

        # Modal dims sizing
        modal_w = min(width - 10, 60)
        modal_h = min(height - 6, len(options) + 4)
        start_y = (height - modal_h) // 2
        start_x = (width - modal_w) // 2

        border_attr = curses.color_pair(4) | curses.A_BOLD

        # Fill dialog background space with clean spaces
        for y in range(start_y, start_y + modal_h):
            for x in range(start_x, start_x + modal_w):
                try:
                    stdscr.addch(y, x, ' ', curses.color_pair(2))
                except curses.error:
                    pass

        # Draw framing boxes
        try:
            stdscr.addstr(start_y, start_x, '┌' + '─' * (modal_w - 2) + '┐', border_attr)
            for y in range(start_y + 1, start_y + modal_h - 1):
                stdscr.addstr(y, start_x, '│', border_attr)
                stdscr.addstr(y, start_x + modal_w - 1, '│', border_attr)
            stdscr.addstr(start_y + modal_h - 1, start_x, '└' + '─' * (modal_w - 2) + '┘', border_attr)
        except curses.error:
            pass

        # Title
        title_str = f" {title} "
        stdscr.addstr(start_y, start_x + (modal_w - len(title_str)) // 2, title_str, curses.color_pair(1) | curses.A_BOLD)

        # Draw selectable items inside frame
        list_h = modal_h - 3
        for i in range(list_h):
            idx = i
            if idx >= len(options):
                break
            opt = options[idx]

            # Selection Highlight
            attr = curses.A_REVERSE | curses.A_BOLD if idx == selected and not is_empty else curses.A_NORMAL
            color = curses.color_pair(1) if idx == selected else curses.color_pair(2)

            opt_str = str(opt)
            display_opt = opt_str[:modal_w - 6]
            try:
                stdscr.addstr(start_y + 2 + i, start_x + 3, f"{display_opt:<{modal_w-6}}", color | attr)
            except curses.error:
                pass

        stdscr.refresh()
        stdscr.timeout(-1)   # block for input: no idle repaint while open
        ch = stdscr.getch()
        stdscr.timeout(100)  # restore the main loop's timeout

        if ch in [curses.KEY_ENTER, 10, 13]: # ENTER select
            if is_empty:
                return None
            return selected
        elif ch in [27, ord('q'), ord('Q')]: # Cancel
            return None
        elif ch == curses.KEY_UP:
            if selected > 0:
                selected -= 1
        elif ch == curses.KEY_DOWN:
            if selected < len(options) - 1:
                selected += 1


def show_wait_modal(stdscr, title, draw_bg_fn, done_fn, cancel_event):
    """Spinner modal until done_fn() is true or the user cancels with q.

    Returns True when the work finished, False when the user cancelled.
    """
    frame = 0
    try:
        while not done_fn():
            draw_bg_fn()
            height, width = stdscr.getmaxyx()
            modal_w = min(width - 10, 60)
            start_y = height // 2
            start_x = (width - modal_w) // 2
            spinner_char = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
            msg = f" {spinner_char} {title}  (q to cancel)"
            try:
                stdscr.addstr(start_y, start_x, " " * (modal_w - 2),
                              curses.color_pair(2))
                stdscr.addstr(start_y + 1, start_x, f"{msg:<{modal_w - 3}}",
                              curses.color_pair(1) | curses.A_BOLD)
            except curses.error:
                pass
            stdscr.refresh()
            stdscr.timeout(100)
            ch = stdscr.getch()
            if ch in (ord('q'), ord('Q'), 27):
                cancel_event.set()
                return False
            frame += 1
        return True
    finally:
        stdscr.timeout(100)
