"""Folder listing and search data for the dashboard API."""
import os

import humanize

from . import state

# Color palette for pie chart slices
CHART_COLORS = [
    '#FF6384', '#36A2EB', '#FFCE56', '#4BC0C0', '#9966FF',
    '#FF9F40', '#FF6384', '#C9CBCF', '#7BC225', '#E7E9ED',
    '#F7464A', '#46BFBD', '#FDB45C', '#949FB1', '#4D5360',
    '#AC64AD', '#63FF7B', '#FF6347', '#40E0D0', '#EE82EE'
]


def get_folder_data(path, auto_rescan=True, page=1, per_page=100):
    """Get folder contents formatted for the dashboard.

    Args:
        path: Directory path to get data for
        auto_rescan: If True, rescan when navigating outside cached area
        page: 1-based page of the children listing
        per_page: Children per page (capped at 1000)
    """
    if not state._cache or not path:
        return None

    path = os.path.abspath(path)

    if not os.path.isdir(path):
        return None

    scan_root = state._cache.get_scan_root()

    # Check if path is outside the current scan root
    is_outside_cache = False
    if scan_root:
        # Path is outside if it doesn't start with scan_root
        # or if it's a parent of scan_root
        is_outside_cache = not state._is_within(path, scan_root)

    # Uncached paths are scanned in the background; the client polls.
    if auto_rescan and is_outside_cache:
        state._start_background_scan(path)
        return {'status': 'scanning', 'path': path}

    # Get items from cache
    items = state._cache.get_directory(path)

    if items is None:
        # Not in cache - scan this specific path in the background
        if auto_rescan:
            state._start_background_scan(path)
            return {'status': 'scanning', 'path': path}
        return None

    # Calculate totals
    total_size = sum(item[1] for item in items)
    file_count = sum(1 for item in items if not item[2])
    folder_count = sum(1 for item in items if item[2])

    # Build breadcrumbs - show full path from filesystem root
    breadcrumbs = []
    current = path
    while current:
        name = os.path.basename(current)
        if not name:  # Root directory
            name = current
        breadcrumbs.insert(0, {
            'name': name,
            'path': current,
            'in_cache': state._is_within(current, scan_root)
        })
        parent = os.path.dirname(current)
        if parent == current:  # Reached filesystem root
            break
        current = parent

    # Format children
    children = []
    for i, (name, size, is_dir, is_hidden, mtime) in enumerate(items):
        if is_hidden and not state._cache.show_hidden:
            continue

        item_path = os.path.join(path, name)
        percentage = (size / total_size * 100) if total_size > 0 else 0

        children.append({
            'name': name,
            'path': item_path,
            'size': size,
            'size_human': humanize.naturalsize(size),
            'percentage': round(percentage, 1),
            'is_dir': is_dir,
            'is_hidden': is_hidden,
            'mtime': mtime,
            'color': CHART_COLORS[i % len(CHART_COLORS)]
        })

    # Always allow navigating to parent (filesystem allows it)
    parent_path = os.path.dirname(path)
    has_parent = parent_path != path  # Not at filesystem root

    # Paginate the children listing
    total_children = len(children)
    per_page = max(1, min(int(per_page or 100), 1000))
    total_pages = max(1, (total_children + per_page - 1) // per_page)
    page = max(1, min(int(page or 1), total_pages))
    start = (page - 1) * per_page

    return {
        'path': path,
        'name': os.path.basename(path) or path,
        'total_size': total_size,
        'total_size_human': humanize.naturalsize(total_size),
        'parent': parent_path if has_parent else None,
        'scan_root': scan_root,
        'breadcrumbs': breadcrumbs,
        'children': children[start:start + per_page],
        'page': page,
        'per_page': per_page,
        'total_pages': total_pages,
        'total_children': total_children,
        'file_count': file_count,
        'folder_count': folder_count
    }


def search_files(query):
    """Search for files matching the query."""
    if not state._cache or not query:
        return []

    results = state._cache.search_files(query)

    result = []
    for full_path, name, size, is_dir, is_hidden, mtime, rel_path in results[:50]:
        result.append({
            'path': full_path,
            'name': name,
            'size': size,
            'size_human': humanize.naturalsize(size),
            'is_dir': is_dir,
            'relative_path': rel_path
        })

    return result
