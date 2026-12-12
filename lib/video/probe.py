"""ffprobe wrapper: stream, duration and bitrate info for one video."""
import json
import subprocess


def probe_video(filepath):
    """ffprobe the file; returns width/height/codecs/duration/bitrates.

    width/height/audio_codec/duration/bitrates are None when absent
    (bitrates are bits/sec from ffprobe and may be 0/missing on some files).
    Attached pictures (cover art) don't count as a video stream. Returns None
    if ffprobe fails. duration is in seconds (float), from the video stream
    or the format.
    """
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-print_format', 'json',
             '-show_streams', '-show_format', filepath],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
    except Exception:
        return None

    info = {'width': None, 'height': None, 'video_codec': None, 'audio_codec': None,
            'duration': None, 'video_bitrate': None, 'audio_bitrate': None}
    for stream in data.get('streams', []):
        codec_type = stream.get('codec_type')
        if codec_type == 'video' and stream.get('disposition', {}).get('attached_pic') != 1:
            if info['video_codec'] is None:
                info['video_codec'] = stream.get('codec_name')
                try:
                    info['width'] = int(stream.get('width') or 0) or None
                except (TypeError, ValueError):
                    info['width'] = None
                try:
                    info['height'] = int(stream.get('height') or 0) or None
                except (TypeError, ValueError):
                    info['height'] = None
                try:
                    info['duration'] = float(stream.get('duration') or 0) or None
                except (TypeError, ValueError):
                    info['duration'] = None
                try:
                    info['video_bitrate'] = int(stream.get('bit_rate') or 0) or None
                except (TypeError, ValueError):
                    info['video_bitrate'] = None
        elif codec_type == 'audio' and info['audio_codec'] is None:
            info['audio_codec'] = stream.get('codec_name')
            try:
                info['audio_bitrate'] = int(stream.get('bit_rate') or 0) or None
            except (TypeError, ValueError):
                info['audio_bitrate'] = None
    if info['duration'] is None:
        try:
            info['duration'] = float(data.get('format', {}).get('duration') or 0) or None
        except (TypeError, ValueError):
            info['duration'] = None
    return info
