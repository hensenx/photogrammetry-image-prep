"""
dng_reader.py — DNG decoding with disk thumbnail cache.

These DNGs have no embedded JPEG preview, so we use rawpy postprocess
(half-size for speed: ~0.13s/frame with 8 parallel threads).

On first decode: saves a JPEG to <folder>/.imgprep_thumbs/<stem>.jpg (at 512px).
On subsequent loads: reads the cached JPEG from disk (~5ms, no rawpy).

Two public helpers:
  get_disk_thumbnail(path)  — disk-only, returns None if not cached (safe for GUI thread)
  decode_and_cache(path)    — full decode + save to disk (used by analyze worker threads)
"""

import os
import sys
import rawpy
import numpy as np
from PIL import Image


CACHE_SUBDIR = ".imgprep_thumbs"
CACHE_SAVE_SIZE = 512   # px — saved at this size; enough for analysis and display


def _disk_cache_path(dng_path: str) -> str:
    stem = os.path.splitext(os.path.basename(dng_path))[0]
    return os.path.join(os.path.dirname(dng_path), CACHE_SUBDIR, stem + ".jpg")


def _cache_is_fresh(dng_path: str, jpg_path: str) -> bool:
    try:
        return os.path.exists(jpg_path) and os.path.getmtime(jpg_path) >= os.path.getmtime(dng_path)
    except OSError:
        return False


def get_disk_thumbnail(dng_path: str, max_size: int = 160) -> Image.Image | None:
    """
    Load thumbnail from disk cache only. Returns None if not cached yet.
    Safe to call from any thread — no rawpy, no DNG file access.
    """
    jpg_path = _disk_cache_path(dng_path)
    if not _cache_is_fresh(dng_path, jpg_path):
        return None
    try:
        img = Image.open(jpg_path)
        img.load()   # force read while file is open
        img = img.convert("RGB")
        img.thumbnail((max_size, max_size), Image.LANCZOS)
        return img
    except Exception:
        return None


def decode_and_cache(dng_path: str, max_size: int = CACHE_SAVE_SIZE) -> Image.Image | None:
    """
    Decode DNG via rawpy (half-size postprocess) and save result to disk cache.
    Returns the decoded image resized to max_size, or None on failure.
    Use from worker threads during analysis.
    """
    jpg_path = _disk_cache_path(dng_path)

    # Return from disk if already fresh
    if _cache_is_fresh(dng_path, jpg_path):
        return get_disk_thumbnail(dng_path, max_size=max_size)

    try:
        with rawpy.imread(dng_path) as raw:
            rgb = raw.postprocess(
                half_size=True,
                use_camera_wb=True,
                no_auto_bright=True,
                output_bps=8,
            )
        img = Image.fromarray(rgb).convert("RGB")
    except Exception as e:
        print(f"[dng_reader] decode failed {os.path.basename(dng_path)}: {e}", file=sys.stderr)
        return None

    # Save to disk cache at CACHE_SAVE_SIZE
    cache_dir = os.path.dirname(jpg_path)
    try:
        os.makedirs(cache_dir, exist_ok=True)
        save_img = img.copy()
        save_img.thumbnail((CACHE_SAVE_SIZE, CACHE_SAVE_SIZE), Image.LANCZOS)
        save_img.save(jpg_path, "JPEG", quality=85, optimize=True)
    except Exception:
        pass

    img.thumbnail((max_size, max_size), Image.LANCZOS)
    return img


# ---------------------------------------------------------------------------
# Compatibility wrappers (used by analysis.py)
# ---------------------------------------------------------------------------

def extract_preview(path: str, max_size: int = 512) -> np.ndarray | None:
    """Return RGB numpy array for analysis scoring. Uses disk cache."""
    img = decode_and_cache(path, max_size=max_size)
    if img is None:
        return None
    return np.array(img)


def extract_thumbnail_pil(path: str, max_size: int = 160) -> Image.Image | None:
    """Return PIL thumbnail for display. Disk-only (no DNG decode)."""
    return get_disk_thumbnail(path, max_size=max_size)
