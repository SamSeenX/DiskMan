#!/usr/bin/env python3
"""
DiskMan V4 Curses - Zero-Dependency polished TUI using native curses.
"""
import os
import sys
import curses
import time
import json
import humanize
from concurrent.futures import ThreadPoolExecutor, as_completed

# Import extracted modules
from lib.theme import THEMES, apply_theme, load_theme_cache, save_theme_cache
from lib.curses_cache import du_cache
from lib.image_compress import (
    is_image_file,
    gather_images,
    get_creation_time,
    check_and_install_pillow,
    compress_single_image,
    compress_task
)
from lib.tui_draw import (
    draw_screen,
    show_modal_list,
    get_string_input,
    SPINNER_FRAMES,
    __version__
)

# Import other lib utilities
from lib.utils import open_file_explorer
from lib.file_operations import (
    delete_item,
    copy_item,
    move_item,
    export_report
)
from lib.bookmarks import add_bookmark, list_bookmarks
from lib.system_cache import scan_cache_folders, clear_folder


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


def _ask_validated(stdscr, prompt, default_val, parse):
    """Ask until input is valid, re-asking with an invalid-input notice; ESC (None) cancels.

    `parse` takes the lowercased/stripped input and returns (ok, result, error).
    Returns the parsed result, or None if the user cancels. Empty input never
    reaches `parse`: get_string_input substitutes `default_val` for it.
    """
    notice = ""
    while True:
        raw = get_string_input(stdscr, notice + prompt, default_val=default_val)
        if raw is None:
            return None
        ok, result, error = parse(raw.strip().lower())
        if ok:
            return result
        notice = f"⚠️ '{raw.strip()[:20]}' is invalid ({error}). Try again: "


def _ask_choice(stdscr, prompt, default_val, mapping, expected):
    """Ask until input is one of `mapping` keys; returns the mapped value or None on cancel."""
    def parse(value):
        if value in mapping:
            return True, mapping[value], ""
        return False, None, expected
    return _ask_validated(stdscr, prompt, default_val, parse)


# Remembered compression-wizard choices, persisted like the theme cache
# (~/.diskman/) so the wizard defaults to what the user last picked.
COMPRESSION_DEFAULTS_FILE = os.path.join(os.path.expanduser("~/.diskman"), "compression_defaults.json")

_COMPRESSION_BUILTIN_DEFAULTS = {
    'scope': 'f', 'confirm': 'y', 'recursive': 'y', 'format': 'j',
    'quality': 69, 'save_style': 'o', 'backup_loc': 'r',
    'max_width': 0, 'dry_run': 'n', 'workers': 1, 'remember': 'y',
}
_COMPRESSION_CHOICE_VALUES = {
    'scope': {'s', 'f'}, 'confirm': {'y', 'n'}, 'recursive': {'y', 'n'},
    'format': {'j', 'w'}, 'save_style': {'o', 'c'}, 'backup_loc': {'r', 'e'},
    'dry_run': {'y', 'n'}, 'remember': {'y', 'n'},
}
_COMPRESSION_INT_RANGES = {
    'quality': (1, 100), 'max_width': (0, 100000), 'workers': (1, 32),
}


def _validated_compression_defaults(raw):
    """Merge `raw` over built-in defaults, keeping only known, in-range values."""
    defaults = dict(_COMPRESSION_BUILTIN_DEFAULTS)
    if not isinstance(raw, dict):
        return defaults
    for key, allowed in _COMPRESSION_CHOICE_VALUES.items():
        if raw.get(key) in allowed:
            defaults[key] = raw[key]
    for key, (low, high) in _COMPRESSION_INT_RANGES.items():
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
            defaults[key] = value
    return defaults


def load_compression_defaults(path=COMPRESSION_DEFAULTS_FILE):
    """Load remembered wizard choices from ~/.diskman/compression_defaults.json (built-ins if absent/invalid)."""
    try:
        with open(path, "r") as f:
            return _validated_compression_defaults(json.load(f))
    except Exception:
        return dict(_COMPRESSION_BUILTIN_DEFAULTS)


