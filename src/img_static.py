"""Static image conversion: JPEG/WebP/AVIF with optional background removal."""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageOps
from tqdm import tqdm

from img_config import BG_MATCH_THRESHOLD, BG_REMOVAL_TOLERANCE, BG_SAMPLE_SIZE, color_distance, get_avg_color


def process_static(img, webp_output_path, avif_output_path, jpeg_output_path,
                   webp_exists, avif_exists, jpeg_exists,
                   current_max_width, quality, remove_bg, original_size):
    """Resize one static image and save each missing output format."""
    img = ImageOps.exif_transpose(img)
    original_width, original_height = img.size
    if original_width > current_max_width:
        new_height = int((current_max_width / original_width) * original_height)
        img = img.resize((current_max_width, new_height), Image.Resampling.LANCZOS)

    if not jpeg_exists:
        if img.mode != 'RGB':
            img_jpeg = img.convert('RGB')
        else:
            img_jpeg = img.copy()

        img_jpeg.save(jpeg_output_path, 'jpeg', 
                      quality=quality, 
                      optimize=True, 
                      progressive=True,
                      subsampling=2)

    # Only do background removal and complex processing if we need WebP or AVIF
    if not webp_exists or not avif_exists:
        img_trans = img.convert("RGBA")
        if remove_bg:
            w, h = img_trans.size
            s = BG_SAMPLE_SIZE

            corners = [
                (0, 0, s, s),                 # TL
                (w-s, 0, w, s),               # TR
                (0, h-s, s, h),               # BL
                (w-s, h-s, w, h)              # BR
            ]

            corner_points = [(0,0), (w-1, 0), (0, h-1), (w-1, h-1)] 

            corner_colors = []
            for box in corners:
                corner_colors.append(get_avg_color(img_trans, box))

            bg_detected = False
            matching_indices = []

            for i in range(len(corner_colors)):
                current_matches = [i]
                for j in range(len(corner_colors)):
                    if i == j: continue
                    if color_distance(corner_colors[i], corner_colors[j]) < BG_MATCH_THRESHOLD:
                        current_matches.append(j)

                if len(current_matches) >= 3:
                    bg_detected = True
                    matching_indices = current_matches
                    break

            if bg_detected:
                tqdm.write(f"   ✨ Plain background detected. Removing and cleaning edges...")
                for idx in matching_indices:
                    seed = corner_points[idx]
                    ImageDraw.floodfill(img_trans, seed, (0, 0, 0, 0), thresh=BG_REMOVAL_TOLERANCE)

                alpha = img_trans.getchannel('A')
                alpha = alpha.filter(ImageFilter.MinFilter(3))
                img_trans.putalpha(alpha)

        if not webp_exists:
            img_trans.save(webp_output_path, 'webp', 
                     quality=quality, 
                     lossless=False, 
                     method=6)

        if not avif_exists:
            img_trans.save(avif_output_path, 'avif', 
                     quality=quality,
                     chroma=420)

    # Reporting
    webp_size = os.path.getsize(webp_output_path) if os.path.exists(webp_output_path) else 0
    avif_size = os.path.getsize(avif_output_path) if os.path.exists(avif_output_path) else 0
    jpeg_size = os.path.getsize(jpeg_output_path) if os.path.exists(jpeg_output_path) else 0

    def get_ratio_str(new_size, old_size):
        if old_size == 0: return "N/A"
        percent = (new_size / old_size) * 100
        return f"{percent:.1f}%"

    tqdm.write(f"   Done. Orig: {original_size/1024:.1f} KB")
    if not webp_exists: tqdm.write(f"   + WebP: {webp_size/1024:.1f} KB ({get_ratio_str(webp_size, original_size)})")
    if not avif_exists: tqdm.write(f"   + AVIF: {avif_size/1024:.1f} KB ({get_ratio_str(avif_size, original_size)})")
    if not jpeg_exists: tqdm.write(f"   + JPEG: {jpeg_size/1024:.1f} KB ({get_ratio_str(jpeg_size, original_size)})")
