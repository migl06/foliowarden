"""A copy of what the interface keeps in the browser (localStorage). The browser binds that to one address, so without the
copy a new name or another browser would start with an empty view. See frontend/src/storage.js."""
import json
import os
import re

import paths

KEY = re.compile(r"(depot\.|depotlive_)[\w.:-]{1,120}")
MAX_KEYS, MAX_VALUE = 1000, 100_000


def pending():
    """Is there data but no copy yet? Then what the browser has under localhost has not been taken over."""
    return os.path.exists(paths.db_path()) and not os.path.exists(paths.browser_store_path())


def load():
    try:
        with open(paths.browser_store_path(), encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if KEY.fullmatch(k) and isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def merge(changes):
    """{key: text} is stored, {key: None} removes it; anything else is ignored."""
    data = load()
    for key, value in changes.items():
        if not KEY.fullmatch(key):
            continue
        if value is None:
            data.pop(key, None)
        elif isinstance(value, str) and len(value) <= MAX_VALUE and (key in data or len(data) < MAX_KEYS):
            data[key] = value
    paths.write_private(paths.browser_store_path(), json.dumps(data, ensure_ascii=False))
