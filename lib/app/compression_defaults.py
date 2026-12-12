"""Remembered compression-wizard choices, persisted under ~/.diskman/."""
import json
import os

from ..image_compress import default_workers

# Remembered compression-wizard choices, persisted like the theme cache
# (~/.diskman/) so the wizard defaults to what the user last picked.
COMPRESSION_DEFAULTS_FILE = os.path.join(os.path.expanduser("~/.diskman"), "compression_defaults.json")

_COMPRESSION_BUILTIN_DEFAULTS = {
    'scope': 'f', 'confirm': 'y', 'recursive': 'y', 'format': 'j',
    'quality': 69, 'save_style': 'o', 'backup_loc': 'r',
    'max_width': 0, 'dry_run': 'n', 'workers': default_workers(), 'remember': 'y',
    'media': 'i', 'video_container': 'm', 'crf': 23, 'video_audio': 'c',
    # Video codec/sizing default to the smaller HEVC + capped-bitrate path
    # (Mac/modern-device optimized); 'u' is universal H.264 for TV/older
    # devices, 'w' is VP9/WebM. Older saved files without these keys migrate
    # to these built-ins. target_pct stays at 75: 55 visibly softened
    # detailed footage, and the bitrate floor in lib/video_compress.py
    # already prevents over-compressing low-bitrate sources.
    'video_codec': 'h', 'video_sizing': 'b', 'target_pct': 75,
    # Opt-in: keep video outputs that come out larger than the input
    # (e.g. HEVC→H.264 for a TV that can't play HEVC). Default off.
    'allow_larger': 'n',
}
_COMPRESSION_CHOICE_VALUES = {
    'scope': {'s', 'f'}, 'confirm': {'y', 'n'}, 'recursive': {'y', 'n'},
    'format': {'j', 'w'}, 'save_style': {'o', 'c'}, 'backup_loc': {'r', 'e'},
    'dry_run': {'y', 'n'}, 'remember': {'y', 'n'},
    'media': {'i', 'v', 'b'}, 'video_container': {'m', 'w', 'k'},
    'video_audio': {'c', 'd'}, 'video_codec': {'h', 'u', 'w'},
    'video_sizing': {'b', 'c'}, 'allow_larger': {'y', 'n'},
}
_COMPRESSION_INT_RANGES = {
    'quality': (1, 100), 'max_width': (0, 100000), 'workers': (1, 32), 'crf': (0, 51),
    'target_pct': (10, 100),
}


def _validated_compression_defaults(raw):
    """Merge `raw` over built-in defaults, keeping only known, in-range values."""
    defaults = dict(_COMPRESSION_BUILTIN_DEFAULTS)
    if not isinstance(raw, dict):
        return defaults
    for key, allowed in _COMPRESSION_CHOICE_VALUES.items():
        if raw.get(key) in allowed:
            defaults[key] = raw[key]
    for key, (low, high) in _COMPRESSION_INT_RANGES.items():
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
            defaults[key] = value
    return defaults


def load_compression_defaults(path=COMPRESSION_DEFAULTS_FILE):
    """Load remembered wizard choices from ~/.diskman/compression_defaults.json (built-ins if absent/invalid)."""
    try:
        with open(path, "r") as f:
            return _validated_compression_defaults(json.load(f))
    except Exception:
        return dict(_COMPRESSION_BUILTIN_DEFAULTS)


def save_compression_defaults(choices, path=COMPRESSION_DEFAULTS_FILE):
    """Persist wizard choices to ~/.diskman/compression_defaults.json; IO errors are swallowed like the theme cache."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(_validated_compression_defaults(choices), f)
    except Exception:
        pass


def clear_compression_defaults(path=COMPRESSION_DEFAULTS_FILE):
    """Forget remembered wizard choices (next run falls back to built-in defaults)."""
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass
