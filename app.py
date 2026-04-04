"""
app.py — Main application controller. Wires all UI components and runs analysis
in a background thread to keep the GUI responsive.
"""

import os
import threading
import shutil
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from concurrent.futures import ThreadPoolExecutor, as_completed
from PIL import Image

from ui.toolbar import Toolbar
from ui.settings_panel import SettingsPanel
from ui.preview_grid import PreviewGrid
from ui.status_bar import StatusBar
from analysis import FrameInfo, select_frames, compute_sharpness, compute_phash, hash_distance
from dng_reader import decode_and_cache, get_disk_thumbnail, _disk_cache_path, _cache_is_fresh
import cache as cache_mod

ANALYZE_WORKERS = 8   # parallel DNG decode threads


class App(tk.Frame):
    def __init__(self, master: tk.Tk):
        super().__init__(master)
        self.master = master
        master.title("Photogrammetry Image Prep")
        master.geometry("1300x800")
        master.minsize(900, 600)

        self._folder: str | None = None
        self._all_files: list[str] = []
        self._frames: list[FrameInfo] = []
        self._selected: list[FrameInfo] = []
        self._cache: dict = {}
        self._thumb_cache: dict[str, Image.Image | None] = {}

        self._analysis_running = False
        self._analysis_stop = threading.Event()
        self._select_debounce_id = None

        self._build_ui()
        self.pack(fill=tk.BOTH, expand=True)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        self._toolbar = Toolbar(
            self,
            on_open=self._on_open,
            on_analyze=self._on_analyze,
            on_stop=self._on_stop_analyze,
            on_select=self._on_select,
            on_export=self._on_export,
        )
        self._toolbar.pack(side=tk.TOP, fill=tk.X)

        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X)

        content = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        content.pack(fill=tk.BOTH, expand=True)

        self._settings = SettingsPanel(content, on_change=self._on_settings_change)
        content.add(self._settings, weight=0)

        self._preview = PreviewGrid(content)
        content.add(self._preview, weight=1)

        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X)

        self._status = StatusBar(self)
        self._status.pack(side=tk.BOTTOM, fill=tk.X)

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_open(self):
        folder = filedialog.askdirectory(title="Select DNG folder")
        if not folder:
            return
        self._folder = folder
        self._all_files = self._scan_dngs(folder)
        count = len(self._all_files)

        if count == 0:
            messagebox.showwarning("No DNGs found", f"No .dng files found in:\n{folder}")
            return

        self._frames = []
        self._selected = []
        self._cache = cache_mod.load_cache(folder)
        self._thumb_cache.clear()
        self._settings.set_selected_count(None)

        folder_short = os.path.basename(folder)
        self._toolbar.set_folder_label(f"{folder_short}  ({count} DNGs)")

        # Count how many disk-cached thumbnails already exist
        cached = sum(1 for p in self._all_files if _cache_is_fresh(p, _disk_cache_path(p)))
        bare_frames = [FrameInfo(index=i, path=p) for i, p in enumerate(self._all_files)]

        if cached > 0:
            # Load available thumbnails from disk (fast — no DNG decode)
            self._status.set_status(f"Loading {cached}/{count} cached thumbnails…")
            self._status.set_progress(0, count)
            self._preview.populate_async(
                bare_frames,
                thumb_loader=lambda p: get_disk_thumbnail(p, max_size=160),
                on_progress=self._on_thumb_progress,
            )
        else:
            # No cache yet — show placeholders, prompt to analyze
            self._preview.populate_async(bare_frames, thumb_loader=lambda p: None)
            self._status.set_status(
                f"{count} DNGs loaded. Click Analyze to decode frames and generate thumbnails."
            )
            self._status.set_progress(0, 1)

        # If analysis scores are cached, reload them
        if self._cache:
            self._load_frames_from_cache(bare_frames)

        self._toolbar.set_state(
            analyze=True,
            select=bool(self._frames),
            export=False,
        )

    def _load_frames_from_cache(self, bare_frames: list[FrameInfo]):
        """Reconstruct FrameInfo list from JSON cache (no DNG decode needed)."""
        import imagehash
        frames = []
        prev_hash = None
        for fi in bare_frames:
            entry = cache_mod.get_entry(self._cache, fi.path)
            if entry is None:
                break   # partial cache — stop here
            sharpness = entry.get("sharpness", 0.0)
            phash_str = entry.get("phash")
            phash_val = None
            if phash_str:
                try:
                    phash_val = imagehash.hex_to_hash(phash_str)
                except Exception:
                    pass
            diff = hash_distance(phash_val, prev_hash) if prev_hash is not None else None
            frames.append(FrameInfo(
                index=fi.index, path=fi.path,
                sharpness=sharpness, phash=phash_val, diff_to_prev=diff,
            ))
            prev_hash = phash_val
        if len(frames) == len(bare_frames):
            self._frames = frames

    def _on_thumb_progress(self, loaded: int, total: int):
        self._status.set_status(f"Loading thumbnails… {loaded}/{total}")
        self._status.set_progress(loaded, total)
        if loaded >= total:
            self._status.set_status(f"{total} frames ready. Click Analyze to score frames.")

    def _on_analyze(self):
        if not self._folder or self._analysis_running:
            return
        self._analysis_stop.clear()
        self._analysis_running = True
        self._toolbar.set_analyzing(True)
        self._toolbar.set_state(select=False, export=False)
        self._status.set_status("Starting analysis…")
        t = threading.Thread(target=self._analyze_worker, daemon=True)
        t.start()

    def _on_stop_analyze(self):
        if self._analysis_running:
            self._analysis_stop.set()
            self._status.set_status("Stopping analysis…")

    def _analyze_worker(self):
        import imagehash
        import numpy as np

        files = self._all_files
        total = len(files)
        results: dict[int, tuple] = {}   # index → (sharpness, phash_val, thumb_pil)
        done_count = 0
        lock = threading.Lock()

        def process_one(i: int, path: str):
            try:
                if self._analysis_stop.is_set():
                    return
                entry = cache_mod.get_entry(self._cache, path)
                if entry and _cache_is_fresh(path, _disk_cache_path(path)):
                    sharpness = entry.get("sharpness", 0.0)
                    phash_str = entry.get("phash")
                    phash_val = None
                    if phash_str:
                        try:
                            phash_val = imagehash.hex_to_hash(phash_str)
                        except Exception:
                            pass
                    thumb_pil = get_disk_thumbnail(path, max_size=160)
                else:
                    img = decode_and_cache(path, max_size=512)
                    if img is not None:
                        rgb = np.array(img)
                        sharpness = compute_sharpness(rgb)
                        phash_val = compute_phash(img)
                    else:
                        sharpness = 0.0
                        phash_val = None
                    with lock:
                        cache_mod.set_entry(self._cache, path, {
                            "sharpness": sharpness,
                            "phash": str(phash_val) if phash_val is not None else None,
                        })
                    thumb_pil = get_disk_thumbnail(path, max_size=160)

                nonlocal done_count
                with lock:
                    results[i] = (sharpness, phash_val, thumb_pil)
                    done_count += 1
                    count_snapshot = done_count

                # Update thumbnail and progress on main thread
                self.after(0, self._analysis_frame_done, i, thumb_pil, count_snapshot, total)
            except Exception as exc:
                import traceback
                print(f"[analyze] ERROR frame {i} ({os.path.basename(path)}): {exc}", flush=True)
                traceback.print_exc()

        with ThreadPoolExecutor(max_workers=ANALYZE_WORKERS) as executor:
            futures = [executor.submit(process_one, i, p) for i, p in enumerate(files)]
            # Wait for all (stop event handled inside process_one)
            for f in as_completed(futures):
                if self._analysis_stop.is_set():
                    break

        # Build ordered FrameInfo list with diff_to_prev
        frames = []
        prev_hash = None
        for i, path in enumerate(files):
            if i not in results:
                break
            sharpness, phash_val, _ = results[i]
            diff = hash_distance(phash_val, prev_hash) if prev_hash is not None else None
            frames.append(FrameInfo(index=i, path=path, sharpness=sharpness,
                                    phash=phash_val, diff_to_prev=diff))
            prev_hash = phash_val

        cache_mod.save_cache(self._folder, self._cache)
        self._frames = frames
        stopped = self._analysis_stop.is_set()
        self.after(0, self._analysis_done, stopped, len(frames), total)

    def _analysis_frame_done(self, idx: int, thumb_pil, done: int, total: int):
        """Called on main thread after each frame completes analysis."""
        # Don't try to update individual cells — they may not exist yet (batch creation race).
        # Grid will be refreshed from disk cache when analysis is fully done.
        self._status.set_status(f"Analyzing frame {done}/{total}…")
        self._status.set_progress(done, total)

    def _analysis_done(self, stopped: bool, scored: int, total: int):
        self._analysis_running = False
        self._toolbar.set_analyzing(False)
        # Refresh the full grid from the now-complete disk thumbnail cache
        if self._frames:
            self._preview.populate_async(
                self._frames,
                thumb_loader=self._get_thumbnail,
                on_progress=self._on_thumb_progress,
            )
        if stopped:
            self._status.set_status(
                f"Analysis stopped — {scored}/{total} frames scored. Loading thumbnails…"
            )
            self._toolbar.set_state(analyze=True, select=bool(self._frames), export=False)
        else:
            self._toolbar.set_state(analyze=True, select=True, export=False)
            self._status.set_status(f"Analysis complete — {scored} frames scored. Loading thumbnails…")

    def _on_select(self):
        if not self._frames:
            return
        config = self._settings.get_config()
        self._selected = select_frames(self._frames, config)
        self._settings.set_selected_count(len(self._selected))
        self._toolbar.set_state(analyze=True, select=True, export=bool(self._selected))
        self._status.set_status(f"Selected {len(self._selected)} frames. Loading thumbnails…")

        self._preview.populate(
            self._selected,
            thumb_loader=self._get_thumbnail,
            cell_color="#0f2e0f",   # dark green background for selected frames
        )
        self._status.set_status(f"Showing {len(self._selected)} selected frames.")

    def _on_settings_change(self):
        """Debounced auto-select: fires 300 ms after the last slider/toggle change."""
        if not self._frames:
            return
        if self._select_debounce_id is not None:
            self.after_cancel(self._select_debounce_id)
        self._select_debounce_id = self.after(300, self._on_select)

    def _get_thumbnail(self, path: str) -> Image.Image | None:
        """Disk-only thumbnail load — never decodes DNGs (that's Analyze's job)."""
        if path not in self._thumb_cache:
            self._thumb_cache[path] = get_disk_thumbnail(path, max_size=160)
        return self._thumb_cache[path]

    def _on_export(self):
        if not self._selected:
            return
        out_folder = filedialog.askdirectory(title="Choose output folder")
        if not out_folder:
            return

        total = len(self._selected)
        self._toolbar.set_state(analyze=False, select=False, export=False)
        self._status.set_progress(0, total)

        def _copy_worker():
            for i, frame in enumerate(self._selected):
                dest = os.path.join(out_folder, os.path.basename(frame.path))
                try:
                    shutil.copy2(frame.path, dest)
                except Exception as e:
                    self.after(0, messagebox.showerror, "Export error", str(e))
                    break
                if i % 5 == 0 or i == total - 1:
                    self.after(0, self._status.set_progress, i + 1, total)
                    self.after(0, self._status.set_status, f"Exporting {i+1}/{total}…")
            self.after(0, self._export_done, out_folder, total)

        threading.Thread(target=_copy_worker, daemon=True).start()

    def _export_done(self, out_folder: str, count: int):
        self._toolbar.set_state(analyze=True, select=True, export=True)
        self._status.set_status(f"Exported {count} DNGs to: {out_folder}")
        messagebox.showinfo("Export complete", f"Copied {count} files to:\n{out_folder}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _scan_dngs(folder: str) -> list[str]:
        files = [
            os.path.join(folder, f)
            for f in os.listdir(folder)
            if f.lower().endswith(".dng")
        ]
        files.sort(key=lambda p: os.path.basename(p).lower())
        return files
