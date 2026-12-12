"""Footer rows: status alerts and the action hints line."""
import curses


def draw_footer(stdscr, safe_addstr, width, height, divider_y, status_rows, status_msg):
    # Render dynamic CLI Status Alerts and actions hint footer rows (status
    # rows sit just above the height-2 shortcut row; divider_y marks their top)
    if status_rows:
        # Segmented status: flat [(text, attr), ...] = one row, or a list of
        # such rows for multiline. Each row is drawn left-to-right so it can
        # carry several colours (action, bar, percent, detail, hint).
        max_w = max(0, width - 4)
        for row_idx, row_segments in enumerate(status_rows):
            row_y = divider_y + 1 + row_idx
            used = 0
            try:
                stdscr.move(row_y, 2)
            except curses.error:
                pass
            for segment in row_segments:
                if used >= max_w:
                    break
                if isinstance(segment, str):
                    text, attr = segment, curses.color_pair(4) | curses.A_BOLD
                else:
                    try:
                        text, attr = segment
                    except Exception:
                        continue
                chunk = str(text)[:max_w - used]
                if not chunk:
                    continue
                try:
                    stdscr.addstr(chunk, attr)
                except curses.error:
                    safe_addstr(row_y, 2 + used, chunk, attr)
                used += len(chunk)
    elif status_msg:
        safe_addstr(height - 3, 2, status_msg[:width-4], curses.color_pair(4) | curses.A_BOLD)
    else:
        status_text = "Press '?' or 'H' to show help manual overlay"
        safe_addstr(height - 3, 2, status_text[:width-4], curses.color_pair(3))

    actions_2 = "G: Go │ D: Del │ M: Move │ C: Copy │ I: Compress │ S: Sort │ X: Export │ T: Largest │ U: Dups │ W: Clean │ V: Theme │ Q: Quit"
    safe_addstr(height - 2, 2, actions_2[:width-4], curses.color_pair(4) | curses.A_BOLD)
