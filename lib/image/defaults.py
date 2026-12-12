"""Compression defaults and small helpers shared by the image modules."""
import os


def default_workers():
    """Parallel workers for media compression unless the user chose a value.

    Media work is largely spent in native encoders, so a few parallel jobs
    help; more than four mostly adds memory pressure.
    """
    return max(1, min(4, os.cpu_count() or 1))


def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f"{n:.0f} {unit}" if unit == 'B' else f"{n:.1f} {unit}"
        n /= 1024


def _notify_progress(progress_callback, stage, percent, detail):
    """Report progress to the UI; a broken callback must never break a save."""
    if progress_callback is None:
        return
    try:
        progress_callback(stage, percent, detail)
    except Exception:
        pass
