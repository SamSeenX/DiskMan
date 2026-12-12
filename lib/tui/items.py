"""Left pane: column headers and the scrolling item table."""
import curses
import humanize


def draw_items(safe_addstr, items, selected_idx, scroll_offset, split_col, divider_y, total_size, border_attr):
    """Draw the items table; returns the adjusted scroll offset."""
    # Headers for columns (Drawn at row 4, with line separation at row 5)
    col_idx_w = 4
    col_size_w = 11
    col_bar_w = 16
    col_type_w = 6
    col_name_w = split_col - col_idx_w - col_size_w - col_bar_w - col_type_w - 4 # Spacing padding

    headers = (
        f"{'#':<{col_idx_w}} "
        f"{'Name':<{col_name_w}} "
        f"{'Ratio Bar':<{col_bar_w}} "
        f"{'Size':<{col_size_w}} "
        f"{'Type':<{col_type_w}}"
    )
    safe_addstr(4, 2, headers[:split_col - 3], curses.color_pair(1) | curses.A_BOLD)

    # Draw Left Pane: directory items scrolling table list
    total_items = len(items)
    max_visible_rows = divider_y - 6 # Rows 6 to divider_y-1

    # Adjust scroll offset dynamically based on selected index
    if selected_idx < scroll_offset:
        scroll_offset = selected_idx
    elif selected_idx >= scroll_offset + max_visible_rows:
        scroll_offset = selected_idx - max_visible_rows + 1

    # Extract max size for ratio visualization bar calculations, and total size for percentages
    max_size = 1
    for name, size, is_dir, is_hid, mtime in items:
        if size > max_size:
            max_size = size

    for i in range(max_visible_rows):
        item_idx = scroll_offset + i
        if item_idx >= total_items:
            break

        name, size, is_dir, is_hid, mtime = items[item_idx]

        # Format sizes humanly
        if size >= 0:
            size_str = humanize.naturalsize(size)
        else:
            size_str = "Calculating..."

        # Draw visual ratio bar charts
        bar_len = 8
        if max_size > 0 and size > 0:
            ratio = size / max_size
            filled = int(ratio * bar_len)
        else:
            ratio = 0
            filled = 0

        filled = max(0, min(bar_len, filled))
        bar_str = "[" + "■" * filled + " " * (bar_len - filled) + "]"

        # Percentage calculation based on total size of directory contents
        pct_val = (size / total_size * 100) if total_size > 0 and size > 0 else 0
        pct_str = f"{int(pct_val):>3}%"

        if pct_val > 10:
            pct_color = curses.color_pair(5) # Red
        elif pct_val > 5:
            pct_color = curses.color_pair(4) # Yellow
        else:
            pct_color = curses.color_pair(3) # Green

        type_str = "📁" if is_dir else "📄"

        # Draw columns sequentially with formatting constraints (Starts at row 6 now)
        y_pos = 6 + i
        safe_addstr(y_pos, 2, f"{item_idx+1:<{col_idx_w}}", curses.color_pair(4))

        # Highlights selection row
        row_attr = curses.A_REVERSE | curses.A_BOLD if item_idx == selected_idx else curses.A_NORMAL
        item_color = curses.color_pair(1) if is_dir else curses.color_pair(2)
        if item_idx == selected_idx:
            item_color = curses.color_pair(1) # selected style

        display_name = name[:col_name_w - 2]
        safe_addstr(y_pos, 2 + col_idx_w + 1, f"{display_name:<{col_name_w}}", item_color | row_attr)

        # Progress Bar and details columns
        bar_col = 2 + col_idx_w + 1 + col_name_w + 1
        safe_addstr(y_pos, bar_col, bar_str, border_attr)
        safe_addstr(y_pos, bar_col + bar_len + 3, pct_str, pct_color)

        size_col = bar_col + col_bar_w + 1
        safe_addstr(y_pos, size_col, f"{size_str:<{col_size_w}}", pct_color)

        type_col = size_col + col_size_w + 1
        safe_addstr(y_pos, type_col, f"{type_str:<{col_type_w}}", item_color)

    return scroll_offset
