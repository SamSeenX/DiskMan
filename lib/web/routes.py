"""HTTP routing methods for DashboardHandler: GET, POST, OPTIONS."""
import json
import os
import secrets
from urllib.parse import urlparse, parse_qs

import humanize

from . import actions, data, state, stats


class RoutesMixin:
    """do_GET / do_POST / do_OPTIONS for the dashboard handler."""

    def do_GET(self):
        """Handle GET requests."""
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        # Handle favicon request (browsers auto-request this)
        if path == '/favicon.ico':
            self.send_response(204)  # No content
            self.end_headers()
            return

        # API endpoints
        if path == '/api/folder':
            folder_path = params.get('path', [state._current_dir or os.path.expanduser('~')])[0]
            payload = data.get_folder_data(folder_path,
                                           page=state._int_param(params, 'page', 1),
                                           per_page=state._int_param(params, 'per_page', 100))
            if payload:
                self.send_json(payload)
            else:
                self.send_error_json("Folder not found", 404)

        elif path == '/api/stats':
            payload = stats.get_stats()
            if payload:
                self.send_json(payload)
            else:
                self.send_error_json("No scan data available", 404)


        elif path == '/api/extensions':
            folder_path = params.get('path', [None])[0]
            payload = stats.get_extensions(folder_path)
            self.send_json(payload)

        elif path == '/api/largest':
            folder_path = params.get('path', [None])[0]
            limit = int(params.get('limit', ['20'])[0])
            payload = stats.get_largest_files(folder_path, limit)
            self.send_json(payload)

        elif path == '/api/duplicates':
            payload = stats.get_duplicates()
            self.send_json(payload)

        elif path == '/api/cache-folders':
            payload = stats.get_cache_folders()
            self.send_json(payload)

        elif path == '/api/search':
            query = params.get('q', [''])[0]
            payload = data.search_files(query)
            self.send_json(payload)

        elif path == '/api/thumbnail':
            # Serve actual image files as thumbnails
            file_path = params.get('path', [''])[0]
            self.serve_thumbnail(file_path)

        elif path == '/api/media':
            # Serve full media files for preview (images and videos)
            file_path = params.get('path', [''])[0]
            self.serve_media(file_path)

        elif path in ('/', '/index.html', '/dashboard.html'):
            # Serve the dashboard with the session token injected
            self.serve_dashboard()

        else:
            # Serve static files
            super().do_GET()

    def do_POST(self):
        """Handle POST requests."""
        parsed = urlparse(self.path)
        path = parsed.path

        # Read request body first: replying before draining it resets the
        # connection on the client mid-write.
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode() if content_length > 0 else '{}'

        token = self.headers.get('X-DiskMan-Token', '')
        if not state._auth_token or not secrets.compare_digest(token, state._auth_token):
            self.send_error_json("Invalid or missing session token", 403)
            return

        try:
            payload = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self.send_error_json("Invalid JSON", 400)
            return

        if path == '/api/rescan':
            target_path = state._contained_path(payload.get('path') or state._current_dir)
            if not target_path:
                self.send_error_json("Path outside the scanned folder", 400)
                return
            success, msg = actions.do_rescan(target_path)
            self.send_json({'success': success, 'message': msg})

        elif path == '/api/open':
            target_path = state._contained_path(payload.get('path'))
            if not target_path:
                self.send_error_json("Path outside the scanned folder", 400)
                return
            success, msg = actions.do_open(target_path)
            self.send_json({'success': success, 'message': msg})

        elif path == '/api/delete':
            target_path = state._contained_path(payload.get('path'))
            if not target_path:
                self.send_error_json("Path outside the scanned folder", 400)
                return
            success, msg = actions.do_delete(target_path)
            self.send_json({'success': success, 'message': msg})

        elif path == '/api/clear-cache':
            target_path = payload.get('path')
            if not state._is_cache_folder(target_path):
                self.send_error_json("Not a known cache folder", 400)
                return
            success, msg, freed = actions.do_clear_cache(target_path)
            self.send_json({
                'success': success,
                'message': msg,
                'freed': freed,
                'freed_human': humanize.naturalsize(freed) if freed else '0 B'
            })

        else:
            self.send_error_json("Not found", 404)

    def do_OPTIONS(self):
        """Handle CORS preflight requests."""
        self.send_response(200)
        origin = self._cors_origin()
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-DiskMan-Token')
        self.end_headers()
