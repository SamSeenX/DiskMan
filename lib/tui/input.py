"""Footer-line string input with optional path autocompletion."""
import os

import curses

from .constants import INPUT_BACK


def get_string_input(stdscr, prompt, default_val=None, autocomplete_path=False, initial_value="", allow_back=False):
    """Safely reads string input from user in the curses footer line with optional default fallback. Supports ESC key to cancel and TAB autocompletion.

    When allow_back=True, pressing Backspace or Delete while the input box is
    EMPTY returns INPUT_BACK instead of editing, so wizard-style callers can
    step back to the previous question. With text typed, Backspace deletes
    characters as usual (the cursor always sits at the end of the text).
    """
    height, width = stdscr.getmaxyx()
    display_prompt = prompt
    if default_val is not None:
        display_prompt = f"{prompt} [{default_val}]: "
    elif not (prompt.endswith(":") or prompt.endswith("?")):
        display_prompt = f"{prompt}: "

    # Block waiting for keys during input loop
    stdscr.timeout(-1)
    curses.curs_set(1) # Enable cursor visibility

    input_str = initial_value
    start_x = 2 + len(display_prompt)
    max_len = 80
    candidates_display = ""

    while True:
        # Clear typing row first
        stdscr.attron(curses.A_BOLD)
        stdscr.addstr(height - 3, 2, " " * (width - 4), curses.color_pair(4))
        # Clear the matches line above the input prompt
        stdscr.addstr(height - 4, 2, " " * (width - 4), curses.color_pair(2))

        # Draw prompt text
        stdscr.addstr(height - 3, 2, display_prompt, curses.color_pair(4))
        stdscr.attroff(curses.A_BOLD)

        # Draw candidates if any
        if candidates_display:
            stdscr.addstr(height - 4, 2, candidates_display[:width-4], curses.color_pair(3))

        # Draw typed content so far
        stdscr.addstr(height - 3, start_x, input_str, curses.color_pair(2))

        # Position flashing terminal cursor at end of text
        stdscr.move(height - 3, start_x + len(input_str))
        stdscr.refresh()

        ch = stdscr.getch()

        # Clear matches display on any normal keypress except TAB
        if ch != 9:
            candidates_display = ""

        if ch == 27: # ESCAPE key (cancel)
            input_str = None
            break
        elif ch in [10, 13]: # ENTER key (accept)
            break
        elif ch in [curses.KEY_BACKSPACE, 127, 8]: # Backspace key triggers
            if len(input_str) > 0:
                input_str = input_str[:-1]
            elif allow_back:
                # Empty box: nothing to delete, so signal "go back".
                input_str = INPUT_BACK
                break
        elif ch == curses.KEY_DC: # Delete key (forward-delete; cursor sits at end, so only meaningful on empty input)
            if not input_str and allow_back:
                input_str = INPUT_BACK
                break
        elif ch == 9: # TAB key (autocompletion)
            if autocomplete_path and input_str:
                path_expanded = os.path.expanduser(input_str)
                if input_str.endswith('/') or os.path.isdir(path_expanded):
                    dir_part = path_expanded
                    base_part = ""
                else:
                    dir_part = os.path.dirname(path_expanded)
                    base_part = os.path.basename(path_expanded)

                try:
                    if not dir_part:
                        dir_part = "."
                    dirs = []
                    for name in os.listdir(dir_part):
                        full_path = os.path.join(dir_part, name)
                        if os.path.isdir(full_path) and not name.startswith('.'):
                            if name.lower().startswith(base_part.lower()):
                                dirs.append(name)

                    if len(dirs) == 1:
                        completed = dirs[0]
                        input_str = (input_str[:-len(base_part)] if base_part else input_str) + completed + "/"
                    elif len(dirs) > 1:
                        common = os.path.commonprefix(dirs)
                        if common and len(common) > len(base_part):
                            input_str = (input_str[:-len(base_part)] if base_part else input_str) + common
                        candidates_display = "Matches: " + "  ".join([d + "/" for d in sorted(dirs)])
                except Exception:
                    pass
        elif 32 <= ch <= 126: # Regular printable text characters
            if len(input_str) < max_len:
                input_str += chr(ch)

    curses.curs_set(0) # Hide cursor
    stdscr.timeout(100) # Restore standard non-blocking timeout

    if input_str is None:
        return None # Explicitly canceled
    if not input_str and default_val is not None:
        return str(default_val)
    return input_str
