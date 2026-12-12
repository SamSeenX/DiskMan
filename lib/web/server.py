"""Dashboard server entry point."""
import os
import secrets
import threading
import webbrowser
from http.server import ThreadingHTTPServer

from . import state
from .handler import DashboardHandler


def start_dashboard(cache, current_dir=None, port=5001, open_browser=True):
    """Start the web dashboard server.

    Args:
        cache: The DirectoryCache instance
        current_dir: Current directory to show initially
        port: Port to run the server on
        open_browser: Whether to open browser automatically
    """
    state._cache = cache
    state._current_dir = current_dir or cache.get_scan_root() or os.path.expanduser('~')
    state._auth_token = secrets.token_hex(16)

    server = ThreadingHTTPServer(('localhost', port), DashboardHandler)

    if open_browser:
        # Open browser after a short delay
        def open_delayed():
            import time
            time.sleep(0.5)
            webbrowser.open(f'http://localhost:{port}')

        threading.Thread(target=open_delayed, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
