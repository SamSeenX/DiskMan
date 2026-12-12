"""Media compression flow: wizard -> pass(es) -> summary."""
import curses

from ..compression_defaults import (
    clear_compression_defaults,
    load_compression_defaults,
    save_compression_defaults,
)
from ..prompts import _ask_validated, _parse_yes_no
from .passes import execute_pass
from .summary import saved_phrase, summarize, wait_for_ack
from .wizard import CompressionWizard


def run_compression(app):
    """Run the 'i' key flow: ask the wizard, compress, show the summary."""
    wizard = CompressionWizard(app, load_compression_defaults())
    if not wizard.run():
        return
    if wizard.remember:
        save_compression_defaults(wizard.choices())
    else:
        clear_compression_defaults()
    wizard.prepare_targets()

    stats = execute_pass(app, wizard, wizard.dry_run)
    dry_run = wizard.dry_run

    # A finished dry run shows its results, then offers to compress
    # for real with the same choices.
    if dry_run and not stats['cancelled'] and stats['compressed'] > 0 \
            and stats['processed'] >= wizard.total_media:
        # Discard keys queued while the pass was finishing (e.g.
        # Enter/'y' pressed at 100% during the backup-copy commit,
        # when nothing polls input). Without this the prompt would
        # consume a stale key instantly and appear to vanish.
        if hasattr(curses, 'flushinp'):
            curses.flushinp()
        proceed_msg = (f"🧪 Would compress {stats['compressed']}/{wizard.total_media} media. "
                       f"{saved_phrase(stats['saved'], True, approx=True)} Real run now? ([y]es/[n]o)")
        if _ask_validated(app.stdscr, proceed_msg, 'n', _parse_yes_no):
            stats = execute_pass(app, wizard, False)
            dry_run = False

    status_msg = summarize(app, wizard, stats, dry_run)
    wait_for_ack(app, status_msg)
