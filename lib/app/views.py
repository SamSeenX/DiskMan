"""Modal-based views: bookmarks, largest files, duplicates, cache cleaner."""
import os
import threading

import humanize

from ..bookmarks import add_bookmark, list_bookmarks
from ..curses_cache import du_cache
from ..system_cache import clear_folder, open_in_file_manager, scan_cache_folders
from ..tui import get_string_input, show_modal_list, show_wait_modal


def _focus_path(app, target_file):
    """Jump to target_file's folder and select it in the listing."""
    target_dir = os.path.dirname(target_file)
    if not os.path.isdir(target_dir):
        return
    app.current_dir = os.path.realpath(target_dir)
    app.reload()
    app.selected_idx = 0
    for idx, item in enumerate(app.items):
        if item[0] == os.path.basename(target_file):
            app.selected_idx = idx
            break
    app.scroll_offset = 0
    app.stdscr.clear()


def _add_bookmark(app):
    success, msg = add_bookmark(app.current_dir)
    app.set_status(f"🔖 {msg}")


def _bookmarks(app):
    bookmarks_data = list_bookmarks()
    if not bookmarks_data:
        app.set_status("🔖 No bookmarks saved. Press 'A' to bookmark current directory.")
        return
    bookmarks = [path for _, path in bookmarks_data]
    sel_idx = show_modal_list(app.stdscr, "Select Bookmark", bookmarks, app.draw)
    if sel_idx is not None:
        target = bookmarks[sel_idx]
        if os.path.isdir(target):
            app.navigate(target, f"🔖 Jumped to: {target}")


def _largest_files(app):
    files = du_cache.get_largest_files(app.current_dir, limit=20)
    if not files:
        app.set_status("⚠️ No files found.")
        return
    options = [f"{humanize.naturalsize(f[2]):<10} │ {f[1]} ({f[5]})" for f in files]
    sel_idx = show_modal_list(app.stdscr, "Largest Files", options, app.draw)
    if sel_idx is not None:
        _focus_path(app, files[sel_idx][0])


def _duplicates(app):
    cancel_event = threading.Event()
    dup_result = {}

    def _find_dups_worker():
        try:
            dup_result['dups'] = du_cache.find_duplicates(app.current_dir, cancel_event=cancel_event)
        except Exception:
            dup_result['dups'] = []

    dup_thread = threading.Thread(target=_find_dups_worker, daemon=True)
    dup_thread.start()
    finished = show_wait_modal(app.stdscr, "Finding duplicates...", app.draw,
                               lambda: not dup_thread.is_alive(), cancel_event)
    dups = (dup_result.get('dups') or []) if finished else None
    if dups is None:
        app.set_status("⏹ Duplicate search cancelled.")
    elif not dups:
        app.set_status("✅ No duplicates found.")
    else:
        options = [f"{humanize.naturalsize(d['wasted']):<10} wasted │ {d['count']} files of {humanize.naturalsize(d['size'])}" for d in dups]
        sel_idx = show_modal_list(app.stdscr, "Duplicates", options, app.draw)
        if sel_idx is not None:
            dup_paths = dups[sel_idx]['files']
            dup_options = [f"Focus: {os.path.basename(p)} ({os.path.dirname(p)})" for p in dup_paths]
            sel_path_idx = show_modal_list(app.stdscr, "Duplicate Group Details", dup_options, app.draw)
            if sel_path_idx is not None:
                _focus_path(app, dup_paths[sel_path_idx])


def _cache_cleaner(app):
    cache_folders = scan_cache_folders()
    options = []
    for c in cache_folders:
        marker = "📂 opens folder │ " if c[5] == 'open' else ""
        options.append(f"{marker}{humanize.naturalsize(c[3]):<10} │ {c[2]} ({c[0]})")
    sel_idx = show_modal_list(app.stdscr, "System Cache Cleaner", options, app.draw)
    if sel_idx is None:
        return
    path, name, desc, size, _, action = cache_folders[sel_idx]
    if action == 'open':
        # User data (e.g. Trash): open it so the user decides what to delete
        if open_in_file_manager(path):
            app.set_status(f"📂 Opened {name} - review and delete what you like")
        else:
            app.set_status(f"❌ Could not open {path}")
        return
    confirm = get_string_input(app.stdscr, f"Clear all files in {name}? Type 'yes':")
    if confirm.lower() == "yes":
        success, msg, freed = clear_folder(path)
        if success:
            app.set_status(f"✅ Freed {humanize.naturalsize(freed)}: {msg}")
            app.reload()
        else:
            app.set_status(f"❌ Error: {msg}")


def handle(app, ch):
    """Handle a view key; True when consumed."""
    if ch in [ord('a'), ord('A')]:
        _add_bookmark(app)
    elif ch in [ord('b'), ord('B')]:
        _bookmarks(app)
    elif ch in [ord('t'), ord('T')]:
        _largest_files(app)
    elif ch in [ord('u'), ord('U')]:
        _duplicates(app)
    elif ch in [ord('w'), ord('W')]:
        _cache_cleaner(app)
    else:
        return False
    return True
