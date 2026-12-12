"""Per-step prompts and answer handling for the compression wizard."""
from ..prompts import (
    _ask_choice, _ask_validated, _parse_crf, _parse_max_width, _parse_quality,
    _parse_target_pct, _parse_workers, _parse_yes_no,
)


class WizardStepsMixin:
    """ask()/store() for each wizard step; used by CompressionWizard."""

    def visible(self, step):
        """Whether a step applies to the current answers."""
        if step == 'confirm':
            return self.route == 'sel_dir'
        if step in ('recursive', 'media'):
            return self.route in ('sel_dir', 'folder')
        if step == 'backup_loc':
            return bool(self.recursive and self.save_style == 'o')
        if step in ('format', 'quality'):
            return bool(self.image_files)
        if step in ('video_codec', 'video_sizing', 'audio', 'allow_larger'):
            return bool(self.video_files)
        if step == 'container':
            # VP9 forces WebM; HEVC still lets the user pick mp4/mkv.
            return bool(self.video_files) and self.video_codec != 'vp9'
        if step == 'crf':
            return bool(self.video_files) and self.video_sizing_mode == 'crf'
        if step == 'target_pct':
            return bool(self.video_files) and self.video_sizing_mode == 'bitrate'
        return True

    def find_step(self, start, direction):
        """Next visible step index from start in direction, or None."""
        i = start + direction
        while 0 <= i < len(self.STEPS):
            if self.visible(self.STEPS[i]):
                return i
            i += direction
        return None

    def ask(self, step):
        """Ask one step's question and return the answer (INPUT_BACK/None pass through)."""
        stdscr = self.app.stdscr
        ans = self.ans
        if step == 'scope':
            self.scope = _ask_choice(stdscr, "Compress: [s]elected file, or [f]older?", ans['scope'],
                                     {'s': 's', 'f': 'f'}, "enter s or f", allow_back=True)
            return self.scope
        if step == 'confirm':
            self.confirm_dir = _ask_validated(stdscr, f"Compress media inside folder '{self.selected_name}'? ([y]es/[n]o)", ans['confirm'], _parse_yes_no, allow_back=True)
            return self.confirm_dir
        if step == 'recursive':
            self.recursive = _ask_validated(stdscr, "Compress recursively? ([y]es/[n]o)", ans['recursive'], _parse_yes_no, allow_back=True)
            return self.recursive
        if step == 'media':
            media = _ask_choice(stdscr, "Media to compress: [i]mages, [v]ideos, or [b]oth?", ans['media'],
                                {'i': 'i', 'image': 'i', 'images': 'i',
                                 'v': 'v', 'video': 'v', 'videos': 'v',
                                 'b': 'b', 'both': 'b', 'all': 'b'},
                                "enter i, v or b", allow_back=True)
            return media
        if step == 'save_style':
            self.save_style = _ask_choice(stdscr, "Save: [o]riginals in subfolder, or [c]ompressed in subfolder? (o/c)", ans['save_style'],
                                          {'o': 'o', 'originals': 'o', 'c': 'c', 'compressed': 'c'},
                                          "enter o or c", allow_back=True)
            return self.save_style
        if step == 'backup_loc':
            self.backup_loc = _ask_choice(stdscr, "Save originals in: [r]oot directory or [e]ach relative directory? (r/e)", ans['backup_loc'],
                                          {'r': 'root', 'root': 'root', 'e': 'each', 'each': 'each', 'relative': 'each'},
                                          "enter r or e", allow_back=True)
            return self.backup_loc
        if step == 'format':
            self.out_format = _ask_choice(stdscr, "Output format ([w]ebp/[j]peg)", ans['format'],
                                          {'w': 'webp', 'webp': 'webp', 'j': 'jpeg', 'jpeg': 'jpeg'},
                                          "enter w or j", allow_back=True)
            return self.out_format
        if step == 'quality':
            self.quality = _ask_validated(stdscr, "Compression quality (1-100)", str(ans['quality']), _parse_quality, allow_back=True)
            return self.quality
        if step == 'video_codec':
            self.video_codec = _ask_choice(stdscr, "Codec: [h]EVC smaller (Mac/modern; some TVs can't play) or [u]niversal H.264 (TV-safe)? [w]ebm/VP9?", ans['video_codec'],
                                           {'h': 'hevc', 'hevc': 'hevc', 'u': 'avc', 'a': 'avc', 'h264': 'avc', 'universal': 'avc', 'w': 'vp9', 'vp9': 'vp9', 'webm': 'vp9'},
                                           "enter h, u or w", allow_back=True)
            return self.video_codec
        if step == 'container':
            if self.video_codec == 'hevc':
                container_default = 'm' if ans['video_container'] == 'w' else ans['video_container']
                self.container = _ask_choice(stdscr, "Video container ([m]p4/m[k]v)", container_default,
                                             {'m': 'mp4', 'mp4': 'mp4', 'k': 'mkv', 'mkv': 'mkv'},
                                             "enter m or k", allow_back=True)
            else:
                self.container = _ask_choice(stdscr, "Video container ([m]p4/[w]ebm/m[k]v)", ans['video_container'],
                                             {'m': 'mp4', 'mp4': 'mp4', 'w': 'webm', 'webm': 'webm', 'k': 'mkv', 'mkv': 'mkv'},
                                             "enter m, w or k", allow_back=True)
            return self.container
        if step == 'video_sizing':
            self.video_sizing_mode = _ask_choice(stdscr, "Size videos by: [b]itrate (% of source) or [c]RF quality?", ans['video_sizing'],
                                                 {'b': 'bitrate', 'bitrate': 'bitrate', 'c': 'crf', 'crf': 'crf'},
                                                 "enter b or c", allow_back=True)
            return self.video_sizing_mode
        if step == 'crf':
            self.crf = _ask_validated(stdscr, "Video quality CRF (0-51, lower is better)", str(ans['crf']), _parse_crf, allow_back=True)
            return self.crf
        if step == 'target_pct':
            self.target_pct = _ask_validated(stdscr, "Target bitrate as % of source video bitrate (10-100)", str(ans['target_pct']), _parse_target_pct, allow_back=True)
            return self.target_pct
        if step == 'audio':
            self.audio_mode = _ask_choice(stdscr, "Audio: [c]opy (keep), or [d]rop?", ans['video_audio'],
                                          {'c': 'copy', 'copy': 'copy', 'keep': 'copy', 'd': 'drop', 'drop': 'drop', 'none': 'drop'},
                                          "enter c or d", allow_back=True)
            return self.audio_mode
        if step == 'allow_larger':
            self.allow_larger = _ask_validated(stdscr, "⚠️ Allow outputs LARGER than inputs (e.g. HEVC→H.264 for TV)? ([y]es/[n]o)", ans['allow_larger'], _parse_yes_no, allow_back=True)
            return self.allow_larger
        if step == 'max_width':
            self.max_width = _ask_validated(stdscr, "Max width in pixels (0 = keep original size)", str(ans['max_width']), _parse_max_width, allow_back=True)
            return self.max_width
        if step == 'dry_run':
            self.dry_run = _ask_validated(stdscr, "Dry run only (no files changed)? ([y]es/[n]o)", ans['dry_run'], _parse_yes_no, allow_back=True)
            return self.dry_run
        if step == 'workers':
            self.workers = _ask_validated(stdscr, "Parallel workers (1-32)", str(ans['workers']), _parse_workers, allow_back=True)
            return self.workers
        # remember
        self.remember = _ask_validated(stdscr, "Remember these choices as defaults next time? ([y]es/[n]o)", ans['remember'], _parse_yes_no, allow_back=True)
        return self.remember

    def store(self, step, result):
        """Record an answer into ans/choices; returns an abort message or None."""
        prepare_error = None
        if step == 'scope':
            self.ans['scope'] = self.scope
            self.compute_route()
            if self.route == 'unsupported':
                return "❌ Selected file is not a supported image or video format."
            if self.route in ('sel_image', 'sel_video'):
                prepare_error = self.prepare()
        elif step == 'confirm':
            self.confirm_choice = 'y' if self.confirm_dir else 'n'
            self.ans['confirm'] = self.confirm_choice
            if not self.confirm_dir:
                return "ℹ️ Compression canceled."
        elif step == 'recursive':
            self.recursive_choice = 'y' if self.recursive else 'n'
            self.ans['recursive'] = self.recursive_choice
        elif step == 'media':
            self.media_choice = result
            self.ans['media'] = result
            prepare_error = self.prepare()
        elif step == 'save_style':
            self.ans['save_style'] = self.save_style
        elif step == 'backup_loc':
            self.backup_loc_choice = 'r' if self.backup_loc == 'root' else 'e'
            self.ans['backup_loc'] = self.backup_loc_choice
        elif step == 'format':
            self.format_choice = 'j' if self.out_format == 'jpeg' else 'w'
            self.ans['format'] = self.format_choice
        elif step == 'quality':
            self.quality_choice = self.quality
            self.ans['quality'] = self.quality
        elif step == 'video_codec':
            self.codec_choice_saved = {'hevc': 'h', 'avc': 'u', 'vp9': 'w'}[self.video_codec]
            self.ans['video_codec'] = self.codec_choice_saved
            if self.video_codec == 'vp9':
                self.container = 'webm'
                self.container_choice_saved = 'w'
                self.ans['video_container'] = 'w'
            elif self.video_codec == 'hevc' and self.ans['video_container'] == 'w':
                self.ans['video_container'] = 'm'
                self.container_choice_saved = 'm'
        elif step == 'container':
            self.container_choice_saved = {'mp4': 'm', 'webm': 'w', 'mkv': 'k'}[self.container]
            self.ans['video_container'] = self.container_choice_saved
        elif step == 'video_sizing':
            self.sizing_choice_saved = 'b' if self.video_sizing_mode == 'bitrate' else 'c'
            self.ans['video_sizing'] = self.sizing_choice_saved
        elif step == 'crf':
            self.crf_choice = self.crf
            self.ans['crf'] = self.crf
        elif step == 'target_pct':
            self.target_pct_choice = self.target_pct
            self.ans['target_pct'] = self.target_pct
        elif step == 'audio':
            self.audio_choice_saved = 'c' if self.audio_mode == 'copy' else 'd'
            self.ans['video_audio'] = self.audio_choice_saved
        elif step == 'allow_larger':
            self.allow_larger_choice = 'y' if self.allow_larger else 'n'
            self.ans['allow_larger'] = self.allow_larger_choice
        elif step == 'max_width':
            self.ans['max_width'] = self.max_width
        elif step == 'dry_run':
            self.ans['dry_run'] = 'y' if self.dry_run else 'n'
        elif step == 'workers':
            self.ans['workers'] = self.workers
        elif step == 'remember':
            self.ans['remember'] = 'y' if self.remember else 'n'
        return prepare_error
