"""Pillow availability check (and pip install) for the compression flow."""
import curses
import subprocess
import sys


def check_and_install_pillow(stdscr, safe_addstr_fn):
    """Verifies Pillow library exists, installing it via pip if missing."""
    try:
        import PIL
        from PIL import Image
        return True
    except ImportError:
        height, width = stdscr.getmaxyx()
        stdscr.attron(curses.A_BOLD)
        safe_addstr_fn(height - 3, 2, "📦 Pillow missing. Installing Pillow library via pip... Please wait...", curses.color_pair(4))
        stdscr.attroff(curses.A_BOLD)
        stdscr.refresh()

        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "Pillow"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            import PIL
            from PIL import Image
            return True
        except Exception:
            return False
