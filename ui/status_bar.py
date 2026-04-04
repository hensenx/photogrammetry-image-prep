"""
ui/status_bar.py — Bottom status bar with a progress bar and status text.
"""

import tkinter as tk
from tkinter import ttk


class StatusBar(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=(4, 2))
        self._build()

    def _build(self):
        self._progress = ttk.Progressbar(self, orient=tk.HORIZONTAL, length=200, mode="determinate")
        self._progress.pack(side=tk.LEFT, padx=(0, 8))

        self._lbl = ttk.Label(self, text="Ready", anchor=tk.W)
        self._lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def set_status(self, text: str):
        self._lbl.config(text=text)

    def set_progress(self, value: float, maximum: float = 100.0):
        """value and maximum are arbitrary; bar shows value/maximum * 100%."""
        self._progress.config(maximum=maximum, value=value)

    def reset(self):
        self._progress.config(value=0)
        self._lbl.config(text="Ready")
