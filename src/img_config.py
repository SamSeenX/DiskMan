"""Shared configuration and colour helpers for the image optimizer."""
import math
import os

from PIL import Image

# --- Configuration ---
BASE_FOLDER = "img"
SOURCE_FOLDER = os.path.join(BASE_FOLDER, "_ORG")
MAX_WIDTH = 800
QUALITY = 45  # Reduced to 45 for tighter compression
BG_REMOVAL_TOLERANCE = 20 
BG_SAMPLE_SIZE = 10 
BG_MATCH_THRESHOLD = 20 

AVIF_SUBFOLDER = os.path.join(BASE_FOLDER, "avif")
WEBP_SUBFOLDER = os.path.join(BASE_FOLDER, "webp")
JPEG_SUBFOLDER = os.path.join(BASE_FOLDER, "jpeg")
GIF_SUBFOLDER = os.path.join(BASE_FOLDER, "gif") # New folder for optimized GIFs
# --- End Configuration ---

def get_avg_color(img, box):
    """Calculates the average color of a region."""
    region = img.crop(box)
    avg_pixel = region.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    return avg_pixel

def color_distance(c1, c2):
    """Calculates Euclidean distance between two RGB(A) colors."""
    r_diff = c1[0] - c2[0]
    g_diff = c1[1] - c2[1]
    b_diff = c1[2] - c2[2]
    return math.sqrt(r_diff**2 + g_diff**2 + b_diff**2)
