"""
ui/preview_grid.py — Scrollable thumbnail grid showing frames.

Supports two modes:
  - populate_async(): progressively build the grid in batches (used on folder open),
    then load thumbnails in a background thread.
  - populate(): synchronous repopulate (used after Select when thumbs are cached).
Each cell shows a thumbnail, frame number, and sharpness score (if available).
Clicking a thumbnail opens a larger preview popup.
"""

import threading
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from typing import Callable
from analysis import FrameInfo


THUMB_SIZE = 140
CELL_PAD = 6
COLS = 6
BATCH_SIZE = 60   # cells created per event-loop tick during async populate


class PreviewGrid(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self._photo_refs: list = []
        self._cell_img_labels: list[tk.Label] = []
        self._cell_info_labels: list[tk.Label] = []
        self._after_id = None           # pending after() for batch cell creation
        self._clear_flag = False        # set by clear() to abort in-progress batch creation
        self._thumb_stop = threading.Event()
        self._placeholder: ImageTk.PhotoImage | None = None
        self._build()

    def _build(self):
        self._canvas = tk.Canvas(self, bg="#1e1e1e", highlightthickness=0)
        self._vscroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._vscroll.set)

        self._vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._inner = tk.Frame(self._canvas, bg="#1e1e1e")
        self._window_id = self._canvas.create_window((0, 0), window=self._inner, anchor=tk.NW)

        self._inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._canvas.bind("<MouseWheel>", self._on_mousewheel)
        self._inner.bind("<MouseWheel>", self._on_mousewheel)

    def _on_inner_configure(self, _event):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self._canvas.itemconfig(self._window_id, width=event.width)

    def _on_mousewheel(self, event):
        self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def stop_loading(self):
        """Stop the thumbnail background loading thread only.
        Does NOT abort cell creation — existing cells stay intact."""
        self._thumb_stop.set()

    def clear(self):
        """Stop everything and remove all cells."""
        self._clear_flag = True# aborts any in-progress _create_batch
        self._thumb_stop.set()
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None
        for widget in self._inner.winfo_children():
            widget.destroy()
        self._photo_refs.clear()
        self._cell_img_labels.clear()
        self._cell_info_labels.clear()
        self._thumb_stop = threading.Event()
        self._clear_flag = False

    def populate_async(
        self,
        frames: list[FrameInfo],
        thumb_loader: Callable[[str], Image.Image | None],
        cols: int = COLS,
        on_progress: Callable[[int, int], None] | None = None,
    ):
        """
        Progressively populate the grid for `frames`.
        - Creates placeholder cells in batches (non-blocking).
        - Loads actual thumbnails in a background thread.
        on_progress(loaded, total) called after each thumbnail is loaded.
        """
        self.clear()
        if not frames:
            return

        self._placeholder = self._make_placeholder_photo()
        self._frames_ref = frames   # keep reference
        self._cols = cols
        self._thumb_loader = thumb_loader
        self._on_progress = on_progress

        # Pre-allocate label lists
        n = len(frames)
        self._cell_img_labels = [None] * n
        self._cell_info_labels = [None] * n
        self._photo_refs = [None] * n

        self._create_batch(0, frames, cols)

    def populate(
        self,
        frames: list[FrameInfo],
        thumb_loader: Callable[[str], Image.Image | None],
        cols: int = COLS,
        cell_color: str = "#1e1e1e",
    ):
        """
        Synchronous repopulate — used after Select when thumbs are already cached.
        Builds all cells at once, loads thumbnails in background.
        """
        self.clear()
        if not frames:
            return

        self._placeholder = self._make_placeholder_photo()
        n = len(frames)
        self._cell_img_labels = [None] * n
        self._cell_info_labels = [None] * n
        self._photo_refs = [None] * n
        self._thumb_loader = thumb_loader
        self._on_progress = None

        for idx, frame in enumerate(frames):
            self._create_cell(idx, frame, cols, cell_color=cell_color)

        self._canvas.yview_moveto(0)
        self._start_thumb_loading(frames)

    def update_cell_image(self, idx: int, photo: ImageTk.PhotoImage, info_text: str | None = None):
        """Swap in a real thumbnail for the cell at `idx`."""
        if idx >= len(self._cell_img_labels):
            return
        lbl = self._cell_img_labels[idx]
        if lbl is None:
            return
        if lbl.winfo_exists():
            lbl.config(image=photo)
            self._photo_refs[idx] = photo
        if info_text is not None:
            info_lbl = self._cell_info_labels[idx]
            if info_lbl and info_lbl.winfo_exists():
                info_lbl.config(text=info_text)

    # ------------------------------------------------------------------
    # Batch cell creation (async via after())
    # ------------------------------------------------------------------

    def _create_batch(self, start: int, frames: list[FrameInfo], cols: int):
        if self._clear_flag:   # grid was cleared — stop creating cells
            return
        end = min(start + BATCH_SIZE, len(frames))
        for idx in range(start, end):
            self._create_cell(idx, frames[idx], cols)

        if end < len(frames):
            self._after_id = self.after(1, self._create_batch, end, frames, cols)
        else:
            self._after_id = None
            self._canvas.yview_moveto(0)
            self._start_thumb_loading(frames)

    def _create_cell(self, idx: int, frame: FrameInfo, cols: int, cell_color: str = "#1e1e1e"):
        row, col = divmod(idx, cols)
        cell = tk.Frame(self._inner, bg=cell_color, padx=CELL_PAD, pady=CELL_PAD)
        cell.grid(row=row, column=col, sticky=tk.NSEW)

        lbl_img = tk.Label(cell, image=self._placeholder, bg=cell_color, cursor="hand2")
        lbl_img.pack()
        lbl_img.bind("<Button-1>", lambda e, p=frame.path: self._open_popup(p))

        sharpness_str = f"  ★{frame.sharpness:.0f}" if frame.sharpness else ""
        info_text = f"#{frame.index + 1}{sharpness_str}"
        lbl_info = tk.Label(cell, text=info_text, bg=cell_color, fg="#cccccc", font=("Courier", 7))
        lbl_info.pack()

        self._cell_img_labels[idx] = lbl_img
        self._cell_info_labels[idx] = lbl_info

    # ------------------------------------------------------------------
    # Background thumbnail loading
    # ------------------------------------------------------------------

    def _start_thumb_loading(self, frames: list[FrameInfo]):
        stop = self._thumb_stop
        t = threading.Thread(target=self._load_thumbs, args=(frames, stop), daemon=True)
        t.start()

    def _load_thumbs(self, frames: list[FrameInfo], stop: threading.Event):
        total = len(frames)
        for idx, frame in enumerate(frames):
            if stop.is_set():
                return
            img = self._thumb_loader(frame.path)
            if img is not None:
                img_copy = img.copy()
                img_copy.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
                sharpness_str = f"  ★{frame.sharpness:.0f}" if frame.sharpness else ""
                info_text = f"#{frame.index + 1}{sharpness_str}"
                # ImageTk.PhotoImage MUST be created on the main thread — schedule it via after()
                self.after(0, self._apply_thumb, idx, img_copy, info_text)
            if self._on_progress and (idx % 10 == 0 or idx == total - 1):
                self.after(0, self._on_progress, idx + 1, total)

    def _apply_thumb(self, idx: int, img: Image.Image, info_text: str):
        """Create PhotoImage and update cell — runs on the main thread."""
        photo = ImageTk.PhotoImage(img)
        self.update_cell_image(idx, photo, info_text)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _make_placeholder_photo(self) -> ImageTk.PhotoImage:
        img = Image.new("RGB", (THUMB_SIZE, THUMB_SIZE), color=(45, 45, 45))
        photo = ImageTk.PhotoImage(img)
        return photo

    def _open_popup(self, path: str):
        # Load image fresh for popup (may already be cached by app)
        try:
            from dng_reader import extract_thumbnail_pil
            img = extract_thumbnail_pil(path, max_size=900)
        except Exception:
            img = None

        win = tk.Toplevel()
        win.title(path)
        if img is None:
            ttk.Label(win, text="Preview unavailable").pack(padx=20, pady=20)
            return
        large = img.copy()
        large.thumbnail((900, 700), Image.LANCZOS)
        photo = ImageTk.PhotoImage(large)
        lbl = tk.Label(win, image=photo)
        lbl.image = photo
        lbl.pack()
        ttk.Label(win, text=path, foreground="gray", font=("", 8)).pack(pady=(0, 4))
