"""One compression pass (dry or real) with progress display and ESC handling."""
import curses
import os
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from ...image_compress import compress_single_image
from ...video_compress import compress_single_video
from .progress import _progress_segments


def execute_pass(app, wizard, run_dry):
    """Run one compression pass (dry or real); returns its stats dict."""
    counters = {'compressed': 0, 'saved': 0, 'processed': 0}
    pass_reasons = {}
    pass_cancelled = False
    action = "Dry-running" if run_dry else "Compressing"
    cancel_event = threading.Event()
    progress_lock = threading.Lock()
    progress_state = {'label': '', 'percent': None, 'detail': '',
                      'last_draw': 0.0, 'last_pct': -1}
    total_media = wizard.total_media
    is_parallel = wizard.is_parallel
    stdscr = app.stdscr
    app.status_msg = None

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
            app.draw(status_segments=_progress_segments(action, run_dry, fallback_label))
            return
        app.draw(status_segments=_progress_segments(action, run_dry, label, percent, detail))

    def _make_cb(kind, filepath):
        base = os.path.basename(filepath)
        pos = wizard.pos_by_path.get(filepath, '?')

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
            return compress_single_image(filepath, wizard.out_format, wizard.quality, save_style=wizard.save_style, compression_root=wizard.compression_root, max_width=wizard.max_width, dry_run=run_dry, progress_callback=cb)
        return compress_single_video(filepath, wizard.container, wizard.crf if wizard.crf is not None else wizard.crf_choice, audio=wizard.audio_mode, save_style=wizard.save_style, compression_root=wizard.compression_root, max_width=wizard.max_width, dry_run=run_dry, progress_callback=cb, cancel_event=cancel_event, codec=wizard.video_codec, sizing=wizard.video_sizing_mode, target_pct=wizard.target_pct, allow_larger=wizard.allow_larger_choice == 'y')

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
            app.draw(status_segments=_progress_segments(
                action, run_dry, f"{action} media in parallel ({wizard.workers} workers)..."))
            executor = ThreadPoolExecutor(max_workers=wizard.workers)
            futures = {executor.submit(_run_media, item): item[1] for item in wizard.target_files}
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
            for idx, (kind, filepath) in enumerate(wizard.target_files):
                if cancel_event.is_set() or _poll_esc():  # ESC cancels remaining files
                    pass_cancelled = True
                    break
                # Live status indicator
                progress_label = f"{action} {kind} {idx+1}/{total_media}... ({os.path.basename(filepath)})"
                app.draw(status_segments=_progress_segments(action, run_dry, progress_label))
                result = _run_media((kind, filepath))
                _record_result(result)
                if result[2] == 'cancelled':
                    pass_cancelled = True
                    break
                if cancel_event.is_set() and idx + 1 < total_media:
                    # ESC landed during this file but it still finished; only
                    # count the pass cancelled if files remain unprocessed. On
                    # the last file the pass completed and must not suppress
                    # the dry-run -> real-run prompt.
                    pass_cancelled = True
                    break
    finally:
        stdscr.timeout(100)
        if hasattr(curses, 'set_escdelay'):
            curses.set_escdelay(1000)
    if counters['processed'] >= total_media:
        # Every file was processed; a late ESC (e.g. in the final progress
        # callback) must not retroactively cancel the pass or suppress the
        # dry-run -> real-run prompt.
        pass_cancelled = False
    try:
        # Restore the single-line footer layout so following prompts (which
        # assume it) leave no stray rows behind.
        app.status_msg = f"⚙️ {action} media {counters['processed']}/{total_media}..."
        app.draw()
    except Exception:
        pass
    return {
        'cancelled': pass_cancelled,
        'compressed': counters['compressed'],
        'saved': counters['saved'],
        'processed': counters['processed'],
        'reasons': pass_reasons,
    }
