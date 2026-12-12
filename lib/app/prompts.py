"""Validated input prompts used by the TUI wizards."""
from ..tui import INPUT_BACK, get_string_input


def _parse_yes_no(value):
    """Parse a yes/no answer. Returns (ok, result, error)."""
    if value in ('y', 'yes'):
        return True, True, ""
    if value in ('n', 'no'):
        return True, False, ""
    return False, None, "enter y or n"


def _parse_quality(value):
    """Parse a 1-100 quality value. Returns (ok, result, error)."""
    try:
        quality = int(value)
    except ValueError:
        return False, None, "enter a whole number 1-100"
    if 1 <= quality <= 100:
        return True, quality, ""
    return False, None, "quality must be between 1 and 100"


def _make_int_parser(low, high):
    """Parse a whole-number answer within [low, high]. Returns (ok, result, error)."""
    def parse(value):
        try:
            number = int(value)
        except ValueError:
            return False, None, f"enter a whole number {low}-{high}"
        if low <= number <= high:
            return True, number, ""
        return False, None, f"enter a whole number {low}-{high}"
    return parse


_parse_max_width = _make_int_parser(0, 100000)
_parse_workers = _make_int_parser(1, 32)
_parse_crf = _make_int_parser(0, 51)
_parse_target_pct = _make_int_parser(10, 100)


def _ask_validated(stdscr, prompt, default_val, parse, allow_back=False):
    """Ask until input is valid, re-asking with an invalid-input notice; ESC (None) cancels.

    `parse` takes the lowercased/stripped input and returns (ok, result, error).
    Returns the parsed result, or None if the user cancels. Empty input never
    reaches `parse`: get_string_input substitutes `default_val` for it.
    With allow_back=True, Backspace/Delete on an empty box returns INPUT_BACK
    so the caller can step back to the previous question.
    """
    notice = ""
    while True:
        raw = get_string_input(stdscr, notice + prompt, default_val=default_val, allow_back=allow_back)
        if raw is None:
            return None
        if allow_back and raw == INPUT_BACK:
            return INPUT_BACK
        ok, result, error = parse(raw.strip().lower())
        if ok:
            return result
        notice = f"⚠️ '{raw.strip()[:20]}' is invalid ({error}). Try again: "


def _ask_choice(stdscr, prompt, default_val, mapping, expected, allow_back=False):
    """Ask until input is one of `mapping` keys; returns the mapped value or None on cancel."""
    def parse(value):
        if value in mapping:
            return True, mapping[value], ""
        return False, None, expected
    return _ask_validated(stdscr, prompt, default_val, parse, allow_back=allow_back)
