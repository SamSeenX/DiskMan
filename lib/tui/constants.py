"""Shared constants for the TUI package."""

SPINNER_FRAMES = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']
__version__ = "4.3.1-curses"

# Returned by get_string_input when the user presses Backspace/Delete on an
# empty answer box and the caller opted in via allow_back=True (wizard steps).
INPUT_BACK = "\x00__INPUT_BACK__"
