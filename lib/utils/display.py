"""Terminal detection and display tuning."""
import os
import shutil
import subprocess
import time


def detect_terminal():
    """Detect which terminal emulator is being used.

    Returns:
        str: 'iterm2', 'terminal', 'vscode', 'kitty', 'alacritty', or 'unknown'
    """
    # Check for iTerm2
    if os.environ.get('ITERM_SESSION_ID'):
        return 'iterm2'

    # Check for VS Code integrated terminal
    if os.environ.get('TERM_PROGRAM') == 'vscode':
        return 'vscode'

    # Check for Apple Terminal
    if os.environ.get('TERM_PROGRAM') == 'Apple_Terminal':
        return 'terminal'

    # Check for Kitty
    if os.environ.get('KITTY_WINDOW_ID'):
        return 'kitty'

    # Check for Alacritty
    if 'alacritty' in os.environ.get('TERM', '').lower():
        return 'alacritty'

    return 'unknown'


def set_iterm_font_size(size):
    """Set font size in iTerm2 using AppleScript.

    Args:
        size (int): Font size in points

    Returns:
        bool: True if successful
    """
    if detect_terminal() != 'iterm2':
        return False

    try:
        applescript = f'''
        tell application "iTerm2"
            tell current session of current window
                set font size to {size}
            end tell
        end tell
        '''
        result = subprocess.run(
            ['osascript', '-e', applescript],
            capture_output=True,
            text=True
        )
        return result.returncode == 0
    except Exception:
        return False


def optimize_terminal_view(target_cols=120, target_rows=40, preferred_font_size=12):
    """Optimize terminal for best DiskMan viewing experience.

    Attempts to:
    1. Detect terminal type
    2. Set font size (iTerm2 only)
    3. Resize window to desired dimensions

    Args:
        target_cols: Desired number of columns
        target_rows: Desired number of rows
        preferred_font_size: Font size for iTerm2

    Returns:
        dict: Results of optimization attempts
    """
    results = {
        'terminal': detect_terminal(),
        'font_changed': False,
        'size_changed': False
    }

    terminal = results['terminal']

    # iTerm2 - can control font size
    if terminal == 'iterm2':
        results['font_changed'] = set_iterm_font_size(preferred_font_size)
        time.sleep(0.2)  # Give time for font change to take effect

    # Resize window
    from .terminal import set_terminal_size
    results['size_changed'] = set_terminal_size(target_cols, target_rows)

    return results


def get_optimal_display_settings():
    """Get optimal display settings based on current terminal size.

    Returns:
        dict: Recommended items_per_page and column widths
    """
    try:
        size = shutil.get_terminal_size((120, 40))
        cols, rows = size.columns, size.lines
    except Exception:
        cols, rows = 120, 40

    # Calculate optimal items per page (leave room for header/footer)
    header_lines = 6
    footer_lines = 8
    items_per_page = max(5, rows - header_lines - footer_lines)

    # Adjust name column width based on terminal width
    if cols >= 140:
        name_width = 50
    elif cols >= 120:
        name_width = 40
    elif cols >= 100:
        name_width = 30
    else:
        name_width = 25

    return {
        'items_per_page': items_per_page,
        'name_width': name_width,
        'terminal_cols': cols,
        'terminal_rows': rows
    }
