"""Compression wizard state: routing, media gathering, step order."""
import os

from ...image_compress import check_and_install_pillow, gather_images, get_creation_time, is_image_file
from ...video_compress import ffmpeg_available, gather_videos, is_video_file
from ...tui import INPUT_BACK
from .wizard_steps import WizardStepsMixin

CODEC_FROM_SHORT = {'h': 'hevc', 'u': 'avc', 'w': 'vp9'}
SIZING_FROM_SHORT = {'b': 'bitrate', 'c': 'crf'}


class CompressionWizard(WizardStepsMixin):
    """The interactive compression wizard: asks steps, remembers answers.

    Prompt defaults come from remembered choices (~/.diskman), built-ins if
    none saved. Flow: scope first - a selected file routes by its own type
    (image questions for images, video questions for videos, bail for
    neither); a folder asks which media types to include. Invalid answers
    re-ask; ESC cancels; Backspace/Delete on an empty answer goes back.
    """

    STEPS = ['scope', 'confirm', 'recursive', 'media', 'save_style', 'backup_loc',
             'format', 'quality', 'video_codec', 'container', 'video_sizing',
             'crf', 'target_pct', 'audio', 'allow_larger',
             'max_width', 'dry_run', 'workers', 'remember']

    def __init__(self, app, saved_defaults):
        self.app = app
        self.items = app.items
        self.current_dir = app.current_dir
        self.selected_idx = app.selected_idx
        # Answers so far; each prompt defaults to the last answer given (or
        # the remembered choice), so Enter keeps it when stepping back and
        # forward again.
        self.ans = dict(saved_defaults)
        # Track answers for "remember choices"; prompts a branch never asks
        # keep their loaded default.
        self.confirm_choice = saved_defaults['confirm']
        self.recursive_choice = saved_defaults['recursive']
        self.backup_loc_choice = saved_defaults['backup_loc']
        self.media_choice = saved_defaults['media']
        self.format_choice = saved_defaults['format']
        self.quality_choice = saved_defaults['quality']
        self.container_choice_saved = saved_defaults['video_container']
        self.crf_choice = saved_defaults['crf']
        self.audio_choice_saved = saved_defaults['video_audio']
        self.codec_choice_saved = saved_defaults['video_codec']
        self.sizing_choice_saved = saved_defaults['video_sizing']
        self.target_pct_choice = saved_defaults['target_pct']
        self.allow_larger_choice = saved_defaults['allow_larger']

        self.scope = None
        self.recursive = False
        self.save_style = None
        self.backup_loc = None
        self.out_format = None
        self.quality = None
        self.container = None
        self.crf = None
        self.video_codec = CODEC_FROM_SHORT[self.codec_choice_saved]
        self.video_sizing_mode = SIZING_FROM_SHORT[self.sizing_choice_saved]
        self.target_pct = self.target_pct_choice
        self.allow_larger = False
        self.audio_mode = None
        self.max_width = 0
        self.dry_run = False
        self.workers = 1
        self.remember = True
        self.route = None
        self.folder_path = None
        self.target_root = None
        self.image_files = []
        self.video_files = []
        self.selected_name = None

    def compute_route(self):
        """Decide what the selected scope points at and gather its files."""
        self.image_files = []
        self.video_files = []
        self.selected_name = None
        if self.scope == 's' and self.items:
            name, _, is_dir, _, _ = self.items[self.selected_idx]
            path = os.path.realpath(os.path.join(self.current_dir, name))
            if is_dir:
                self.route = 'sel_dir'
                self.folder_path = path
                self.target_root = None
                self.selected_name = name
            elif is_image_file(path):
                self.route = 'sel_image'
                self.folder_path = None
                self.target_root = os.path.dirname(path)
                self.image_files = [path]
                self.media_choice = 'i'
            elif is_video_file(path):
                self.route = 'sel_video'
                self.folder_path = None
                self.target_root = os.path.dirname(path)
                self.video_files = [path]
                self.media_choice = 'v'
            else:
                self.route = 'unsupported'
                self.folder_path = None
                self.target_root = None
        else:
            self.route = 'folder'
            self.folder_path = self.current_dir
            self.target_root = None

    def prepare(self):
        """(Re)gather files for the current scope/media/recursive answers.

        Also checks the tools they need. Returns an error status or None.
        """
        if self.route in ('folder', 'sel_dir'):
            self.target_root = self.folder_path
            self.image_files = gather_images(self.folder_path, recursive=self.recursive) if self.media_choice in ('i', 'b') else []
            self.video_files = gather_videos(self.folder_path, recursive=self.recursive) if self.media_choice in ('v', 'b') else []
        if not self.image_files and not self.video_files:
            return "⚠️ No matching media files found."
        if self.image_files and not check_and_install_pillow(self.app.stdscr, safe_addstr_fn=self.app.stdscr.addstr):
            return "❌ Error: Failed to import/install Pillow library."
        if self.video_files and not ffmpeg_available():
            return "❌ ffmpeg/ffprobe not found. Install with: brew install ffmpeg"
        return None

    def run(self):
        """Run the wizard; True when all steps were answered, False if aborted."""
        step_idx = 0
        while True:
            step = self.STEPS[step_idx]
            result = self.ask(step)
            if result is INPUT_BACK:
                prev_step = self.find_step(step_idx, -1)
                if prev_step is not None:
                    step_idx = prev_step
                continue
            if result is None:
                self.app.set_status("ℹ️ Compression canceled.")
                return False
            abort_msg = self.store(step, result)
            if abort_msg:
                self.app.set_status(abort_msg)
                return False
            nxt_step = self.find_step(step_idx, 1)
            if nxt_step is None:
                return True
            step_idx = nxt_step

    def choices(self):
        """The answers to persist as next run's defaults."""
        return {
            'scope': self.scope,
            'confirm': self.confirm_choice,
            'recursive': self.recursive_choice,
            'format': self.format_choice,
            'quality': self.quality_choice,
            'save_style': self.save_style,
            'backup_loc': self.backup_loc_choice,
            'max_width': self.max_width,
            'dry_run': 'y' if self.dry_run else 'n',
            'workers': self.workers,
            'remember': 'y' if self.remember else 'n',
            'media': self.media_choice,
            'video_container': self.container_choice_saved,
            'crf': self.crf_choice,
            'video_audio': self.audio_choice_saved,
            'video_codec': self.codec_choice_saved,
            'video_sizing': self.sizing_choice_saved,
            'target_pct': self.target_pct_choice,
            'allow_larger': self.allow_larger_choice,
        }

    def prepare_targets(self):
        """Sort the gathered files and derive the pass's per-run values."""
        target_files = [('image', p) for p in self.image_files] + [('video', p) for p in self.video_files]
        # Sort chronologically by birthtime/mtime to preserve timeline order
        target_files.sort(key=lambda item: get_creation_time(item[1]))
        self.target_files = target_files
        self.total_media = len(target_files)
        self.pos_by_path = {path: idx + 1 for idx, (kind, path) in enumerate(target_files)}
        self.is_parallel = self.workers > 1 and self.total_media > 1
        self.compression_root = self.target_root if (
            self.recursive and self.save_style == 'o' and self.backup_loc == 'root') else None
