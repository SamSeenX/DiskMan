#!/usr/bin/env python3
"""
DiskMan V4 Curses - Zero-Dependency polished TUI using native curses.
"""
import os
import sys
import curses
import time
import json
import threading
import humanize
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

# Import extracted modules
from lib.theme import THEMES, apply_theme, load_theme_cache, save_theme_cache
from lib.curses_cache import du_cache
from lib.image_compress import (
    is_image_file,
    gather_images,
    get_creation_time,
    check_and_install_pillow,
    compress_single_image,
    default_workers
)
from lib.video_compress import (
    is_video_file,
    gather_videos,
    ffmpeg_available,
    compress_single_video
)
from lib.tui_draw import (
    draw_screen,
    show_modal_list,
    show_wait_modal,
    get_string_input,
    INPUT_BACK,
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
from lib.system_cache import scan_cache_folders, clear_folder, open_in_file_manager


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


# Remembered compression-wizard choices, persisted like the theme cache
# (~/.diskman/) so the wizard defaults to what the user last picked.
COMPRESSION_DEFAULTS_FILE = os.path.join(os.path.expanduser("~/.diskman"), "compression_defaults.json")

_COMPRESSION_BUILTIN_DEFAULTS = {
    'scope': 'f', 'confirm': 'y', 'recursive': 'y', 'format': 'j',
    'quality': 69, 'save_style': 'o', 'backup_loc': 'r',
    'max_width': 0, 'dry_run': 'n', 'workers': default_workers(), 'remember': 'y',
    'media': 'i', 'video_container': 'm', 'crf': 23, 'video_audio': 'c',
    # Video codec/sizing default to the smaller HEVC + capped-bitrate path
    # (Mac/modern-device optimized); 'u' is universal H.264 for TV/older
    # devices, 'w' is VP9/WebM. Older saved files without these keys migrate
    # to these built-ins. target_pct stays at 75: 55 visibly softened
    # detailed footage, and the bitrate floor in lib/video_compress.py
    # already prevents over-compressing low-bitrate sources.
    'video_codec': 'h', 'video_sizing': 'b', 'target_pct': 75,
    # Opt-in: keep video outputs that come out larger than the input
    # (e.g. HEVC→H.264 for a TV that can't play HEVC). Default off.
    'allow_larger': 'n',
}
_COMPRESSION_CHOICE_VALUES = {
    'scope': {'s', 'f'}, 'confirm': {'y', 'n'}, 'recursive': {'y', 'n'},
    'format': {'j', 'w'}, 'save_style': {'o', 'c'}, 'backup_loc': {'r', 'e'},
    'dry_run': {'y', 'n'}, 'remember': {'y', 'n'},
    'media': {'i', 'v', 'b'}, 'video_container': {'m', 'w', 'k'},
    'video_audio': {'c', 'd'}, 'video_codec': {'h', 'u', 'w'},
    'video_sizing': {'b', 'c'}, 'allow_larger': {'y', 'n'},
}
_COMPRESSION_INT_RANGES = {
    'quality': (1, 100), 'max_width': (0, 100000), 'workers': (1, 32), 'crf': (0, 51),
    'target_pct': (10, 100),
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

    dirty = True # Force the first paint, then repaint only on changes
    while True:
        # Clear status message after 4 seconds
        if status_msg and time.time() - status_msg_time > 4:
            status_msg = None
            dirty = True

        # Fetch updates from background task scans
        if du_cache.check_and_clear_update_flag():
            items = du_cache.scan_directory_tree(current_dir)
            dirty = True

        # Advance spinner animations only while background scans are running
        if du_cache.is_scanning():
            spinner_frame = (spinner_frame + 1) % len(SPINNER_FRAMES)
            dirty = True

        # Only repaint when something actually changed (idle loop otherwise)
        if dirty:
            scroll_offset = draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
            dirty = False

        try:
            ch = stdscr.getch()
        except KeyboardInterrupt:
            du_cache.shutdown()
            break

        if ch == -1: # No key within the timeout - nothing to handle or redraw
            continue

        dirty = True # Any key may change visible state; handlers below repaint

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
            cancel_event = threading.Event()
            dup_result = {}
            def _find_dups_worker():
                try:
                    dup_result['dups'] = du_cache.find_duplicates(current_dir, cancel_event=cancel_event)
                except Exception:
                    dup_result['dups'] = []
            dup_thread = threading.Thread(target=_find_dups_worker, daemon=True)
            dup_thread.start()
            def draw_dup_bg():
                draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
            finished = show_wait_modal(stdscr, "Finding duplicates...", draw_dup_bg,
                                       lambda: not dup_thread.is_alive(), cancel_event)
            dups = (dup_result.get('dups') or []) if finished else None
            if dups is None:
                status_msg = "⏹ Duplicate search cancelled."
                status_msg_time = time.time()
            elif not dups:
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
            options = []
            for c in cache_folders:
                marker = "📂 opens folder │ " if c[5] == 'open' else ""
                options.append(f"{marker}{humanize.naturalsize(c[3]):<10} │ {c[2]} ({c[0]})")
            def draw_bg():
                draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame, status_msg)
            
            sel_idx = show_modal_list(stdscr, "System Cache Cleaner", options, draw_bg)
            if sel_idx is not None:
                folder_info = cache_folders[sel_idx]
                path, name, desc, size, _, action = folder_info
                if action == 'open':
                    # User data (e.g. Trash): open it so the user decides what to delete
                    if open_in_file_manager(path):
                        status_msg = f"📂 Opened {name} - review and delete what you like"
                    else:
                        status_msg = f"❌ Could not open {path}"
                    status_msg_time = time.time()
                else:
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

        elif ch in [ord('i'), ord('I')]: # Media compression feature (images and/or videos)
            # Default selections wizard (invalid answers re-ask; ESC cancels).
            # Prompt defaults come from remembered choices (~/.diskman), built-ins if none saved.
            # Flow: scope first — a selected file routes by its own type (image
            # questions for images, video questions for videos, bail for neither);
            # a folder asks which media types to include.
            saved_defaults = load_compression_defaults()
            # Answers so far; each prompt defaults to the last answer given
            # (or the remembered choice), so Enter keeps it when stepping
            # back and forward again. Backspace/Delete on an empty answer
            # box goes back to the previous question; ESC cancels.
            ans = dict(saved_defaults)
            # Track answers for "remember choices"; prompts a branch never asks
            # keep their loaded default.
            confirm_choice = saved_defaults['confirm']
            recursive_choice = saved_defaults['recursive']
            backup_loc_choice = saved_defaults['backup_loc']
            media_choice = saved_defaults['media']
            format_choice = saved_defaults['format']
            quality_choice = saved_defaults['quality']
            container_choice_saved = saved_defaults['video_container']
            crf_choice = saved_defaults['crf']
            audio_choice_saved = saved_defaults['video_audio']
            codec_choice_saved = saved_defaults['video_codec']
            sizing_choice_saved = saved_defaults['video_sizing']
            target_pct_choice = saved_defaults['target_pct']
            allow_larger_choice = saved_defaults['allow_larger']
            _CODEC_FROM_SHORT = {'h': 'hevc', 'u': 'avc', 'w': 'vp9'}
            _SIZING_FROM_SHORT = {'b': 'bitrate', 'c': 'crf'}

            scope = None
            recursive = False
            save_style = None
            backup_loc = None
            out_format = None
            quality = None
            container = None
            crf = None
            video_codec = _CODEC_FROM_SHORT[codec_choice_saved]
            video_sizing_mode = _SIZING_FROM_SHORT[sizing_choice_saved]
            target_pct = target_pct_choice
            allow_larger = False
            audio_mode = None
            max_width = 0
            dry_run = False
            workers = 1
            remember = True
            route = None
            folder_path = None
            target_root = None
            image_files = []
            video_files = []
            selected_name = None

            def compute_route():
                nonlocal route, folder_path, target_root, image_files, video_files, media_choice, selected_name
                image_files = []
                video_files = []
                selected_name = None
                if scope == 's' and len(items) > 0:
                    name, _, is_dir, _, _ = items[selected_idx]
                    path = os.path.realpath(os.path.join(current_dir, name))
                    if is_dir:
                        route = 'sel_dir'
                        folder_path = path
                        target_root = None
                        selected_name = name
                    elif is_image_file(path):
                        route = 'sel_image'
                        folder_path = None
                        target_root = os.path.dirname(path)
                        image_files = [path]
                        media_choice = 'i'
                    elif is_video_file(path):
                        route = 'sel_video'
                        folder_path = None
                        target_root = os.path.dirname(path)
                        video_files = [path]
                        media_choice = 'v'
                    else:
                        route = 'unsupported'
                        folder_path = None
                        target_root = None
                else:
                    route = 'folder'
                    folder_path = current_dir
                    target_root = None

            def prepare():
                # (Re)gather files for the current scope/media/recursive answers
                # and check the tools they need. Returns an error status or None.
                nonlocal image_files, video_files, target_root
                if route in ('folder', 'sel_dir'):
                    target_root = folder_path
                    image_files = gather_images(folder_path, recursive=recursive) if media_choice in ('i', 'b') else []
                    video_files = gather_videos(folder_path, recursive=recursive) if media_choice in ('v', 'b') else []
                if not image_files and not video_files:
                    return "⚠️ No matching media files found."
                if image_files and not check_and_install_pillow(stdscr, safe_addstr_fn=stdscr.addstr):
                    return "❌ Error: Failed to import/install Pillow library."
                if video_files and not ffmpeg_available():
                    return "❌ ffmpeg/ffprobe not found. Install with: brew install ffmpeg"
                return None

            STEPS = ['scope', 'confirm', 'recursive', 'media', 'save_style', 'backup_loc',
                     'format', 'quality', 'video_codec', 'container', 'video_sizing',
                     'crf', 'target_pct', 'audio', 'allow_larger',
                     'max_width', 'dry_run', 'workers', 'remember']

            def visible(step):
                if step == 'confirm':
                    return route == 'sel_dir'
                if step in ('recursive', 'media'):
                    return route in ('sel_dir', 'folder')
                if step == 'backup_loc':
                    return bool(recursive and save_style == 'o')
                if step in ('format', 'quality'):
                    return bool(image_files)
                if step in ('video_codec', 'video_sizing', 'audio', 'allow_larger'):
                    return bool(video_files)
                if step == 'container':
                    # VP9 forces WebM; HEVC still lets the user pick mp4/mkv.
                    return bool(video_files) and video_codec != 'vp9'
                if step == 'crf':
                    return bool(video_files) and video_sizing_mode == 'crf'
                if step == 'target_pct':
                    return bool(video_files) and video_sizing_mode == 'bitrate'
                return True

            def find_step(start, direction):
                i = start + direction
                while 0 <= i < len(STEPS):
                    if visible(STEPS[i]):
                        return i
                    i += direction
                return None

            wizard_aborted = False
            step_idx = 0
            while True:
                step = STEPS[step_idx]
                confirm_dir = None
                media = None
                if step == 'scope':
                    scope = _ask_choice(stdscr, "Compress: [s]elected file, or [f]older?", ans['scope'],
                                        {'s': 's', 'f': 'f'}, "enter s or f", allow_back=True)
                    result = scope
                elif step == 'confirm':
                    confirm_dir = _ask_validated(stdscr, f"Compress media inside folder '{selected_name}'? ([y]es/[n]o)", ans['confirm'], _parse_yes_no, allow_back=True)
                    result = confirm_dir
                elif step == 'recursive':
                    recursive = _ask_validated(stdscr, "Compress recursively? ([y]es/[n]o)", ans['recursive'], _parse_yes_no, allow_back=True)
                    result = recursive
                elif step == 'media':
                    media = _ask_choice(stdscr, "Media to compress: [i]mages, [v]ideos, or [b]oth?", ans['media'],
                                        {'i': 'i', 'image': 'i', 'images': 'i',
                                         'v': 'v', 'video': 'v', 'videos': 'v',
                                         'b': 'b', 'both': 'b', 'all': 'b'},
                                        "enter i, v or b", allow_back=True)
                    result = media
                elif step == 'save_style':
                    save_style = _ask_choice(stdscr, "Save: [o]riginals in subfolder, or [c]ompressed in subfolder? (o/c)", ans['save_style'],
                                             {'o': 'o', 'originals': 'o', 'c': 'c', 'compressed': 'c'},
                                             "enter o or c", allow_back=True)
                    result = save_style
                elif step == 'backup_loc':
                    backup_loc = _ask_choice(stdscr, "Save originals in: [r]oot directory or [e]ach relative directory? (r/e)", ans['backup_loc'],
                                             {'r': 'root', 'root': 'root', 'e': 'each', 'each': 'each', 'relative': 'each'},
                                             "enter r or e", allow_back=True)
                    result = backup_loc
                elif step == 'format':
                    out_format = _ask_choice(stdscr, "Output format ([w]ebp/[j]peg)", ans['format'],
                                             {'w': 'webp', 'webp': 'webp', 'j': 'jpeg', 'jpeg': 'jpeg'},
                                             "enter w or j", allow_back=True)
                    result = out_format
                elif step == 'quality':
                    quality = _ask_validated(stdscr, "Compression quality (1-100)", str(ans['quality']), _parse_quality, allow_back=True)
                    result = quality
                elif step == 'video_codec':
                    video_codec = _ask_choice(stdscr, "Codec: [h]EVC smaller (Mac/modern; some TVs can't play) or [u]niversal H.264 (TV-safe)? [w]ebm/VP9?", ans['video_codec'],
                                              {'h': 'hevc', 'hevc': 'hevc', 'u': 'avc', 'a': 'avc', 'h264': 'avc', 'universal': 'avc', 'w': 'vp9', 'vp9': 'vp9', 'webm': 'vp9'},
                                              "enter h, u or w", allow_back=True)
                    result = video_codec
                elif step == 'container':
                    if video_codec == 'hevc':
                        container_default = 'm' if ans['video_container'] == 'w' else ans['video_container']
                        container = _ask_choice(stdscr, "Video container ([m]p4/m[k]v)", container_default,
                                                {'m': 'mp4', 'mp4': 'mp4', 'k': 'mkv', 'mkv': 'mkv'},
                                                "enter m or k", allow_back=True)
                    else:
                        container = _ask_choice(stdscr, "Video container ([m]p4/[w]ebm/m[k]v)", ans['video_container'],
                                                {'m': 'mp4', 'mp4': 'mp4', 'w': 'webm', 'webm': 'webm', 'k': 'mkv', 'mkv': 'mkv'},
                                                "enter m, w or k", allow_back=True)
                    result = container
                elif step == 'video_sizing':
                    video_sizing_mode = _ask_choice(stdscr, "Size videos by: [b]itrate (% of source) or [c]RF quality?", ans['video_sizing'],
                                                    {'b': 'bitrate', 'bitrate': 'bitrate', 'c': 'crf', 'crf': 'crf'},
                                                    "enter b or c", allow_back=True)
                    result = video_sizing_mode
                elif step == 'crf':
                    crf = _ask_validated(stdscr, "Video quality CRF (0-51, lower is better)", str(ans['crf']), _parse_crf, allow_back=True)
                    result = crf
                elif step == 'target_pct':
                    target_pct = _ask_validated(stdscr, "Target bitrate as % of source video bitrate (10-100)", str(ans['target_pct']), _parse_target_pct, allow_back=True)
                    result = target_pct
                elif step == 'audio':
                    audio_mode = _ask_choice(stdscr, "Audio: [c]opy (keep), or [d]rop?", ans['video_audio'],
                                             {'c': 'copy', 'copy': 'copy', 'keep': 'copy', 'd': 'drop', 'drop': 'drop', 'none': 'drop'},
                                             "enter c or d", allow_back=True)
                    result = audio_mode
                elif step == 'allow_larger':
                    allow_larger = _ask_validated(stdscr, "⚠️ Allow outputs LARGER than inputs (e.g. HEVC→H.264 for TV)? ([y]es/[n]o)", ans['allow_larger'], _parse_yes_no, allow_back=True)
                    result = allow_larger
                elif step == 'max_width':
                    max_width = _ask_validated(stdscr, "Max width in pixels (0 = keep original size)", str(ans['max_width']), _parse_max_width, allow_back=True)
                    result = max_width
                elif step == 'dry_run':
                    dry_run = _ask_validated(stdscr, "Dry run only (no files changed)? ([y]es/[n]o)", ans['dry_run'], _parse_yes_no, allow_back=True)
                    result = dry_run
                elif step == 'workers':
                    workers = _ask_validated(stdscr, "Parallel workers (1-32)", str(ans['workers']), _parse_workers, allow_back=True)
                    result = workers
                else:  # remember
                    remember = _ask_validated(stdscr, "Remember these choices as defaults next time? ([y]es/[n]o)", ans['remember'], _parse_yes_no, allow_back=True)
                    result = remember

                if result is INPUT_BACK:
                    prev_step = find_step(step_idx, -1)
                    if prev_step is not None:
                        step_idx = prev_step
                    continue
                if result is None:
                    status_msg = "ℹ️ Compression canceled."
                    status_msg_time = time.time()
                    wizard_aborted = True
                    break

                # Store the answer (also the default shown if revisited).
                prepare_error = None
                if step == 'scope':
                    ans['scope'] = scope
                    compute_route()
                    if route == 'unsupported':
                        status_msg = "❌ Selected file is not a supported image or video format."
                        status_msg_time = time.time()
                        wizard_aborted = True
                        break
                    if route in ('sel_image', 'sel_video'):
                        prepare_error = prepare()
                elif step == 'confirm':
                    confirm_choice = 'y' if confirm_dir else 'n'
                    ans['confirm'] = confirm_choice
                    if not confirm_dir:
                        status_msg = "ℹ️ Compression canceled."
                        status_msg_time = time.time()
                        wizard_aborted = True
                        break
                elif step == 'recursive':
                    recursive_choice = 'y' if recursive else 'n'
                    ans['recursive'] = recursive_choice
                elif step == 'media':
                    media_choice = media
                    ans['media'] = media
                    prepare_error = prepare()
                elif step == 'save_style':
                    ans['save_style'] = save_style
                elif step == 'backup_loc':
                    backup_loc_choice = 'r' if backup_loc == 'root' else 'e'
                    ans['backup_loc'] = backup_loc_choice
                elif step == 'format':
                    format_choice = 'j' if out_format == 'jpeg' else 'w'
                    ans['format'] = format_choice
                elif step == 'quality':
                    quality_choice = quality
                    ans['quality'] = quality
                elif step == 'video_codec':
                    codec_choice_saved = {'hevc': 'h', 'avc': 'u', 'vp9': 'w'}[video_codec]
                    ans['video_codec'] = codec_choice_saved
                    if video_codec == 'vp9':
                        container = 'webm'
                        container_choice_saved = 'w'
                        ans['video_container'] = 'w'
                    elif video_codec == 'hevc' and ans['video_container'] == 'w':
                        ans['video_container'] = 'm'
                        container_choice_saved = 'm'
                elif step == 'container':
                    container_choice_saved = {'mp4': 'm', 'webm': 'w', 'mkv': 'k'}[container]
                    ans['video_container'] = container_choice_saved
                elif step == 'video_sizing':
                    sizing_choice_saved = 'b' if video_sizing_mode == 'bitrate' else 'c'
                    ans['video_sizing'] = sizing_choice_saved
                elif step == 'crf':
                    crf_choice = crf
                    ans['crf'] = crf
                elif step == 'target_pct':
                    target_pct_choice = target_pct
                    ans['target_pct'] = target_pct
                elif step == 'audio':
                    audio_choice_saved = 'c' if audio_mode == 'copy' else 'd'
                    ans['video_audio'] = audio_choice_saved
                elif step == 'allow_larger':
                    allow_larger_choice = 'y' if allow_larger else 'n'
                    ans['allow_larger'] = allow_larger_choice
                elif step == 'max_width':
                    ans['max_width'] = max_width
                elif step == 'dry_run':
                    ans['dry_run'] = 'y' if dry_run else 'n'
                elif step == 'workers':
                    ans['workers'] = workers
                elif step == 'remember':
                    ans['remember'] = 'y' if remember else 'n'

                if prepare_error:
                    status_msg = prepare_error
                    status_msg_time = time.time()
                    wizard_aborted = True
                    break

                nxt_step = find_step(step_idx, 1)
                if nxt_step is None:
                    break
                step_idx = nxt_step

            if wizard_aborted:
                continue

            compression_root = target_root if (recursive and save_style == 'o' and backup_loc == 'root') else None

            choices = {
                'scope': scope,
                'confirm': confirm_choice,
                'recursive': recursive_choice,
                'format': format_choice,
                'quality': quality_choice,
                'save_style': save_style,
                'backup_loc': backup_loc_choice,
                'max_width': max_width,
                'dry_run': 'y' if dry_run else 'n',
                'workers': workers,
                'remember': 'y' if remember else 'n',
                'media': media_choice,
                'video_container': container_choice_saved,
                'crf': crf_choice,
                'video_audio': audio_choice_saved,
                'video_codec': codec_choice_saved,
                'video_sizing': sizing_choice_saved,
                'target_pct': target_pct_choice,
                'allow_larger': allow_larger_choice,
            }
            if remember:
                save_compression_defaults(choices)
            else:
                clear_compression_defaults()

            # Sort chronologically by birthtime/mtime to preserve timeline order
            target_files = [('image', p) for p in image_files] + [('video', p) for p in video_files]
            target_files.sort(key=lambda item: get_creation_time(item[1]))

            total_media = len(target_files)
            pos_by_path = {path: idx + 1 for idx, (kind, path) in enumerate(target_files)}
            is_parallel = workers > 1 and total_media > 1

            def _progress_bar_parts(percent, width=18):
                if percent is None:
                    return '', '░' * width
                filled = max(0, min(width, int(round(width * percent / 100))))
                return '█' * filled, '░' * (width - filled)

            def _progress_bar(percent, width=18):
                filled, empty = _progress_bar_parts(percent, width=width)
                return '[' + filled + empty + ']'

            def _execute_pass(run_dry):
                """Run one compression pass (dry or real); returns its stats dict."""
                counters = {'compressed': 0, 'saved': 0, 'processed': 0}
                pass_reasons = {}
                pass_cancelled = False
                action = "Dry-running" if run_dry else "Compressing"
                cancel_event = threading.Event()
                progress_lock = threading.Lock()
                progress_state = {'label': '', 'percent': None, 'detail': '',
                                  'last_draw': 0.0, 'last_pct': -1}

                def _poll_esc():
                    # A timeout(0) getch between refreshes can lose a pending
                    # ESC (ncurses resets its disambiguation timer on refresh);
                    # a short blocking wait is the reliable pattern, as used
                    # by the wizard prompts. Returns True if ESC was pressed.
                    stdscr.timeout(100)
                    try:
                        return stdscr.getch() == 27
                    finally:
                        stdscr.timeout(0)

                def _record_result(result):
                    success, saved_bytes, reason = result
                    if reason == 'cancelled':
                        return  # aborted mid-encode: not processed, not a skip
                    counters['processed'] += 1
                    if success:
                        counters['compressed'] += 1
                        counters['saved'] += saved_bytes
                    else:
                        pass_reasons[reason] = pass_reasons.get(reason, 0) + 1

                def _detail_attr(part):
                    if part.startswith('ETA ') or part.startswith('→'):
                        return curses.color_pair(4) | curses.A_BOLD
                    speed = part[:-1] if part.endswith('x') else ''
                    if speed.replace('.', '', 1).isdigit():
                        return curses.color_pair(3) | curses.A_BOLD
                    if '→' in part:
                        return curses.color_pair(3) | curses.A_BOLD
                    if part.startswith('out '):
                        return curses.color_pair(1)
                    return curses.color_pair(2)

                def _progress_segments(label, percent=None, detail='', show_hint=True):
                    """Build the progress status as 3 coloured rows:
                    row 1 action + file (+ ESC hint), row 2 bar + percent,
                    row 3 detail fields. Always 3 rows so the footer layout
                    stays stable while the pass runs."""
                    action_attr = curses.color_pair(4 if run_dry else 3) | curses.A_BOLD
                    dim_attr = curses.color_pair(6) | curses.A_DIM
                    row1 = [("⚙️ ", action_attr)]
                    if label.startswith(action):
                        row1.append((action, action_attr))
                        row1.append((label[len(action):], curses.color_pair(1) | curses.A_BOLD))
                    elif label:
                        row1.append((label, curses.color_pair(1) | curses.A_BOLD))
                    if show_hint:
                        row1 += [(" · ", dim_attr),
                                 ("ESC to cancel.", curses.color_pair(5) | curses.A_BOLD)]
                    filled, empty = _progress_bar_parts(percent, width=32)
                    row2 = [(" [", dim_attr),
                            (filled, curses.color_pair(3) | curses.A_BOLD),
                            (empty, dim_attr),
                            ("] ", dim_attr)]
                    if percent is not None:
                        row2.append((f"{percent:.0f}%", curses.color_pair(4) | curses.A_BOLD))
                    row3 = []
                    if detail:
                        for part in detail.split(' · '):
                            row3.append((" · ", dim_attr))
                            row3.append((part, _detail_attr(part)))
                    return [row1, row2, row3]

                def _draw_progress(force=False):
                    now = time.monotonic()
                    with progress_lock:
                        label = progress_state['label']
                        percent = progress_state['percent']
                        detail = progress_state['detail']
                        pct_key = int(percent) if percent is not None else -1
                        if not force and pct_key == progress_state['last_pct'] \
                                and now - progress_state['last_draw'] < 0.25:
                            return
                        progress_state['last_draw'] = now
                        progress_state['last_pct'] = pct_key
                    if not label:
                        fallback_label = f"{action} media {counters['processed']}/{total_media}..."
                        draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                    None, status_segments=_progress_segments(fallback_label))
                        return
                    draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                None, status_segments=_progress_segments(label, percent, detail))

                def _make_cb(kind, filepath):
                    base = os.path.basename(filepath)
                    pos = pos_by_path.get(filepath, '?')

                    def cb(stage, percent, detail):
                        with progress_lock:
                            progress_state['label'] = f"{action} {kind} {pos}/{total_media} ({base})"
                            progress_state['percent'] = percent
                            progress_state['detail'] = detail or ''
                        if not is_parallel:
                            # Sequential runs execute on this thread, so the callback
                            # can poll ESC (aborting a running encode) and redraw live.
                            if _poll_esc():
                                cancel_event.set()
                            _draw_progress()
                        # Parallel callbacks only update shared state (curses is not
                        # thread-safe); the wait loop below redraws periodically.
                    return cb

                def _run_media(item):
                    kind, filepath = item
                    cb = _make_cb(kind, filepath)
                    if kind == 'image':
                        return compress_single_image(filepath, out_format, quality, save_style=save_style, compression_root=compression_root, max_width=max_width, dry_run=run_dry, progress_callback=cb)
                    return compress_single_video(filepath, container, crf if crf is not None else crf_choice, audio=audio_mode, save_style=save_style, compression_root=compression_root, max_width=max_width, dry_run=run_dry, progress_callback=cb, cancel_event=cancel_event, codec=video_codec, sizing=video_sizing_mode, target_pct=target_pct, allow_larger=allow_larger_choice == 'y')

                # Poll for ESC between files (timeout 0 = non-blocking getch);
                # restore the main loop's timeout(100) afterwards.
                # Shorten ESCDELAY while polling: at the default 1000ms a
                # refresh between getch polls keeps resetting ncurses' ESC
                # disambiguation timer, so a lone ESC is never delivered.
                if hasattr(curses, 'set_escdelay'):
                    curses.set_escdelay(25)
                stdscr.timeout(0)
                try:
                    if is_parallel:
                        draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                    None, status_segments=_progress_segments(
                                        f"{action} media in parallel ({workers} workers)..."))
                        executor = ThreadPoolExecutor(max_workers=workers)
                        futures = {executor.submit(_run_media, item): item[1] for item in target_files}
                        recorded = set()
                        pending = set(futures)
                        try:
                            while pending:
                                done_futures, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                                if _poll_esc():  # ESC cancels remaining work
                                    pass_cancelled = True
                                    cancel_event.set()
                                    for pending_future in pending:
                                        pending_future.cancel()
                                    break
                                for future in done_futures:
                                    recorded.add(future)
                                    _record_result(future.result())
                                _draw_progress(force=bool(done_futures))
                        finally:
                            executor.shutdown(wait=True)
                        if pass_cancelled:
                            # Count anything that finished while shutting down but was not yet recorded.
                            for future in futures:
                                if future in recorded or future.cancelled() or not future.done():
                                    continue
                                try:
                                    _record_result(future.result())
                                except Exception:
                                    pass
                    else:
                        for idx, (kind, filepath) in enumerate(target_files):
                            if cancel_event.is_set() or _poll_esc():  # ESC cancels remaining files
                                pass_cancelled = True
                                break
                            # Live status indicator
                            progress_label = f"{action} {kind} {idx+1}/{total_media}... ({os.path.basename(filepath)})"
                            draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                        None, status_segments=_progress_segments(progress_label))
                            result = _run_media((kind, filepath))
                            _record_result(result)
                            if result[2] == 'cancelled':
                                pass_cancelled = True
                                break
                            if cancel_event.is_set() and idx + 1 < total_media:
                                # ESC landed during this file but it still
                                # finished; only count the pass cancelled if
                                # files remain unprocessed. On the last file
                                # the pass completed and must not suppress
                                # the dry-run -> real-run prompt.
                                pass_cancelled = True
                                break
                finally:
                    stdscr.timeout(100)
                    if hasattr(curses, 'set_escdelay'):
                        curses.set_escdelay(1000)
                if counters['processed'] >= total_media:
                    # Every file was processed; a late ESC (e.g. in the final
                    # progress callback) must not retroactively cancel the
                    # pass or suppress the dry-run -> real-run prompt.
                    pass_cancelled = False
                try:
                    # Restore the single-line footer layout so following
                    # prompts (which assume it) leave no stray rows behind.
                    draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                f"⚙️ {action} media {counters['processed']}/{total_media}...")
                except Exception:
                    pass
                return {
                    'cancelled': pass_cancelled,
                    'compressed': counters['compressed'],
                    'saved': counters['saved'],
                    'processed': counters['processed'],
                    'reasons': pass_reasons,
                }

            def _saved_phrase(amount, is_dry, approx=False):
                # Negative totals (allow-larger re-encodes) read as growth,
                # not a nonsensical negative saving.
                size = humanize.naturalsize(abs(amount))
                tilde = '~' if approx else ''
                if amount >= 0:
                    return f"Would save {tilde}{size}." if is_dry else f"Saved {size}."
                return f"Would grow by {tilde}{size}." if is_dry else f"Grew by {size}."

            stats = _execute_pass(dry_run)

            # A finished dry run shows its results, then offers to compress
            # for real with the same choices.
            if dry_run and not stats['cancelled'] and stats['compressed'] > 0 \
                    and stats['processed'] >= total_media:
                # Discard keys queued while the pass was finishing (e.g.
                # Enter/'y' pressed at 100% during the backup-copy commit,
                # when nothing polls input). Without this the prompt would
                # consume a stale key instantly and appear to vanish.
                if hasattr(curses, 'flushinp'):
                    curses.flushinp()
                proceed_msg = (f"🧪 Would compress {stats['compressed']}/{total_media} media. "
                               f"{_saved_phrase(stats['saved'], True, approx=True)} Real run now? ([y]es/[n]o)")
                if _ask_validated(stdscr, proceed_msg, 'n', _parse_yes_no):
                    stats = _execute_pass(False)
                    dry_run = False

            cancelled = stats['cancelled']
            compressed_count = stats['compressed']
            total_saved = stats['saved']
            processed_count = stats['processed']
            skip_reasons = stats['reasons']

            reason_labels = {
                'not_smaller': 'not smaller',
                'backup_exists': 'backup exists',
                'output_exists': 'output exists',
                'collision': 'name collision',
                'animated': 'animated (skipped)',
                'no_video': 'no video stream',
                'no_ffmpeg': 'ffmpeg not found',
                'cancelled': 'canceled',
                'error': 'failed',
            }
            skip_detail = ", ".join(f"{count} {reason_labels.get(r, r)}" for r, count in skip_reasons.items())
            if cancelled:
                verb = "Dry run canceled" if dry_run else "Compression canceled"
                status_msg = f"ℹ️ {verb} after {processed_count}/{total_media} media."
                if compressed_count > 0:
                    status_msg += f" {_saved_phrase(total_saved, dry_run)}"
                    if not dry_run:
                        items = du_cache.scan_directory_tree(current_dir)
                if skip_detail:
                    status_msg += f" Skipped: {skip_detail}."
            elif dry_run:
                if compressed_count > 0:
                    status_msg = f"🧪 Dry run done! Would compress {compressed_count}/{total_media} media. {_saved_phrase(total_saved, True, approx=True)} No files changed."
                    if skip_detail:
                        status_msg += f" Skipped: {skip_detail}."
                elif skip_detail:
                    status_msg = f"🧪 Dry run done. Nothing would compress ({skip_detail}). No files changed."
                else:
                    status_msg = "🧪 Dry run done. No files changed."
            elif compressed_count > 0:
                status_msg = f"✅ Done! Compressed {compressed_count}/{total_media} media. {_saved_phrase(total_saved, False)}"
                if skip_detail:
                    status_msg += f" Skipped: {skip_detail}."
                items = du_cache.scan_directory_tree(current_dir)
            elif skip_detail:
                status_msg = f"ℹ️ Done. Nothing compressed ({skip_detail})."
            else:
                status_msg = "ℹ️ Done. Original files were already smaller than compressed versions."
            status_msg_time = time.time()

            # The result summary waits until the user acknowledges it with
            # Enter: a long dry run's outcome must not flash past and auto-
            # expire like ordinary status messages (the main loop clears
            # those after 4s). Keys queued during the pass are flushed first
            # so a stray Enter pressed mid-encode cannot dismiss it unread.
            try:
                draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                            status_msg + "  ⏎ Press Enter to continue")
            except Exception:
                pass
            if hasattr(curses, 'flushinp'):
                curses.flushinp()
            stdscr.timeout(-1)
            try:
                while True:
                    ack = stdscr.getch()
                    if ack == curses.KEY_RESIZE:
                        try:
                            draw_screen(stdscr, current_dir, items, selected_idx, scroll_offset, spinner_frame,
                                        status_msg + "  ⏎ Press Enter to continue")
                        except Exception:
                            pass
                        continue
                    if ack in (10, 13, curses.KEY_ENTER, 27, ord(' ')):
                        break
            except KeyboardInterrupt:
                pass
            finally:
                stdscr.timeout(100)
            status_msg = None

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
    # `diskman --web` serves the browser dashboard instead of the TUI
    if '--web' in sys.argv[1:]:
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
