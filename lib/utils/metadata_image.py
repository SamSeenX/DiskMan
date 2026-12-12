"""Image metadata (EXIF, GPS, dimensions) for the inspector panel."""


def _to_float(v):
    if isinstance(v, tuple) and len(v) == 2:
        return v[0] / v[1]
    return float(v)


def _to_decimal(coord, ref):
    """Convert an EXIF (d, m, s) coordinate + hemisphere ref to decimal degrees."""
    if not coord or not ref:
        return None
    try:
        d = _to_float(coord[0])
        m = _to_float(coord[1])
        s = _to_float(coord[2])
        dec = d + (m / 60.0) + (s / 3600.0)
        if ref in ('S', 'W'):
            dec = -dec
        return dec
    except Exception:
        return None


def extract_image_metadata(filepath, meta):
    """Fill `meta` with image facts (format, size, EXIF, GPS). Best effort."""
    try:
        from PIL import Image
        from PIL.ExifTags import TAGS
        with Image.open(filepath) as img:
            meta['Format'] = img.format
            meta['Dimensions'] = f"{img.width}x{img.height}"
            meta['Color Mode'] = img.mode

            # Check for resolution (DPI)
            dpi = img.info.get('dpi')
            if dpi:
                meta['Resolution'] = f"{int(dpi[0])} DPI"

            # Check for animation frames
            if getattr(img, 'is_animated', False):
                meta['Frames'] = str(getattr(img, 'n_frames', 1))

            exif_data = img.getexif()
            if exif_data:
                exif_interesting = {
                    'Make': 'Maker',
                    'Model': 'Model',
                    'DateTime': 'Captured',
                    'Software': 'Software',
                    'ExposureTime': 'Exposure',
                    'FNumber': 'Aperture',
                    'ISOSpeedRatings': 'ISO',
                    'LensModel': 'Lens',
                    'FocalLength': 'Focal Len',
                    'Flash': 'Flash',
                    'Orientation': 'Orientation'
                }
                for tag_id, value in exif_data.items():
                    tag_name = TAGS.get(tag_id, tag_id)
                    if tag_name in exif_interesting:
                        if tag_name == 'ExposureTime' and isinstance(value, tuple) and len(value) == 2:
                            value = f"{value[0]}/{value[1]}s"
                        elif tag_name == 'FocalLength':
                            if isinstance(value, tuple) and len(value) == 2:
                                value = f"{value[0]/value[1]:.1f}mm"
                            else:
                                value = f"{float(value):.1f}mm"
                        elif tag_name == 'Flash':
                            try:
                                value = "Fired" if (int(value) & 1) else "Did not fire"
                            except Exception:
                                pass
                        elif tag_name == 'Orientation':
                            orient_map = {
                                1: 'Horizontal',
                                2: 'Mirror horizontal',
                                3: 'Rotate 180',
                                4: 'Mirror vertical',
                                5: 'Mirror horiz + rot 270 CW',
                                6: 'Rotate 90 CW',
                                7: 'Mirror horiz + rot 90 CW',
                                8: 'Rotate 270 CW'
                            }
                            value = orient_map.get(value, str(value))
                        meta[exif_interesting[tag_name]] = str(value)

                # Decode GPS info if available (Tag ID: 34853)
                gps_info = exif_data.get(34853)
                if gps_info:
                    try:
                        # 1=LatRef, 2=Lat, 3=LonRef, 4=Lon, 6=Alt
                        lat_ref = gps_info.get(1)
                        lat = gps_info.get(2)
                        lon_ref = gps_info.get(3)
                        lon = gps_info.get(4)

                        lat_dec = _to_decimal(lat, lat_ref)
                        lon_dec = _to_decimal(lon, lon_ref)
                        if lat_dec is not None and lon_dec is not None:
                            meta['GPS'] = f"{lat_dec:.4f}, {lon_dec:.4f}"

                        alt = gps_info.get(6)
                        if alt:
                            meta['Altitude'] = f"{_to_float(alt):.1f}m"
                    except Exception:
                        pass
    except Exception:
        pass
