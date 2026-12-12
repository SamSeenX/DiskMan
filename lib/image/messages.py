"""Funny scan-progress messages shown while a folder is being scanned."""
import time


SCANNING_MESSAGES = [
    (0, "Starting up... 🚀"),
    (1, "Counting your files... 🧛"),
    (2, "Still working... 😊"),
    (3, "This folder is bigger than expected..."),
    (4, "Wow, you really have a lot of stuff..."),
    (5, "Did you ever delete anything? 🤔"),
    (7, "I've seen smaller hard disks..."),
    (10, "Making coffee while we wait... ☕"),
    (15, "Maybe time for a snack break? 🍕"),
    (20, "I'm not stuck, it's just... you have too many files! 😅"),
    (30, "Still going... you might want to sit down 🪑"),
    (40, "This is taking forever. Literally. ⏳"),
    (50, "I'm starting to question my life choices... 🤷"),
    (60, "We're still friends, right? 🥺")
]


def get_funny_loading_message(start_time):
    if start_time is None:
        return ""
    elapsed = int(time.time() - start_time)
    message = SCANNING_MESSAGES[0][1]
    for t, msg in SCANNING_MESSAGES:
        if elapsed >= t:
            message = msg
    return message
