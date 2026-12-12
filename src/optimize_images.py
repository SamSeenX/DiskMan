import os
import argparse
import re
from PIL import Image
from tqdm import tqdm # For a nice progress bar

try:  # imported as src.optimize_images
    from .img_animated import process_animated
    from .img_config import (AVIF_SUBFOLDER, GIF_SUBFOLDER, JPEG_SUBFOLDER, MAX_WIDTH,
                             QUALITY, SOURCE_FOLDER, WEBP_SUBFOLDER)
    from .img_static import process_static
except ImportError:  # run as a script: python3 src/optimize_images.py
    from img_animated import process_animated
    from img_config import (AVIF_SUBFOLDER, GIF_SUBFOLDER, JPEG_SUBFOLDER, MAX_WIDTH,
                            QUALITY, SOURCE_FOLDER, WEBP_SUBFOLDER)
    from img_static import process_static

def optimize_and_convert(force=False, remove_bg=False, specific_file=None, custom_width=None):
    """
    Resizes, compresses, and converts images. 
    Handles Animations (GIF/WebP) and Static images differently.
    """
    
    os.makedirs(AVIF_SUBFOLDER, exist_ok=True)
    os.makedirs(WEBP_SUBFOLDER, exist_ok=True)
    os.makedirs(JPEG_SUBFOLDER, exist_ok=True)
    os.makedirs(GIF_SUBFOLDER, exist_ok=True)

    print(f"Source folder: {SOURCE_FOLDER}")
    print(f"Output folders: {AVIF_SUBFOLDER}, {WEBP_SUBFOLDER}, {JPEG_SUBFOLDER}, {GIF_SUBFOLDER}")
    
    supported_extensions = ('.jpg', '.jpeg', '.png', '.webp', '.gif') 
    
    all_files_paths = []

    if specific_file:
        # Check if specific file exists
        if os.path.exists(specific_file) and os.path.isfile(specific_file):
            all_files_paths = [specific_file]
        # Check if it exists inside source folder
        elif os.path.exists(os.path.join(SOURCE_FOLDER, specific_file)):
             all_files_paths = [os.path.join(SOURCE_FOLDER, specific_file)]
        else:
             print(f"Error: File '{specific_file}' not found.")
             return
    else:
        if not os.path.exists(SOURCE_FOLDER):
             print(f"Source folder '{SOURCE_FOLDER}' does not exist.")
             return

        files_in_dir = [f for f in os.listdir(SOURCE_FOLDER) 
                     if f.lower().endswith(supported_extensions) and os.path.isfile(os.path.join(SOURCE_FOLDER, f))]

        if not files_in_dir:
            print(f"No valid images found in '{SOURCE_FOLDER}'.")
            return
            
        all_files_paths = [os.path.join(SOURCE_FOLDER, f) for f in files_in_dir]

    print(f"Found {len(all_files_paths)} images to process.")

    # Pre-calculate stem counts for collision handling (only relevant if processing batch from source, 
    # but harmless to do for single file too, though mostly 1)
    stem_counts = {}
    for path in all_files_paths:
        f_name = os.path.basename(path)
        stem = os.path.splitext(f_name)[0].lower()
        stem_counts[stem] = stem_counts.get(stem, 0) + 1

    for input_path in tqdm(all_files_paths, desc="Processing Images"):
        filename = os.path.basename(input_path)
        
        try:
            original_size = os.path.getsize(input_path)
        except OSError:
            original_size = 0

        stem = os.path.splitext(filename)[0]
        if stem_counts.get(stem.lower(), 0) > 1:
             ext = os.path.splitext(filename)[1]
             base_name = f"{stem}{ext.replace('.', '_')}"
        else:
             base_name = stem

        webp_output_path = os.path.join(WEBP_SUBFOLDER, base_name + ".webp")
        avif_output_path = os.path.join(AVIF_SUBFOLDER, base_name + ".avif")
        jpeg_output_path = os.path.join(JPEG_SUBFOLDER, base_name + ".jpg")
        gif_output_path = os.path.join(GIF_SUBFOLDER, base_name + ".gif")
        
        # --- Determine Max Width ---
        if custom_width:
             current_max_width = custom_width
        else:
            current_max_width = MAX_WIDTH
            match = re.search(r'(\d+)$', stem)
            if match:
                 try:
                     val = int(match.group(1))
                     if 100 <= val <= 10000:
                         current_max_width = val
                 except ValueError:
                     pass
        
        # --- Smart Check: Skip if all exist ---
        # For GIFs, we check all 4. For others, we check WebP, AVIF, JPEG.
        is_gif_input = filename.lower().endswith('.gif')
        
        if force:
            webp_exists = False
            avif_exists = False
            jpeg_exists = False
            gif_exists = False
        else:
            webp_exists = os.path.exists(webp_output_path)
            avif_exists = os.path.exists(avif_output_path)
            jpeg_exists = os.path.exists(jpeg_output_path)
            gif_exists = os.path.exists(gif_output_path)

        if is_gif_input:
            if webp_exists and avif_exists and jpeg_exists and gif_exists:
                tqdm.write(f"⏭️  Skipping {filename} (All formats exist)")
                continue
        else:
            if webp_exists and avif_exists and jpeg_exists:
                tqdm.write(f"⏭️  Skipping {filename} (All formats exist)")
                continue

        # If we are here, something is missing.
        missing_formats = []
        if not webp_exists: missing_formats.append("WebP")
        if not avif_exists: missing_formats.append("AVIF")
        if not jpeg_exists: missing_formats.append("JPEG")
        if is_gif_input and not gif_exists: missing_formats.append("GIF")
        
        tqdm.write(f"⚙️  Processing {filename}. Missing: {', '.join(missing_formats)}")

        try:
            with Image.open(input_path) as img:
                
                # Check for Animation
                is_animated = getattr(img, "is_animated", False) and img.n_frames > 1

                if is_animated:
                    process_animated(img, webp_output_path, avif_output_path, gif_output_path,
                                     jpeg_output_path, webp_exists, avif_exists, gif_exists,
                                     jpeg_exists, current_max_width, QUALITY, original_size)
                else:
                    process_static(img, webp_output_path, avif_output_path, jpeg_output_path,
                                   webp_exists, avif_exists, jpeg_exists,
                                   current_max_width, QUALITY, remove_bg, original_size)
                
        except Exception as e:
            tqdm.write(f"\n[ERROR] Failed to process {filename}: {e}")

    print("\n✅ Image optimization complete!")
    print(f"Check the '{WEBP_SUBFOLDER}', '{AVIF_SUBFOLDER}', '{JPEG_SUBFOLDER}', and '{GIF_SUBFOLDER}' folders.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Optimize and convert images.")
    parser.add_argument("--force", action="store_true", help="Force regeneration of all images.")
    parser.add_argument("--remove-bg", action="store_true", help="Enable background removal.")
    parser.add_argument("--file", type=str, help="Specific file to process.")
    parser.add_argument("--ts", type=int, help="Custom target width (overrides default/filename width).")
    args = parser.parse_args()
    optimize_and_convert(force=args.force, remove_bg=args.remove_bg, specific_file=args.file, custom_width=args.ts)
