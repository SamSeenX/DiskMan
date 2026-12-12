"""Open the platform file explorer on a given item."""
import os
import subprocess
import sys

from colorama import Fore, Style


def open_file_explorer(item_path, name):
    """Open the file explorer and highlight the selected item."""
    try:
        # Use the appropriate command based on the OS
        if sys.platform == 'darwin':  # macOS
            # On macOS, we can use the -R flag to reveal the item in Finder
            subprocess.run(['open', '-R', item_path])
            print(f"\n{Fore.GREEN}Opened parent folder with {Fore.YELLOW}{name}{Fore.GREEN} highlighted in Finder{Style.RESET_ALL}")
        elif sys.platform == 'win32':  # Windows
            # On Windows, we can use explorer /select to highlight the item
            subprocess.run(['explorer', '/select,', item_path])
            print(f"\n{Fore.GREEN}Opened parent folder with {Fore.YELLOW}{name}{Fore.GREEN} highlighted in Explorer{Style.RESET_ALL}")
        else:  # Linux and others
            # For Linux, we'll just open the parent directory
            # Most file managers don't have a standard way to highlight items
            parent_dir = os.path.dirname(item_path)
            subprocess.run(['xdg-open', parent_dir])
            print(f"\n{Fore.GREEN}Opened parent folder of {Fore.YELLOW}{name}{Fore.GREEN} in file manager{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}Note: {Fore.WHITE}You'll need to locate {Fore.YELLOW}{name}{Fore.WHITE} manually{Style.RESET_ALL}")

        # Add a small delay to make sure the file/folder opens
        print(f"{Fore.CYAN}The file explorer should now be open.{Style.RESET_ALL}")
        return True
    except Exception as e:
        print(f"\n{Fore.RED}Error opening parent folder: {e}{Style.RESET_ALL}")
        return False
