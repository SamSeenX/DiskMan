"""File metadata extraction for the inspector panel."""
import os

IMAGE_EXTS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.tiff')


def get_file_metadata(filepath):
    """Extract metadata for various file types (Images, Audio, PDF, Text, Executables, Archives)."""
    meta = {}
    if not filepath or not os.path.isfile(filepath):
        return meta

    ext = os.path.splitext(filepath)[1].lower()

    # Images
    if ext in IMAGE_EXTS:
        from .metadata_image import extract_image_metadata
        extract_image_metadata(filepath, meta)

    # Audio (WAV)
    elif ext == '.wav':
        try:
            import wave
            with wave.open(filepath, 'rb') as w:
                ch = w.getnchannels()
                rate = w.getframerate()
                frames = w.getnframes()
                dur = frames / float(rate)
                meta['Type'] = 'WAV Audio'
                meta['Channels'] = 'Stereo' if ch == 2 else 'Mono' if ch == 1 else str(ch)
                meta['Sample Rate'] = f"{rate / 1000.0:.1f} kHz"
                meta['Duration'] = f"{dur:.2f}s"
        except Exception:
            pass

    # PDF
    elif ext == '.pdf':
        try:
            with open(filepath, 'rb') as f:
                content = f.read(1024)
                f.seek(0, 2)
                file_size = f.tell()
                if file_size > 1024:
                    f.seek(max(0, file_size - 4096))
                    content += f.read()
                text = content.decode('latin-1', errors='ignore')

                import re
                pages_match = re.search(r'/Count\s+(\d+)', text)
                if pages_match:
                    meta['Pages'] = pages_match.group(1)

                title_match = re.search(r'/Title\s*\((.*?)\)', text)
                if title_match:
                    meta['Title'] = title_match.group(1)[:25]
                author_match = re.search(r'/Author\s*\((.*?)\)', text)
                if author_match:
                    meta['Author'] = author_match.group(1)[:25]
        except Exception:
            pass

    # Executables / Binaries
    elif ext in ('.exe', '.dll', '.so', '.dylib', '', '.bin'):
        try:
            with open(filepath, 'rb') as f:
                magic = f.read(4)
                if magic.startswith(b'\x7fELF'):
                    meta['Type'] = 'ELF Binary'
                    elf_class = f.read(1)
                    meta['Arch'] = '64-bit' if elf_class == b'\x02' else '32-bit'
                elif magic.startswith(b'MZ'):
                    meta['Type'] = 'PE Binary'
                elif magic in (b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf'):
                    meta['Type'] = 'Mach-O 64-bit'
                elif magic in (b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xce'):
                    meta['Type'] = 'Mach-O 32-bit'
        except Exception:
            pass

    # Archives
    elif ext in ('.zip', '.tar', '.gz', '.tgz'):
        try:
            import zipfile
            import tarfile
            if zipfile.is_zipfile(filepath):
                with zipfile.ZipFile(filepath) as z:
                    meta['Type'] = 'ZIP Archive'
                    meta['Files'] = str(len(z.namelist()))
            elif tarfile.is_tarfile(filepath):
                with tarfile.open(filepath) as t:
                    meta['Type'] = 'TAR Archive'
                    meta['Files'] = str(len(t.getnames()))
        except Exception:
            pass

    # Code / Text files
    elif ext in ('.txt', '.py', '.js', '.ts', '.html', '.css', '.json', '.yaml', '.yml', '.md', '.csv', '.xml', '.sh', '.bat'):
        try:
            with open(filepath, 'r', errors='ignore') as f:
                lines = f.readlines()
                meta['Lines'] = str(len(lines))
                meta['Chars'] = str(sum(len(l) for l in lines))
        except Exception:
            pass

    return meta
