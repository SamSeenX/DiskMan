"""File operation keys: export, delete, move, copy."""
import os

from ..curses_cache import du_cache
from ..file_operations import copy_item, delete_item, export_report, move_item
from ..tui import get_string_input


def _export_csv(app):
    confirm = get_string_input(app.stdscr, "Export CSV report? (y/n):")
    if confirm.lower() == 'y':
        success, result = export_report(app.current_dir, app.items)
        app.set_status(f"📄 Exported CSV to: {result}" if success else f"❌ Export failed: {result}")


def _delete(app, use_trash):
    name = app.selected_item()[0] if app.items else None
    if name is None:
        return
    path = os.path.realpath(os.path.join(app.current_dir, name))
    if use_trash:
        confirm = get_string_input(app.stdscr, f"Move '{name}' to Trash? Type 'yes' to confirm:")
    else:
        confirm = get_string_input(app.stdscr, f"PERMANENTLY delete '{name}'? Type 'yes' to confirm:")
    if confirm is None:
        app.set_status("ℹ️ Delete canceled.")
        return
    if confirm.lower() != 'yes':
        return
    success, msg = delete_item(path, use_trash=use_trash)
    if success:
        verb = "🗑️ Moved to Trash" if use_trash else "💥 Permanently deleted"
        app.set_status(f"{verb}: '{name}'")
        app.reload()
        app.selected_idx = max(0, app.selected_idx - 1)
    else:
        app.set_status(f"❌ Error: {msg}")


def _move(app):
    name = app.selected_item()[0] if app.items else None
    if name is None:
        return
    path = os.path.realpath(os.path.join(app.current_dir, name))
    dest = get_string_input(app.stdscr, f"Move '{name}' to folder path:")
    if dest is None:
        app.set_status("ℹ️ Move canceled.")
    elif dest and os.path.isdir(dest):
        success, result = move_item(path, dest)
        if success:
            app.set_status(f"🚚 Moved '{name}' to '{dest}'")
            app.reload()
            app.selected_idx = max(0, app.selected_idx - 1)
        else:
            app.set_status(f"❌ Error: {result}")
    elif dest:
        app.set_status("❌ Invalid destination path.")


def _copy(app):
    name = app.selected_item()[0] if app.items else None
    if name is None:
        return
    path = os.path.realpath(os.path.join(app.current_dir, name))
    dest = get_string_input(app.stdscr, f"Copy '{name}' to folder path:")
    if dest is None:
        app.set_status("ℹ️ Copy canceled.")
    elif dest and os.path.isdir(dest):
        success, result = copy_item(path, dest)
        app.set_status(f"📋 Copied '{name}' to '{dest}'" if success else f"❌ Error: {result}")
    elif dest:
        app.set_status("❌ Invalid destination path.")


def handle(app, ch):
    """Handle a file-action key; True when consumed."""
    if ch in [ord('x'), ord('X')]:
        _export_csv(app)
    elif ch == ord('d'):
        _delete(app, use_trash=True)
    elif ch == ord('D'):
        _delete(app, use_trash=False)
    elif ch in [ord('m'), ord('M')]:
        _move(app)
    elif ch in [ord('c'), ord('C')]:
        _copy(app)
    else:
        return False
    return True
