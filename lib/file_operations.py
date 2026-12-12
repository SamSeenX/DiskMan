#!/usr/bin/env python3
"""
File operations for DiskMan V3.
"""
import os
import shutil
import datetime
import sys
from .utils import get_size, is_hidden, start_spinner, stop_spinner
from .cache import get_cache
from .file_preview import get_file_preview, get_item_details  # noqa: F401
from .trash import TRASH_AVAILABLE, delete_item  # noqa: F401
from colorama import Fore, Style

# Try to import send2trash for safe deletion


def list_directory_cached(directory, force_rescan=False):
    """List directory contents using cache when possible."""
    cache = get_cache()
    abs_dir = os.path.abspath(directory)
    
    if not force_rescan and cache.is_in_scope(abs_dir):
        cached_items = cache.get_directory(abs_dir)
        if cached_items is not None:
            return cached_items, True
    
    items = cache.scan_directory_tree(abs_dir)
    return items, False




def copy_item(source_path, dest_path):
    """Copy a file or directory to destination."""
    try:
        name = os.path.basename(source_path)
        
        if os.path.isdir(dest_path):
            dest_path = os.path.join(dest_path, name)
        
        if os.path.isdir(source_path):
            start_spinner(f"Copying directory: {name}...")
            shutil.copytree(source_path, dest_path)
        else:
            start_spinner(f"Copying file: {name}...")
            shutil.copy2(source_path, dest_path)  # Preserves metadata
        
        stop_spinner()
        return True, dest_path
    except Exception as e:
        stop_spinner()
        return False, str(e)


def move_item(source_path, dest_path):
    """Move a file or directory to destination."""
    try:
        name = os.path.basename(source_path)
        
        if os.path.isdir(dest_path):
            dest_path = os.path.join(dest_path, name)
        
        start_spinner(f"Moving: {name}...")
        shutil.move(source_path, dest_path)
        stop_spinner()
        return True, dest_path
    except Exception as e:
        stop_spinner()
        return False, str(e)






def invalidate_cache():
    """Invalidate the directory cache."""
    get_cache().invalidate()


def remove_from_cache(item_path):
    """Remove an item from cache."""
    get_cache().remove_item(item_path)


def get_cache_scan_root():
    """Get the current cache scan root."""
    return get_cache().get_scan_root()


def parse_selection(selection_str, max_items):
    """Parse selection string like '1,3,5' or '1-5' or '1-3,7,9' into indices."""
    indices = set()
    
    parts = selection_str.replace(' ', '').split(',')
    
    for part in parts:
        if '-' in part:
            try:
                start, end = part.split('-')
                start = int(start) - 1  # Convert to 0-indexed
                end = int(end) - 1
                for i in range(start, end + 1):
                    if 0 <= i < max_items:
                        indices.add(i)
            except ValueError:
                pass
        else:
            try:
                idx = int(part) - 1  # Convert to 0-indexed
                if 0 <= idx < max_items:
                    indices.add(idx)
            except ValueError:
                pass
    
    return sorted(list(indices))


def export_report(directory, items, output_path=None):
    """Export directory analysis to CSV."""
    import csv
    from datetime import datetime
    
    if output_path is None:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = os.path.join(os.path.expanduser('~'), f'diskman_report_{timestamp}.csv')
    
    try:
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['Name', 'Size (bytes)', 'Size (human)', 'Type', 'Hidden', 'Path'])
            
            for name, size, is_dir, is_hid, mtime in items:
                import humanize
                item_path = os.path.join(directory, name)
                writer.writerow([
                    name,
                    size,
                    humanize.naturalsize(size),
                    'Directory' if is_dir else 'File',
                    'Yes' if is_hid else 'No',
                    item_path
                ])
        
        return True, output_path
    except Exception as e:
        return False, str(e)
