import os
import time


def replace_file(source, destination):
    for attempt in range(6):
        try:
            os.replace(source, destination)
            return
        except PermissionError as exc:


            if getattr(exc, 'winerror', None) not in (5, 32, 33) or attempt == 5:
                raise
            time.sleep(0.05 * 2 ** attempt)
