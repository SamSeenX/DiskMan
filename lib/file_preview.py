"""File/directory details and text previews for the inspector."""
import datetime
import os

from colorama import Fore, Style

from .utils import get_size


def get_item_details(item_path):
    """Get detailed information about a file or directory."""
    try:
        name = os.path.basename(item_path)
        size = get_size(item_path)
        is_dir = os.path.isdir(item_path)
        
        stats = os.stat(item_path)
        created_time = datetime.datetime.fromtimestamp(stats.st_ctime)
        modified_time = datetime.datetime.fromtimestamp(stats.st_mtime)
        accessed_time = datetime.datetime.fromtimestamp(stats.st_atime)
        
        details = {
            'name': name,
            'path': item_path,
            'size': size,
            'is_dir': is_dir,
            'created': created_time,
            'modified': modified_time,
            'accessed': accessed_time
        }
        
        if is_dir:
            try:
                contents = []
                for i, item in enumerate(os.listdir(item_path)):
                    if i >= 20:
                        contents.append("... (more items not shown)")
                        break
                    
                    sub_path = os.path.join(item_path, item)
                    sub_is_dir = os.path.isdir(sub_path)
                    sub_size = get_size(sub_path)
                    
                    contents.append({
                        'name': item,
                        'is_dir': sub_is_dir,
                        'size': sub_size
                    })
                
                details['contents'] = contents
                details['item_count'] = len(os.listdir(item_path))
            except (OSError, PermissionError):
                details['contents'] = ["Error: Unable to access directory contents"]
        
        return details
    except (OSError, PermissionError) as e:
        print(f"{Fore.RED}Error getting item details: {e}{Style.RESET_ALL}")
        return None


def get_file_preview(file_path, max_lines=10):
    """Get preview of text file contents."""
    try:
        # Check if it's likely a text file
        text_extensions = {'.txt', '.md', '.py', '.js', '.json', '.html', '.css', 
                          '.xml', '.yml', '.yaml', '.sh', '.bat', '.log', '.csv',
                          '.ini', '.cfg', '.conf', '.toml'}
        
        ext = os.path.splitext(file_path)[1].lower()
        
        if ext in text_extensions:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = []
                for i, line in enumerate(f):
                    if i >= max_lines:
                        lines.append(f"... ({max_lines} lines shown)")
                        break
                    lines.append(line.rstrip())
                return {'type': 'text', 'content': lines}
        
        # Image files
        image_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.svg'}
        if ext in image_extensions:
            size = os.path.getsize(file_path)
            return {'type': 'image', 'size': size, 'format': ext[1:].upper()}
        
        # Video files
        video_extensions = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v'}
        if ext in video_extensions:
            size = os.path.getsize(file_path)
            return {'type': 'video', 'size': size, 'format': ext[1:].upper()}
        
        # Audio files
        audio_extensions = {'.mp3', '.wav', '.flac', '.aac', '.m4a', '.ogg'}
        if ext in audio_extensions:
            size = os.path.getsize(file_path)
            return {'type': 'audio', 'size': size, 'format': ext[1:].upper()}
        
        return {'type': 'binary', 'size': os.path.getsize(file_path)}
    
    except Exception as e:
        return {'type': 'error', 'message': str(e)}
