"""Small formatting helpers and safe progress reporting."""
def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f"{n:.0f} {unit}" if unit == 'B' else f"{n:.1f} {unit}"
        n /= 1024


def _fmt_clock(seconds):
    seconds = int(max(0, round(float(seconds or 0))))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _notify(progress_callback, stage, percent, detail):
    """Report progress to the UI; a broken callback must never break an encode."""
    if progress_callback is None:
        return
    try:
        progress_callback(stage, percent, detail)
    except Exception:
        pass
