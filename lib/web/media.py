"""Media serving methods for DashboardHandler: thumbnails, media, dashboard."""
import os
import shutil

from . import state, thumbs


class MediaMixin:
    """serve_thumbnail / serve_media / serve_dashboard for the dashboard handler."""

    def serve_thumbnail(self, file_path):
        """Serve an image file as a thumbnail."""
        # Image extensions we support
        IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.ico', '.svg'}
        MIME_TYPES = {
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png': 'image/png',
            '.gif': 'image/gif',
            '.webp': 'image/webp',
            '.bmp': 'image/bmp',
            '.ico': 'image/x-icon',
            '.svg': 'image/svg+xml'
        }

        # Security: validate path
        if not file_path or not os.path.isfile(file_path):
            self.send_error(404, "File not found")
            return

        # Check extension
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in IMAGE_EXTENSIONS:
            self.send_error(400, "Not an image file")
            return

        # Serve a cached thumbnail when one can be rendered.
        thumb = thumbs._cached_thumbnail(file_path)
        if thumb is not None:
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'image/jpeg')
                self.send_header('Content-Length', len(thumb))
                self.send_header('Cache-Control', 'max-age=3600')
                self.end_headers()
                self.wfile.write(thumb)
            except BrokenPipeError:
                pass
            return

        # Serve the file (streamed - thumbnails can still be large)
        try:
            self.send_response(200)
            self.send_header('Content-Type', MIME_TYPES.get(ext, 'application/octet-stream'))
            self.send_header('Content-Length', os.path.getsize(file_path))
            self.send_header('Cache-Control', 'max-age=3600')  # Cache for 1 hour
            self.end_headers()
            with open(file_path, 'rb') as f:
                shutil.copyfileobj(f, self.wfile)
        except Exception as e:
            self.send_error(500, str(e))

    def serve_media(self, file_path):
        """Serve image or video files for preview."""
        MEDIA_EXTENSIONS = {
            '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
            '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp',
            '.svg': 'image/svg+xml',
            '.mp4': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime',
            '.m4v': 'video/x-m4v', '.mkv': 'video/x-matroska', '.avi': 'video/x-msvideo'
        }

        if not file_path or not os.path.isfile(file_path):
            self.send_error(404, "File not found")
            return

        ext = os.path.splitext(file_path)[1].lower()
        if ext not in MEDIA_EXTENSIONS:
            self.send_error(400, "Not a media file")
            return

        try:
            file_size = os.path.getsize(file_path)
            mime_type = MEDIA_EXTENSIONS.get(ext, 'application/octet-stream')

            # Handle range requests for video streaming
            range_header = self.headers.get('Range')
            if range_header and ext in ['.mp4', '.webm', '.mov', '.m4v', '.mkv', '.avi']:
                # Parse range header
                range_match = range_header.replace('bytes=', '').split('-')
                start = int(range_match[0]) if range_match[0] else 0
                end = int(range_match[1]) if range_match[1] else file_size - 1
                end = min(end, file_size - 1)  # Clamp to the real file size
                if start > end:
                    self.send_error(416, "Range Not Satisfiable")
                    return

                self.send_response(206)
                self.send_header('Content-Type', mime_type)
                self.send_header('Content-Length', end - start + 1)
                self.send_header('Content-Range', f'bytes {start}-{end}/{file_size}')
                self.send_header('Accept-Ranges', 'bytes')
                self.end_headers()
                with open(file_path, 'rb') as f:
                    f.seek(start)
                    state._stream_range(f, self.wfile, end - start + 1)
            else:
                # Serve full file (streamed - videos can be many GB)
                self.send_response(200)
                self.send_header('Content-Type', mime_type)
                self.send_header('Content-Length', file_size)
                self.send_header('Accept-Ranges', 'bytes')
                self.end_headers()
                with open(file_path, 'rb') as f:
                    shutil.copyfileobj(f, self.wfile)
        except Exception as e:
            self.send_error(500, str(e))

    def serve_dashboard(self):
        """Serve dashboard.html with the session token injected."""
        html_path = os.path.join(self.static_dir, 'dashboard.html')
        try:
            with open(html_path, 'r', encoding='utf-8') as f:
                html = f.read()
        except OSError:
            self.send_error(404)
            return
        html = html.replace('__DISKMAN_TOKEN__', state._auth_token or '')
        body = html.encode('utf-8')
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except BrokenPipeError:
            pass
