"""Pillow-side operations: EXIF/ICC handling, resizing, save options."""


def _extract_exif_icc(img, drop_tags=(274, 513, 514)):
    """Capture EXIF and ICC profile for re-saving.

    Orientation (274) and thumbnail offset/length (513, 514) tags are dropped:
    pixels have already been transposed, so keeping them would double-rotate
    the image (or point at stale thumbnail data) in EXIF-aware viewers.
    Callers that resized the image also pass 256/257 (width/height), since
    the stored dimensions would no longer match the pixels.
    """
    icc_profile = img.info.get('icc_profile')
    exif_bytes = None
    try:
        exif = img.getexif()
        if exif:
            for tag in drop_tags:
                exif.pop(tag, None)
            exif_bytes = exif.tobytes()
    except Exception:
        exif_bytes = None
    return exif_bytes, icc_profile


def _resize_to_max_width(img, max_width):
    """Downscale (never upscale) so width <= max_width, preserving aspect. Returns (img, resized)."""
    if not max_width or max_width <= 0:
        return img, False
    width, height = img.size
    if width <= max_width:
        return img, False
    from PIL import Image
    resample = getattr(Image, 'Resampling', Image).LANCZOS
    new_height = max(1, int(round(height * max_width / width)))
    return img.resize((max_width, new_height), resample), True


def _prepare_for_save(img, out_format):
    """Flatten alpha onto white for JPEG; plain convert('RGB') composites transparency on black."""
    if out_format == 'jpeg' and img.mode in ('RGBA', 'LA', 'P'):
        from PIL import Image
        rgba = img.convert('RGBA')
        background = Image.new('RGB', rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return img


def _save_kwargs(out_format, quality, img_mode, exif_bytes, icc_profile):
    """Pillow save options: optimisation flags on top of format+quality, metadata preserved when present."""
    kwargs = {'format': out_format.upper(), 'quality': quality}
    if out_format == 'jpeg':
        kwargs.update({'optimize': True, 'progressive': True})
        if img_mode == 'RGB':
            kwargs['subsampling'] = 2
    else:
        kwargs['method'] = 6
    if exif_bytes:
        kwargs['exif'] = exif_bytes
    if icc_profile:
        kwargs['icc_profile'] = icc_profile
    return kwargs
