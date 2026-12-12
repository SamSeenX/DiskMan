"""DashboardHandler: the HTTP request handler class."""
import gzip
import json
import os
from http.server import SimpleHTTPRequestHandler
from urllib.parse import urlparse

from .media import MediaMixin
from .routes import RoutesMixin


class DashboardHandler(RoutesMixin, MediaMixin, SimpleHTTPRequestHandler):
    """HTTP request handler for the dashboard."""

    def __init__(self, *args, **kwargs):
        # Set the directory to serve static files from (lib/static)
        self.static_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static')
        super().__init__(*args, directory=self.static_dir, **kwargs)

    def log_message(self, format, *args):
        """Suppress default logging."""
        pass

    def _cors_origin(self):
        """The request Origin if it is a localhost page, else None."""
        origin = self.headers.get('Origin')
        if not origin:
            return None
        parsed = urlparse(origin)
        if parsed.scheme == 'http' and parsed.hostname in ('localhost', '127.0.0.1'):
            return origin
        return None

    def send_json(self, data, status=200):
        """Send a JSON response (gzip-compressed when the client accepts it)."""
        payload = json.dumps(data).encode()
        use_gzip = 'gzip' in self.headers.get('Accept-Encoding', '')
        if use_gzip:
            payload = gzip.compress(payload)
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            origin = self._cors_origin()
            if origin:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Vary', 'Origin')
            if use_gzip:
                self.send_header('Content-Encoding', 'gzip')
                self.send_header('Vary', 'Accept-Encoding')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except BrokenPipeError:
            pass  # Client disconnected, ignore

    def send_error_json(self, message, status=400):
        """Send an error JSON response."""
        self.send_json({'error': message}, status)
