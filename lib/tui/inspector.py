"""Right pane: metadata inspector, top subfolders, shortcuts card."""
import os
from datetime import datetime

import curses
import humanize

from ..curses_cache import du_cache
from ..du_scan import get_dir_sizes
from ..utils import get_file_metadata


def draw_inspector(safe_addstr, width, split_col, divider_y, items, selected_idx, current_dir, border_attr):
    # Right Pane: Detailed Metadata Inspector Panel
    right_pane_width = width - split_col - 3
    right_pane_x = split_col + 2

    # Draw Pane Header (Drawn at row 4, with divider at row 5)
    safe_addstr(4, right_pane_x, " INSPECTOR ", curses.color_pair(1) | curses.A_BOLD)

    total_items = len(items)
    if total_items > 0 and selected_idx < total_items:
        name, size, is_dir, is_hid, mtime = items[selected_idx]
        full_path = os.path.realpath(os.path.join(current_dir, name))

        # Visual lines inside inspector panel (Formatted compactly on a single line per attribute, starting at row 6)
        lines = [
            ("Name", name, curses.color_pair(1) if is_dir else curses.color_pair(2)),
            ("Type", "Directory 📁" if is_dir else "File 📄", curses.color_pair(4)),
            ("Size", humanize.naturalsize(size) if size >= 0 else "Calculating...", curses.color_pair(3)),
            ("Bytes", f"{size:,} B" if size >= 0 else "Computing...", curses.color_pair(3)),
            ("Modified", datetime.fromtimestamp(mtime).strftime('%y-%m-%d %H:%M') if mtime > 0 else "Unknown", curses.color_pair(2))
        ]

        # Render stats metadata (Starts at row 6 now)
        current_y = 6
        for label, val, val_color in lines:
            if current_y >= divider_y:
                break
            safe_addstr(current_y, right_pane_x, f"{label}:", curses.color_pair(4) | curses.A_BOLD)

            val_display = str(val)
            val_x = right_pane_x + len(label) + 2
            max_val_w = right_pane_width - len(label) - 3
            if len(val_display) > max_val_w:
                val_display = val_display[:max_val_w - 3] + "..."

            safe_addstr(current_y, val_x, val_display, val_color)
            current_y += 1

        # Get and display top subfolders if it's a directory
        subfolders = []
        if is_dir:
            try:
                for entry in os.scandir(full_path):
                    if entry.is_dir(follow_symlinks=False):
                        if not du_cache.show_hidden and entry.name.startswith('.'):
                            continue
                        sub_path = os.path.realpath(entry.path)
                        sub_size = du_cache.sizes.get(sub_path, -1)

                        # Trigger background calculation if size is unknown and not already in progress
                        if sub_size < 0:
                            with du_cache.calculating_dirs_lock:
                                if sub_path not in du_cache.calculating_dirs:
                                    du_cache.calculating_dirs.add(sub_path)
                                    def make_bg_task(p):
                                        def task():
                                            # One pass fills p and its whole subtree
                                            subtree = get_dir_sizes(p)
                                            du_cache._finish_task(p, subtree)
                                            du_cache._persist_subtree(subtree)
                                            du_cache.set_update_flag()
                                        return task
                                    du_cache.submit(make_bg_task(sub_path))

                        subfolders.append((entry.name, sub_size))
            except Exception:
                pass

            # Sort subfolders by size descending (putting "Calculating..." at bottom)
            subfolders.sort(key=lambda x: (x[1] >= 0, x[1]), reverse=True)

        if is_dir and subfolders:
            if current_y + 4 < divider_y:
                # Draw divider line
                line = '├' + '─' * (width - split_col - 2) + '┤'
                safe_addstr(current_y, split_col, line, border_attr)
                current_y += 1

                safe_addstr(current_y, right_pane_x, " TOP SUBFOLDERS ", curses.color_pair(1) | curses.A_BOLD)
                current_y += 1

                # Draw divider under title
                safe_addstr(current_y, right_pane_x, '─' * (right_pane_width), border_attr)
                current_y += 1

                # Show up to 10 subfolders
                for sf_name, sf_sz in subfolders[:10]:
                    if current_y >= divider_y:
                        break

                    sz_str = humanize.naturalsize(sf_sz) if sf_sz >= 0 else "Calculating..."
                    sz_color = curses.color_pair(3) if sf_sz >= 0 else curses.color_pair(4)

                    # Truncate subfolder name if it exceeds pane width
                    max_name_w = right_pane_width - len(sz_str) - 6
                    if max_name_w < 5:
                        max_name_w = 5

                    disp_name = sf_name
                    if len(disp_name) > max_name_w:
                        disp_name = disp_name[:max_name_w - 3] + "..."

                    safe_addstr(current_y, right_pane_x, f"• {disp_name}", curses.color_pair(1))
                    safe_addstr(current_y, right_pane_x + right_pane_width - len(sz_str) - 1, sz_str, sz_color)
                    current_y += 1

        if not is_dir:
            file_metadata = get_file_metadata(full_path)
            if file_metadata:
                if current_y + 4 < divider_y:
                    # Draw divider line
                    line = '├' + '─' * (width - split_col - 2) + '┤'
                    safe_addstr(current_y, split_col, line, border_attr)
                    current_y += 1

                    safe_addstr(current_y, right_pane_x, " FILE METADATA ", curses.color_pair(1) | curses.A_BOLD)
                    current_y += 1

                    # Draw divider under title
                    safe_addstr(current_y, right_pane_x, '─' * (right_pane_width), border_attr)
                    current_y += 1

                    # Render metadata key-values
                    for meta_key, meta_val in file_metadata.items():
                        if current_y >= divider_y:
                            break
                        safe_addstr(current_y, right_pane_x, f"{meta_key}:", curses.color_pair(4) | curses.A_BOLD)

                        val_str = str(meta_val)
                        val_x = right_pane_x + len(meta_key) + 2
                        max_val_w = right_pane_width - len(meta_key) - 3
                        if len(val_str) > max_val_w:
                            val_str = val_str[:max_val_w - 3] + "..."

                        safe_addstr(current_y, val_x, val_str, curses.color_pair(3))
                        current_y += 1

        # Draw Divider Line and Help Card below metadata
        help_y = current_y + 1
        if help_y + 8 < divider_y:
            # Draw panel crossing horizontal line connecting vertical dividers (aligned on row)
            line = '├' + '─' * (width - split_col - 2) + '┤'
            safe_addstr(help_y, split_col, line, border_attr)

            safe_addstr(help_y + 1, right_pane_x, " SHORTCUTS CARD ", curses.color_pair(1) | curses.A_BOLD)

            # Sub-separator line under Shortcuts title
            safe_addstr(help_y + 2, right_pane_x, '─' * (right_pane_width), border_attr)

            shortcuts = [
                ("UP/DN", "Move cursor selection"),
                ("ENTER", "Go inside / Open file"),
                ("BKSP", "Go to parent folder"),
                ("G", "Go to folder path"),
                ("F / /", "Filter items in view"),
                ("A / B", "Add / Open Bookmarks"),
                ("T / U", "Top files / Duplicates"),
                ("W / X", "Clean Cache / Export CSV"),
                ("C / M", "Copy / Move items"),
                ("I", "Compress media (images/videos)"),
                ("S", "Cycle sort (Size/Name/Date)"),
                ("d / D", "Delete / Permanent Del"),
                ("V", "Cycle Color Themes"),
                ("R / Q", "Rescan Folder / Quit")
            ]

            for idx, (key, desc) in enumerate(shortcuts):
                row_y = help_y + 3 + idx
                if row_y >= divider_y:
                    break
                # Align shortcut key columns inside card
                safe_addstr(row_y, right_pane_x, f"{key:<6}", curses.color_pair(4) | curses.A_BOLD)
                safe_addstr(row_y, right_pane_x + 7, desc[:right_pane_width - 8], curses.color_pair(2))
    else:
        # Fallback empty folder notice inside pane
        safe_addstr(6, right_pane_x, "Empty folder", curses.color_pair(2) | curses.A_DIM)
