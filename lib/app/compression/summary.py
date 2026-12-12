"""Compression result summary and the press-Enter acknowledgement wait."""
import curses
import time

import humanize

REASON_LABELS = {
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


def saved_phrase(amount, is_dry, approx=False):
    """Human phrase for bytes saved (or grown, when negative)."""
    # Negative totals (allow-larger re-encodes) read as growth,
    # not a nonsensical negative saving.
    size = humanize.naturalsize(abs(amount))
    tilde = '~' if approx else ''
    if amount >= 0:
        return f"Would save {tilde}{size}." if is_dry else f"Saved {size}."
    return f"Would grow by {tilde}{size}." if is_dry else f"Grew by {size}."


def summarize(app, wizard, stats, dry_run):
    """Build the final status message for a pass and return it."""
    cancelled = stats['cancelled']
    compressed_count = stats['compressed']
    total_saved = stats['saved']
    processed_count = stats['processed']
    skip_reasons = stats['reasons']
    total_media = wizard.total_media

    skip_detail = ", ".join(f"{count} {REASON_LABELS.get(r, r)}" for r, count in skip_reasons.items())
    if cancelled:
        verb = "Dry run canceled" if dry_run else "Compression canceled"
        status_msg = f"ℹ️ {verb} after {processed_count}/{total_media} media."
        if compressed_count > 0:
            status_msg += f" {saved_phrase(total_saved, dry_run)}"
            if not dry_run:
                app.reload()
        if skip_detail:
            status_msg += f" Skipped: {skip_detail}."
    elif dry_run:
        if compressed_count > 0:
            status_msg = f"🧪 Dry run done! Would compress {compressed_count}/{total_media} media. {saved_phrase(total_saved, True, approx=True)} No files changed."
            if skip_detail:
                status_msg += f" Skipped: {skip_detail}."
        elif skip_detail:
            status_msg = f"🧪 Dry run done. Nothing would compress ({skip_detail}). No files changed."
        else:
            status_msg = "🧪 Dry run done. No files changed."
    elif compressed_count > 0:
        status_msg = f"✅ Done! Compressed {compressed_count}/{total_media} media. {saved_phrase(total_saved, False)}"
        if skip_detail:
            status_msg += f" Skipped: {skip_detail}."
        app.reload()
    elif skip_detail:
        status_msg = f"ℹ️ Done. Nothing compressed ({skip_detail})."
    else:
        status_msg = "ℹ️ Done. Original files were already smaller than compressed versions."
    app.set_status(status_msg)
    return status_msg


def wait_for_ack(app, status_msg):
    """Show the summary until the user acknowledges it with Enter.

    The result summary waits until the user acknowledges it with Enter: a
    long dry run's outcome must not flash past and auto-expire like ordinary
    status messages (the main loop clears those after 4s). Keys queued during
    the pass are flushed first so a stray Enter pressed mid-encode cannot
    dismiss it unread.
    """
    stdscr = app.stdscr

    def _draw_ack():
        app.status_msg = status_msg + "  ⏎ Press Enter to continue"
        app.draw()

    try:
        _draw_ack()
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
                    _draw_ack()
                except Exception:
                    pass
                continue
            if ack in (10, 13, curses.KEY_ENTER, 27, ord(' ')):
                break
    except KeyboardInterrupt:
        pass
    finally:
        stdscr.timeout(100)
    app.status_msg = None
