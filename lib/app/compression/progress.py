"""Progress bar rendering for the compression pass footer."""
import curses


def _progress_bar_parts(percent, width=18):
    if percent is None:
        return '', '░' * width
    filled = max(0, min(width, int(round(width * percent / 100))))
    return '█' * filled, '░' * (width - filled)


def _progress_bar(percent, width=18):
    filled, empty = _progress_bar_parts(percent, width=width)
    return '[' + filled + empty + ']'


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


def _progress_segments(action, run_dry, label, percent=None, detail='', show_hint=True):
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
