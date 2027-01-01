#!/usr/bin/env python3
"""
DiskMan V4 Curses - Zero-Dependency polished TUI using native curses.
"""
import curses
import os
import sys

from lib.curses_cache import du_cache
from lib.app.loop import curses_main

# Re-exported for compatibility: these used to live in this file before the
# app was split into lib/app/.
from lib.app.compression_defaults import (  # noqa: F401
    COMPRESSION_DEFAULTS_FILE,
    clear_compression_defaults,
    load_compression_defaults,
    save_compression_defaults,
)


def print_exit_message():
    """Prints a beautiful, colored goodbye message upon exit."""
    try:
        from colorama import Fore, Style, init
        init(autoreset=True)
        print(f"\n{Fore.GREEN}{Style.BRIGHT}Thanks for using DiskMan V4!{Style.RESET_ALL}")
        print(f"{Fore.CYAN}Made with ❤️  by {Fore.YELLOW}{Style.BRIGHT}SamSeen{Style.RESET_ALL}")
        print(f"{Fore.MAGENTA}☕ If you found this useful: {Fore.BLUE}{Style.BRIGHT}https://buymeacoffee.com/samseen{Style.RESET_ALL}\n")
    except ImportError:
        # Fallback if colorama is not installed in runtime environment
        print("\nThanks for using DiskMan V4!")
        print("Made with ❤️  by SamSeen")
        print("☕ If you found this useful: https://buymeacoffee.com/samseen\n")


def main():
    args = sys.argv[1:]

    if '-h' in args or '--help' in args:
        from lib.tui.constants import __version__
        print(f"DiskMan V4 ({__version__}) - Advanced Disk Space Analyzer")
        print("\nUsage:")
        print("  diskman            Launch the interactive curses TUI")
        print("  diskman --web      Launch the web dashboard")
        print("  diskman --version  Show version and exit")
        print("  diskman --help     Show this help message and exit")
        return

    if '-v' in args or '--version' in args:
        from lib.tui.constants import __version__
        print(f"DiskMan {__version__}")
        return

    # `diskman --web` serves the browser dashboard instead of the TUI
    if '--web' in args:
        from lib.web_server import start_dashboard
        du_cache.scan_directory_tree(os.getcwd())
        try:
            start_dashboard(du_cache, os.getcwd())
        except KeyboardInterrupt:
            pass
        finally:
            du_cache.shutdown()
        return

    try:
        curses.wrapper(curses_main)
    except KeyboardInterrupt:
        pass
    finally:
        du_cache.shutdown()
    print_exit_message()
    sys.exit(0)


if __name__ == "__main__":
    main()
