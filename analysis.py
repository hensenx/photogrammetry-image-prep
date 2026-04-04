"""
analysis.py — Sharpness scoring, perceptual hash difference, and frame selection logic.

Sharpness: Laplacian variance on the grayscale preview image.
Difference: Perceptual hash (phash) Hamming distance between consecutive frames.
Selection: Uniform windowed sampling with optional sharpness and difference filters.
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Callable

try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    _HAS_CV2 = False

try:
    import imagehash
    from PIL import Image as _PILImage
    _HAS_IMAGEHASH = True
except ImportError:
    _HAS_IMAGEHASH = False


# ---------------------------------------------------------------------------
# Sharpness
# ---------------------------------------------------------------------------

def compute_sharpness(rgb_array: np.ndarray) -> float:
    """Laplacian variance of a grayscale image — higher = sharper."""
    gray = _to_gray(rgb_array)
    if _HAS_CV2:
        import cv2
        lap = cv2.Laplacian(gray, cv2.CV_64F)
        return float(lap.var())
    else:
        # Pure numpy fallback
        kernel = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], dtype=np.float64)
        from scipy.signal import convolve2d
        lap = convolve2d(gray.astype(np.float64), kernel, mode="valid")
        return float(lap.var())


def _to_gray(rgb: np.ndarray) -> np.ndarray:
    return (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.uint8)


# ---------------------------------------------------------------------------
# Perceptual hash difference
# ---------------------------------------------------------------------------

def compute_phash(img) -> object | None:
    """Return perceptual hash. Accepts a PIL Image or RGB numpy array."""
    if not _HAS_IMAGEHASH:
        return None
    if isinstance(img, np.ndarray):
        img = _PILImage.fromarray(img)
    return imagehash.phash(img)


def hash_distance(h1, h2) -> int | None:
    """Hamming distance between two perceptual hashes. None if either is None."""
    if h1 is None or h2 is None:
        return None
    return int(h1 - h2)


# ---------------------------------------------------------------------------
# Frame data
# ---------------------------------------------------------------------------

@dataclass
class FrameInfo:
    index: int           # 0-based position in the sorted file list
    path: str
    sharpness: float = 0.0
    phash: object = field(default=None, repr=False)
    diff_to_prev: int | None = None   # hash distance to previous frame


# ---------------------------------------------------------------------------
# Selection logic
# ---------------------------------------------------------------------------

@dataclass
class SelectionConfig:
    target_count: int = 500
    use_uniform: bool = True
    use_sharpness: bool = True
    sharpness_min: float = 50.0
    use_difference: bool = True
    difference_min: int = 8   # minimum hash distance (lower = more similar)


def select_frames(
    frames: list[FrameInfo],
    config: SelectionConfig,
) -> list[FrameInfo]:
    """
    Select up to config.target_count frames from the list using the configured strategy.

    Strategy:
    1. If uniform sampling is on, divide the sequence into target_count windows.
       Within each window, rank candidates by sharpness (if filter on) and pick
       the best one that also passes the difference filter against the last selected.
    2. If uniform sampling is off, rank all frames by sharpness and pick greedily
       applying the difference filter.
    """
    if not frames:
        return []

    n = len(frames)
    target = min(config.target_count, n)

    if config.use_uniform:
        return _uniform_select(frames, target, config)
    else:
        return _ranked_select(frames, target, config)


def _passes_sharpness(f: FrameInfo, config: SelectionConfig) -> bool:
    if not config.use_sharpness:
        return True
    return f.sharpness >= config.sharpness_min


def _passes_difference(f: FrameInfo, last_selected: FrameInfo | None, config: SelectionConfig) -> bool:
    if not config.use_difference or last_selected is None:
        return True
    dist = hash_distance(f.phash, last_selected.phash)
    if dist is None:
        return True
    return dist >= config.difference_min


def _uniform_select(frames: list[FrameInfo], target: int, config: SelectionConfig) -> list[FrameInfo]:
    n = len(frames)
    window_size = n / target
    selected: list[FrameInfo] = []
    last: FrameInfo | None = None

    for i in range(target):
        start = int(i * window_size)
        end = int((i + 1) * window_size)
        end = min(end, n)
        window = frames[start:end]

        # Filter by sharpness, then sort descending; fall back to all if none pass
        candidates = [f for f in window if _passes_sharpness(f, config)]
        if not candidates:
            candidates = window  # relax sharpness in this window

        # Sort by sharpness descending
        candidates.sort(key=lambda f: f.sharpness, reverse=True)

        # Pick first candidate that passes difference filter
        chosen = None
        for c in candidates:
            if _passes_difference(c, last, config):
                chosen = c
                break
        if chosen is None:
            chosen = candidates[0]  # relax difference filter as fallback

        selected.append(chosen)
        last = chosen

    return selected


def _ranked_select(frames: list[FrameInfo], target: int, config: SelectionConfig) -> list[FrameInfo]:
    # Sort by sharpness desc, apply difference filter greedily
    candidates = sorted(frames, key=lambda f: f.sharpness, reverse=True)
    selected: list[FrameInfo] = []
    last: FrameInfo | None = None

    for f in candidates:
        if not _passes_sharpness(f, config):
            continue
        if not _passes_difference(f, last, config):
            continue
        selected.append(f)
        last = f
        if len(selected) >= target:
            break

    # Return in original sequence order
    selected.sort(key=lambda f: f.index)
    return selected
