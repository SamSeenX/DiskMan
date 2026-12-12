"""Run ffmpeg and stream its -progress output to a callback."""
import subprocess
import threading
import time

from .progress import _fmt_bytes, _fmt_clock, _notify


def _run_ffmpeg(cmd, duration, progress_callback=None, cancel_event=None, size_limit=None):
    """Run ffmpeg, streaming its -progress key=value blocks to the callback.

    Returns (returncode, cancelled, oversize). `duration` (seconds, may be
    None) turns out_time_us into a percent. Setting `cancel_event`
    terminates ffmpeg; the caller then discards the partial temp file.
    When `size_limit` is given and ffmpeg's reported output size passes
    it, the encode is aborted early with oversize=True: the output file
    only grows, so it can never end up smaller than the limit.
    """
    if cancel_event is not None and cancel_event.is_set():
        return -1, True, False
    cancelled = False
    oversize = False
    proc = None
    try:
        # stdin=DEVNULL: ffmpeg reads single-key commands from an inherited
        # terminal stdin, which would steal keypresses (e.g. ESC-to-cancel)
        # from the calling TUI.
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1)

        def _drain_stderr():
            try:
                proc.stderr.read()
            except Exception:
                pass

        drain = threading.Thread(target=_drain_stderr, daemon=True)
        drain.start()

        start = time.monotonic()
        block = {}
        last_notify = 0.0
        last_pct = -1
        max_out_us = 0  # ffmpeg can emit out_time going backwards mid-encode; clamp it
        for line in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                proc.terminate()
                break
            line = line.strip()
            if '=' not in line:
                continue
            key, value = line.split('=', 1)
            block[key] = value
            if key != 'progress':
                continue
            percent = None
            try:
                out_us = int(block.get('out_time_us') or block.get('out_time_ms') or 0)
            except ValueError:
                out_us = 0
            max_out_us = max(max_out_us, out_us)
            out_us = max_out_us
            if duration and out_us:
                percent = min(100.0, max(0.0, out_us / 1_000_000 / duration * 100))
            details = []
            if duration:
                details.append(f"{_fmt_clock(out_us / 1_000_000)} / {_fmt_clock(duration)}")
            if block.get('speed') and block['speed'].strip() not in ('', 'N/A'):
                details.append(block['speed'].strip())
            oversize_now = False
            if block.get('total_size'):
                try:
                    total_size = int(block['total_size'])
                    details.append(f"out {_fmt_bytes(total_size)}")
                    if size_limit and total_size >= size_limit:
                        oversize_now = True
                    elif (size_limit and percent is not None and percent >= 10.0
                          and total_size / (percent / 100.0) > size_limit * 1.05):
                        # Projected final size already exceeds the input by
                        # a safety margin at >=10% through: this encode can
                        # never commit, so stop now instead of after an hour.
                        oversize_now = True
                except ValueError:
                    pass
            if percent and percent > 0.5:
                eta = (time.monotonic() - start) * (100 - percent) / percent
                details.append(f"ETA {_fmt_clock(eta)}")
            pct_key = int(percent) if percent is not None else -1
            now = time.monotonic()
            if value == 'end' or oversize_now or now - last_notify >= 0.2 or pct_key != last_pct:
                _notify(progress_callback, 'encoding', percent, ' · '.join(details))
                last_notify = now
                last_pct = pct_key
            block = {}
            if oversize_now:
                # Output already reached the input size and only grows from
                # here, so this encode can never commit. Stop it now.
                oversize = True
                proc.terminate()
                break
        if cancelled or oversize:
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        rc = proc.wait()
        drain.join(timeout=2)
        return rc, cancelled, oversize
    except Exception:
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
        return -1, cancelled, oversize
