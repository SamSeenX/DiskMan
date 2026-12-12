"""Animated (GIF/WebP) conversion: animated WebP/AVIF/GIF plus a static JPEG."""
import os

from PIL import Image, ImageSequence
from tqdm import tqdm


def process_animated(img, webp_output_path, avif_output_path, gif_output_path, jpeg_output_path,
                     webp_exists, avif_exists, gif_exists, jpeg_exists,
                     current_max_width, quality, original_size):
    """Convert every frame, then save each missing animated output format."""
    frames = []
    duration = img.info.get('duration', 100)
    loop = img.info.get('loop', 0)

    # Only load frames if we actually need to generate something animated or the static frame
    # But since we need frames for everything, we just load them.

    for frame in ImageSequence.Iterator(img):
        frame = frame.convert("RGBA")

        # Resize Frame
        original_width, original_height = frame.size
        if original_width > current_max_width:
            new_height = int((current_max_width / original_width) * original_height)
            frame = frame.resize((current_max_width, new_height), Image.Resampling.LANCZOS)

        # --- Clean Alpha ---
        datas = frame.getdata()
        new_data = []
        has_transparency = False
        for item in datas:
            if item[3] == 0:
                new_data.append((0, 0, 0, 0))
                has_transparency = True
            else:
                new_data.append(item)

        if has_transparency:
            frame.putdata(new_data)

        frames.append(frame)

    if not frames:
        return

    # 1. Save Animated WebP
    if not webp_exists:
        frames[0].save(webp_output_path, format='WEBP',
                       save_all=True, append_images=frames[1:],
                       optimize=True, quality=quality, duration=duration, loop=loop,
                       method=6)

    # 2. Save Animated AVIF
    if not avif_exists:
        try:
            frames[0].save(avif_output_path, format='AVIF',
                           save_all=True, append_images=frames[1:],
                           quality=quality, duration=duration, loop=loop)
        except Exception:
            pass 

    # 3. Save Optimized GIF
    if not gif_exists:
        gif_frames = [f.convert('P', palette=Image.Palette.ADAPTIVE) for f in frames]
        gif_frames[0].save(gif_output_path, format='GIF',
                           save_all=True, append_images=gif_frames[1:],
                           optimize=True, duration=duration, loop=loop)

    # 4. Save Static JPEG (Frame 0)
    if not jpeg_exists:
        first_frame_rgb = frames[0].convert("RGB")
        first_frame_rgb.save(jpeg_output_path, 'jpeg', 
                             quality=quality, optimize=True, progressive=True, subsampling=2)

    # Sizes for report
    webp_size = os.path.getsize(webp_output_path) if os.path.exists(webp_output_path) else 0
    gif_size = os.path.getsize(gif_output_path) if os.path.exists(gif_output_path) else 0

    tqdm.write(f"   Done. Orig: {original_size/1024:.1f} KB")
