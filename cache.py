"""
cache.py — JSON sidecar cache for per-frame analysis results.

Cache file is stored at <folder>/.imgprep_cache.json.
Each entry is keyed by filename and stores the file's mtime so stale
entries are automatically invalidated when a file changes.
"""

import json
import os
from typing import Any


CACHE_FILENAME = ".imgprep_cache.json"


def _cache_path(folder: str) -> str:
    return os.path.join(folder, CACHE_FILENAME)


def load_cache(folder: str) -> dict[str, Any]:
    path = _cache_path(folder)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(folder: str, data: dict[str, Any]) -> None:
    path = _cache_path(folder)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def get_entry(cache: dict, filepath: str) -> dict | None:
    """Return cached entry if it exists and mtime matches; otherwise None."""
    filename = os.path.basename(filepath)
    entry = cache.get(filename)
    if entry is None:
        return None
    try:
        current_mtime = os.path.getmtime(filepath)
    except OSError:
        return None
    if abs(entry.get("mtime", -1) - current_mtime) > 1.0:
        return None
    return entry


def set_entry(cache: dict, filepath: str, data: dict) -> None:
    """Store an analysis result entry in the cache dict (call save_cache to persist)."""
    filename = os.path.basename(filepath)
    try:
        mtime = os.path.getmtime(filepath)
    except OSError:
        mtime = 0.0
    cache[filename] = {"mtime": mtime, **data}