def save_compression_defaults(choices, path=COMPRESSION_DEFAULTS_FILE):
    """Persist wizard choices to ~/.diskman/compression_defaults.json; IO errors are swallowed like the theme cache."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(_validated_compression_defaults(choices), f)
    except Exception:
        pass


def clear_compression_defaults(path=COMPRESSION_DEFAULTS_FILE):
    """Forget remembered wizard choices (next run falls back to built-in defaults)."""
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def curses_main(stdscr):
    # Setup standard locale for Unicode character rendering
    import locale
    locale.setlocale(locale.LC_ALL, '')

    # Setup curses terminal settings
    curses.use_default_colors()
    curses.curs_set(0) # Hide standard cursor block
    stdscr.keypad(True)
    stdscr.timeout(100) # Key read loop timeout in ms (non-blocking updates)

    # Initialize with saved theme from cache file
    theme_index = load_theme_cache()
    apply_theme(theme_index, stdscr)

    current_dir = os.path.realpath(os.getcwd())
    selected_idx = 0
    scroll_offset = 0
    spinner_frame = 0
    status_msg = None
    status_msg_time = 0

    items = du_cache.scan_directory_tree(current_dir)

    while True:
        # Clear status message after 4 seconds
        if status_msg and time.time() - status_msg_time > 4:
            status_msg = None

        # Fetch updates from background task scans
        if du_cache.check_and_clear_update_flag():
            items = du_cache.scan_directory_tree(current_dir)

        # Advance spinner animations
        spinner_frame = (spinner_frame + 1) % len(SPINNER_FRAMES)

        scroll_offset = draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)

        try:
            ch = stdscr.getch()
        except KeyboardInterrupt:
            du_cache.shutdown()
            break

        if ch == ord('q') or ch == ord('Q'):
            du_cache.shutdown()
            break

        elif ch == curses.KEY_DOWN:
            if selected_idx < len(items) - 1:
                selected_idx += 1

        elif ch == curses.KEY_UP:
            if selected_idx > 0:
                selected_idx -= 1

        elif ch in [curses.KEY_ENTER, 10, 13]: # Enter key select
            if len(items) > 0:
                name, _, is_dir, _, _ = items[selected_idx]
                target_path = os.path.realpath(os.path.join(current_dir, name))
                if is_dir:
                    current_dir = target_path
                    items = du_cache.scan_directory_tree(current_dir)
                    selected_idx = 0
                    scroll_offset = 0
                    status_msg = None
                    stdscr.clear() # Hard refresh screen
                else:
                    # Open file explorer/editor natively
                    open_file_explorer(target_path, name)

        elif ch in [curses.KEY_BACKSPACE, 127, 8]: # Backspace (navigate up directory)
            parent = os.path.realpath(os.path.dirname(current_dir))
            if parent != current_dir:
                current_dir = parent
                items = du_cache.scan_directory_tree(current_dir)
                selected_idx = 0
                scroll_offset = 0
                status_msg = None
                stdscr.clear() # Hard refresh screen

        elif ch in [ord('g'), ord('G')]: # Go to folder path
            init_val = current_dir if current_dir.endswith('/') else current_dir + '/'
            dest = get_string_input(stdscr, "Go to folder path:", autocomplete_path=True, initial_value=init_val)
            if dest is None:
                status_msg = "ℹ️ Go-to canceled."
                status_msg_time = time.time()
            elif dest:
                expanded = os.path.realpath(os.path.expanduser(dest))
                if os.path.isdir(expanded):
                    current_dir = expanded
                    items = du_cache.scan_directory_tree(current_dir)
                    selected_idx = 0
                    scroll_offset = 0
                    status_msg = f"📂 Switched to: {expanded}"
                    status_msg_time = time.time()
                    stdscr.clear()
                else:
                    status_msg = "❌ Invalid directory path."
                    status_msg_time = time.time()

        elif ch == ord('r') or ch == ord('R'): # Force Directory Rescan
            items = du_cache.scan_directory_tree(current_dir)
            selected_idx = 0
            scroll_offset = 0
            status_msg = "🔄 Directory rescan triggered."
            status_msg_time = time.time()
            stdscr.clear() # Hard refresh screen

        elif ch in [ord('f'), ord('F'), ord('/')]: # Filter items by text query
            query = get_string_input(stdscr, "Filter query (empty to clear):")
            du_cache.set_filter(query if query else None)
            items = du_cache.scan_directory_tree(current_dir)
            selected_idx = 0
            scroll_offset = 0
            status_msg = f"🔍 Filter set to: '{query}'" if query else "🔍 Filter cleared."
            status_msg_time = time.time()

        elif ch in [ord('a'), ord('A')]: # Bookmark current folder
            success, msg = add_bookmark(current_dir)
            status_msg = f"🔖 {msg}"
            status_msg_time = time.time()

        elif ch in [ord('b'), ord('B')]: # View and manage saved bookmarks list
            bookmarks_data = list_bookmarks()
            if not bookmarks_data:
                status_msg = "🔖 No bookmarks saved. Press 'A' to bookmark current directory."
                status_msg_time = time.time()
            else:
                bookmarks = [path for _, path in bookmarks_data]
                def draw_bg():
                    draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
                
                sel_idx = show_modal_list(stdscr, "Select Bookmark", bookmarks, draw_bg)
                if sel_idx is not None:
                    target = bookmarks[sel_idx]
                    if os.path.isdir(target):
                        current_dir = target
                        items = du_cache.scan_directory_tree(current_dir)
                        selected_idx = 0
                        scroll_offset = 0
                        status_msg = f"🔖 Jumped to: {target}"
                        status_msg_time = time.time()
                        stdscr.clear() # Hard refresh screen

        elif ch in [ord('s'), ord('S')]: # Cycle sort options
            sort_mode = du_cache.cycle_sort()
            items = du_cache.scan_directory_tree(current_dir)
            selected_idx = 0
            scroll_offset = 0
            status_msg = f"🔀 Sort mode changed to: {sort_mode.upper()}"
            status_msg_time = time.time()

        elif ch in [ord('t'), ord('T')]: # Show largest files in the tree
            files = du_cache.get_largest_files(current_dir, limit=20)
            if not files:
                status_msg = "⚠️ No files found."
                status_msg_time = time.time()
            else:
                options = [f"{humanize.naturalsize(f[2]):<10} │ {f[1]} ({f[5]})" for f in files]
                def draw_bg():
                    draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
                
                sel_idx = show_modal_list(stdscr, "Largest Files", options, draw_bg)
                if sel_idx is not None:
                    target_file = files[sel_idx][0]
                    target_dir = os.path.dirname(target_file)
                    if os.path.isdir(target_dir):
                        current_dir = os.path.realpath(target_dir)
                        items = du_cache.scan_directory_tree(current_dir)
                        selected_idx = 0
                        for idx, item in enumerate(items):
                            if item[0] == os.path.basename(target_file):
                                selected_idx = idx
                                break
                        scroll_offset = 0
                        stdscr.clear() # Hard refresh screen

        elif ch in [ord('u'), ord('U')]: # Find duplicate files
            dups = du_cache.find_duplicates(current_dir)
            if not dups:
                status_msg = "✅ No duplicates found."
                status_msg_time = time.time()
            else:
                options = [f"{humanize.naturalsize(d['wasted']):<10} wasted │ {d['count']} files of {humanize.naturalsize(d['size'])}" for d in dups]
                def draw_bg():
                    draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
                
                sel_idx = show_modal_list(stdscr, "Duplicates", options, draw_bg)
                if sel_idx is not None:
                    group = dups[sel_idx]
                    dup_paths = group['files']
                    dup_options = [f"Focus: {os.path.basename(p)} ({os.path.dirname(p)})" for p in dup_paths]
                    
                    sel_path_idx = show_modal_list(stdscr, "Duplicate Group Details", dup_options, draw_bg)
                    if sel_path_idx is not None:
                        target_file = dup_paths[sel_path_idx]
                        target_dir = os.path.dirname(target_file)
                        if os.path.isdir(target_dir):
                            current_dir = os.path.realpath(target_dir)
                            items = du_cache.scan_directory_tree(current_dir)
                            selected_idx = 0
                            for idx, item in enumerate(items):
                                if item[0] == os.path.basename(target_file):
                                    selected_idx = idx
                                    break
                            scroll_offset = 0
                            stdscr.clear() # Hard refresh screen

        elif ch in [ord('w'), ord('W')]: # Wipe System Cache / temp folders
            cache_folders = scan_cache_folders()
            options = [f"{humanize.naturalsize(c[3]):<10} │ {c[2]} ({c[0]})" for c in cache_folders]
            def draw_bg():
                draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
            
            sel_idx = show_modal_list(stdscr, "System Cache Cleaner", options, draw_bg)
            if sel_idx is not None:
                folder_info = cache_folders[sel_idx]
                path, name, desc, size, _ = folder_info
                confirm = get_string_input(stdscr, f"Clear all files in {name}? Type 'yes':")
                if confirm.lower() == "yes":
                    success, msg, freed = clear_folder(path)
                    if success:
                        status_msg = f"✅ Freed {humanize.naturalsize(freed)}: {msg}"
                        items = du_cache.scan_directory_tree(current_dir)
                    else:
                        status_msg = f"❌ Error: {msg}"
                    status_msg_time = time.time()

        elif ch == ord('v'): # Cycle color themes forward
            theme_index = (theme_index + 1) % len(THEMES)
            apply_theme(theme_index, stdscr)
            save_theme_cache(theme_index)
            status_msg = f"🎨 Theme changed to: {THEMES[theme_index][0]}"
            status_msg_time = time.time()

        elif ch == ord('V'): # Cycle color themes backward (Shift + V)
            theme_index = (theme_index - 1) % len(THEMES)
            apply_theme(theme_index, stdscr)
            save_theme_cache(theme_index)
            status_msg = f"🎨 Theme changed to: {THEMES[theme_index][0]}"
            status_msg_time = time.time()

        elif ch == ord('x') or ch == ord('X'): # Export directory CSV report
            confirm = get_string_input(stdscr, "Export CSV report? (y/n):")
            if confirm.lower() == 'y':
                success, result = export_report(current_dir, items)
                status_msg = f"📄 Exported CSV to: {result}" if success else f"❌ Export failed: {result}"
                status_msg_time = time.time()

        elif ch == ord('d'): # Delete to Trash
            if len(items) > 0:
                name, _, _, _, _ = items[selected_idx]
                path = os.path.realpath(os.path.join(current_dir, name))
                confirm = get_string_input(stdscr, f"Move '{name}' to Trash? Type 'yes' to confirm:")
                if confirm is None:
                    status_msg = "ℹ️ Delete canceled."
                    status_msg_time = time.time()
                elif confirm.lower() == 'yes':
                    success, msg = delete_item(path, use_trash=True)
                    if success:
                        status_msg = f"🗑️ Moved to Trash: '{name}'"
                        items = du_cache.scan_directory_tree(current_dir)
                        selected_idx = max(0, selected_idx - 1)
                    else:
                        status_msg = f"❌ Error: {msg}"
                    status_msg_time = time.time()

        elif ch == ord('D'): # Permanent delete
            if len(items) > 0:
                name, _, _, _, _ = items[selected_idx]
                path = os.path.realpath(os.path.join(current_dir, name))
                confirm = get_string_input(stdscr, f"PERMANENTLY delete '{name}'? Type 'yes' to confirm:")
                if confirm is None:
                    status_msg = "ℹ️ Delete canceled."
                    status_msg_time = time.time()
                elif confirm.lower() == 'yes':
                    success, msg = delete_item(path, use_trash=False)
                    if success:
                        status_msg = f"💥 Permanently deleted: '{name}'"
                        items = du_cache.scan_directory_tree(current_dir)
                        selected_idx = max(0, selected_idx - 1)
                    else:
                        status_msg = f"❌ Error: {msg}"
                    status_msg_time = time.time()

        elif ch in [ord('m'), ord('M')]: # Move selected item
            if len(items) > 0:
                name, _, _, _, _ = items[selected_idx]
                path = os.path.realpath(os.path.join(current_dir, name))
                dest = get_string_input(stdscr, f"Move '{name}' to folder path:")
                if dest is None:
                    status_msg = "ℹ️ Move canceled."
                    status_msg_time = time.time()
                elif dest and os.path.isdir(dest):
                    success, result = move_item(path, dest)
                    if success:
                        status_msg = f"🚚 Moved '{name}' to '{dest}'"
                        items = du_cache.scan_directory_tree(current_dir)
                        selected_idx = max(0, selected_idx - 1)
                    else:
                        status_msg = f"❌ Error: {result}"
                    status_msg_time = time.time()
                elif dest:
                    status_msg = "❌ Invalid destination path."
                    status_msg_time = time.time()

        elif ch in [ord('c'), ord('C')]: # Copy selected item
            if len(items) > 0:
                name, _, _, _, _ = items[selected_idx]
                path = os.path.realpath(os.path.join(current_dir, name))
                dest = get_string_input(stdscr, f"Copy '{name}' to folder path:")
                if dest is None:
                    status_msg = "ℹ️ Copy canceled."
                    status_msg_time = time.time()
                elif dest and os.path.isdir(dest):
                    success, result = copy_item(path, dest)
                    status_msg = f"📋 Copied '{name}' to '{dest}'" if success else f"❌ Error: {result}"
                    status_msg_time = time.time()
                elif dest:
                    status_msg = "❌ Invalid destination path."
                    status_msg_time = time.time()

        elif ch in [ord('i'), ord('I')]: # Image compression feature
            if not check_and_install_pillow(stdscr, safe_addstr_fn=stdscr.addstr):
                status_msg = "❌ Error: Failed to import/install Pillow library."
                status_msg_time = time.time()
                continue
                
            from PIL import Image

            # Default selections wizard (invalid answers re-ask; ESC cancels).
            # Prompt defaults come from remembered choices (~/.diskman), built-ins if none saved.
            saved_defaults = load_compression_defaults()
            # 1. Scope
            scope = _ask_choice(stdscr, "Compress: [s]elected file, or [f]older?", saved_defaults['scope'],
                                  {'s': 's', 'f': 'f'}, "enter s or f")
            if scope is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue
                
            target_files = []
            target_root = None
            recursive = False
            # Track answers for "remember choices" (prompt 11); prompts that a
            # branch never asks keep their loaded default.
            confirm_choice = saved_defaults['confirm']
            recursive_choice = saved_defaults['recursive']
            backup_loc_choice = saved_defaults['backup_loc']
            
            if scope == 's':
                if len(items) > 0:
                    name, _, is_dir, _, _ = items[selected_idx]
                    path = os.path.realpath(os.path.join(current_dir, name))
                    if is_dir:
                        # 2. Confirm folder
                        confirm_dir = _ask_validated(stdscr, f"Compress images inside folder '{name}'? ([y]es/[n]o)", saved_defaults['confirm'], _parse_yes_no)
                        if confirm_dir is None or not confirm_dir:
                            status_msg = "ℹ️ Compression canceled."
                            status_msg_time = time.time()
                            continue
                        confirm_choice = 'y' if confirm_dir else 'n'
                        # 3. Recursive
                        recursive = _ask_validated(stdscr, "Compress recursively? ([y]es/[n]o)", saved_defaults['recursive'], _parse_yes_no)
                        if recursive is None:
                            status_msg = "ℹ️ Compression canceled."
                            status_msg_time = time.time()
                            continue
                        recursive_choice = 'y' if recursive else 'n'
                        target_root = path
                        target_files = gather_images(path, recursive=recursive)
                    else:
                        if is_image_file(path):
                            target_files = [path]
                            target_root = os.path.dirname(path)
                        else:
                            status_msg = "❌ Selected file is not a supported image format."
                            status_msg_time = time.time()
                            continue
            else:
                # 3. Recursive
                recursive = _ask_validated(stdscr, "Compress recursively? ([y]es/[n]o)", saved_defaults['recursive'], _parse_yes_no)
                if recursive is None:
                    status_msg = "ℹ️ Compression canceled."
                    status_msg_time = time.time()
                    continue
                recursive_choice = 'y' if recursive else 'n'
                target_root = current_dir
                target_files = gather_images(current_dir, recursive=recursive)
                
            if not target_files:
                status_msg = "⚠️ No matching image files found."
                status_msg_time = time.time()
                continue
                
            # 4. Output format
            out_format = _ask_choice(stdscr, "Output format ([w]ebp/[j]peg)", saved_defaults['format'],
                                     {'w': 'webp', 'webp': 'webp', 'j': 'jpeg', 'jpeg': 'jpeg'},
                                     "enter w or j")
            if out_format is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue

            # 5. Quality
            quality = _ask_validated(stdscr, "Compression quality (1-100)", str(saved_defaults['quality']), _parse_quality)
            if quality is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue
 
            # 6. Save style
            save_style = _ask_choice(stdscr, "Save: [o]riginals in subfolder, or [c]ompressed in subfolder? (o/c)", saved_defaults['save_style'],
                                     {'o': 'o', 'originals': 'o', 'c': 'c', 'compressed': 'c'},
                                     "enter o or c")
            if save_style is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue
            
            compression_root = None
            if recursive and save_style == 'o':
                # 7. Backup location
                backup_loc = _ask_choice(stdscr, "Save originals in: [r]oot directory or [e]ach relative directory? (r/e)", saved_defaults['backup_loc'],
                                         {'r': 'root', 'root': 'root', 'e': 'each', 'each': 'each', 'relative': 'each'},
                                         "enter r or e")
                if backup_loc is None:
                    status_msg = "ℹ️ Compression canceled."
                    status_msg_time = time.time()
                    continue
                backup_loc_choice = 'r' if backup_loc == 'root' else 'e'
                if backup_loc == 'root':
                    compression_root = target_root

            # 8. Max width (0 = keep original size)
            max_width = _ask_validated(stdscr, "Max width in pixels (0 = keep original size)", str(saved_defaults['max_width']), _parse_max_width)
            if max_width is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue

            # 9. Dry run (preview only, no files changed)
            dry_run = _ask_validated(stdscr, "Dry run only (no files changed)? ([y]es/[n]o)", saved_defaults['dry_run'], _parse_yes_no)
            if dry_run is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue

            # 10. Parallel workers
            workers = _ask_validated(stdscr, "Parallel workers (1-32)", str(saved_defaults['workers']), _parse_workers)
            if workers is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue

            # 11. Remember choices as defaults next time
            remember = _ask_validated(stdscr, "Remember these choices as defaults next time? ([y]es/[n]o)", saved_defaults['remember'], _parse_yes_no)
            if remember is None:
                status_msg = "ℹ️ Compression canceled."
                status_msg_time = time.time()
                continue

            choices = {
                'scope': scope,
                'confirm': confirm_choice,
                'recursive': recursive_choice,
                'format': 'j' if out_format == 'jpeg' else 'w',
                'quality': quality,
                'save_style': save_style,
                'backup_loc': backup_loc_choice,
                'max_width': max_width,
                'dry_run': 'y' if dry_run else 'n',
                'workers': workers,
                'remember': 'y' if remember else 'n',
            }
            if remember:
                save_compression_defaults(choices)
            else:
                clear_compression_defaults()
                
            # Sort chronologically by birthtime/mtime to preserve timeline order
            target_files.sort(key=get_creation_time)

            total_images = len(target_files)
            compressed_count = 0
            total_saved = 0
            processed_count = 0
            skip_reasons = {}
            cancelled = False

            def _record_result(result):
                nonlocal compressed_count, total_saved, processed_count
                success, saved_bytes, reason = result
                processed_count += 1
                if success:
                    compressed_count += 1
                    total_saved += saved_bytes
                else:
                    skip_reasons[reason] = skip_reasons.get(reason, 0) + 1

            action = "Dry-running" if dry_run else "Compressing"
            # Poll for ESC between files (timeout 0 = non-blocking getch);
            # restore the main loop's timeout(100) afterwards.
            stdscr.timeout(0)
            try:
                if workers > 1 and total_images > 1:
                    draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                f"⚙️ {action} images in parallel ({workers} workers)... ESC to cancel.")
                    executor = ThreadPoolExecutor(max_workers=workers)
                    futures = {
                        executor.submit(compress_task, (filepath, out_format, quality, save_style, compression_root, max_width, dry_run)): filepath
                        for filepath in target_files
                    }
                    recorded = set()
                    try:
                        for future in as_completed(futures):
                            if stdscr.getch() == 27:  # ESC cancels remaining work
                                cancelled = True
                                for pending in futures:
                                    pending.cancel()
                                break
                            recorded.add(future)
                            _record_result(future.result())
                            draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                        f"⚙️ {action} image {processed_count}/{total_images}... ESC to cancel.")
                    finally:
                        executor.shutdown(wait=True)
                    if cancelled:
                        # Count anything that finished while shutting down but was not yet recorded.
                        for future in futures:
                            if future in recorded or future.cancelled() or not future.done():
                                continue
                            try:
                                _record_result(future.result())
                            except Exception:
                                pass
                else:
                    for idx, filepath in enumerate(target_files):
                        if stdscr.getch() == 27:  # ESC cancels remaining files
                            cancelled = True
                            break
                        # Live status indicator
                        progress_msg = f"⚙️ {action} image {idx+1}/{total_images}... ({os.path.basename(filepath)})"
                        draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, progress_msg)
                        _record_result(compress_single_image(filepath, out_format, quality, save_style=save_style, compression_root=compression_root, max_width=max_width, dry_run=dry_run))
            finally:
                stdscr.timeout(100)

            reason_labels = {
                'not_smaller': 'not smaller',
                'backup_exists': 'backup exists',
                'output_exists': 'output exists',
                'collision': 'name collision',
                'animated': 'animated (skipped)',
                'error': 'failed',
            }
            skip_detail = ", ".join(f"{count} {reason_labels.get(r, r)}" for r, count in skip_reasons.items())
            if cancelled:
                verb = "Dry run canceled" if dry_run else "Compression canceled"
                status_msg = f"ℹ️ {verb} after {processed_count}/{total_images} images."
                if compressed_count > 0:
                    amount = humanize.naturalsize(total_saved)
                    status_msg += f" Would save {amount}." if dry_run else f" Saved {amount}."
                    if not dry_run:
                        items = du_cache.scan_directory_tree(current_dir)
                if skip_detail:
                    status_msg += f" Skipped: {skip_detail}."
            elif dry_run:
                if compressed_count > 0:
                    status_msg = f"🧪 Dry run done! Would compress {compressed_count}/{total_images} images. Would save ~{humanize.naturalsize(total_saved)}. No files changed."
                    if skip_detail:
                        status_msg += f" Skipped: {skip_detail}."
                elif skip_detail:
                    status_msg = f"🧪 Dry run done. Nothing would compress ({skip_detail}). No files changed."
                else:
                    status_msg = "🧪 Dry run done. No files changed."
            elif compressed_count > 0:
                status_msg = f"✅ Done! Compressed {compressed_count}/{total_images} images. Saved {humanize.naturalsize(total_saved)}."
                if skip_detail:
                    status_msg += f" Skipped: {skip_detail}."
                items = du_cache.scan_directory_tree(current_dir)
            elif skip_detail:
                status_msg = f"ℹ️ Done. Nothing compressed ({skip_detail})."
            else:
                status_msg = "ℹ️ Done. Original files were already smaller than compressed versions."
            status_msg_time = time.time()

        elif ch == curses.KEY_RESIZE: # Dynamically handles terminal window resizing
            stdscr.clear()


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
