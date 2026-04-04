"""
ui/toolbar.py — Top toolbar with Open Folder, Analyze/Stop, Select, and Export buttons.
"""

import tkinter as tk
from tkinter import ttk
from typing import Callable


class Toolbar(ttk.Frame):
    def __init__(
        self,
        parent,
        on_open: Callable,
        on_analyze: Callable,
        on_stop: Callable,
        on_select: Callable,
        on_export: Callable,
    ):
        super().__init__(parent, padding=4)
        self._on_analyze = on_analyze
        self._on_stop = on_stop
        self._analyzing = False
        self._build(on_open, on_select, on_export)

    def _build(self, on_open, on_select, on_export):
        self.btn_open = ttk.Button(self, text="📂  Open Folder", command=on_open)
        self.btn_open.pack(side=tk.LEFT, padx=(0, 4))

        # Analyze and Stop share the same button slot
        self.btn_analyze = ttk.Button(self, text="🔍  Analyze", command=self._on_analyze, state=tk.DISABLED)
        self.btn_analyze.pack(side=tk.LEFT, padx=4)

        self.btn_select = ttk.Button(self, text="✅  Select", command=on_select, state=tk.DISABLED)
        self.btn_select.pack(side=tk.LEFT, padx=4)

        self.btn_export = ttk.Button(self, text="💾  Export", command=on_export, state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=4)

        self.lbl_folder = ttk.Label(self, text="No folder loaded", foreground="gray")
        self.lbl_folder.pack(side=tk.LEFT, padx=16)

    def set_folder_label(self, text: str):
        self.lbl_folder.config(text=text, foreground="black")

    def set_analyzing(self, analyzing: bool):
        """Switch the Analyze button between Analyze and Stop modes."""
        self._analyzing = analyzing
        if analyzing:
            self.btn_analyze.config(text="⏹  Stop", command=self._on_stop, state=tk.NORMAL)
            self.btn_open.config(state=tk.DISABLED)
        else:
            self.btn_analyze.config(text="🔍  Analyze", command=self._on_analyze)
            self.btn_open.config(state=tk.NORMAL)

    def set_state(self, *, analyze=False, select=False, export=False):
        if not self._analyzing:
            self.btn_analyze.config(state=tk.NORMAL if analyze else tk.DISABLED)
        self.btn_select.config(state=tk.NORMAL if select else tk.DISABLED)
        self.btn_export.config(state=tk.NORMAL if export else tk.DISABLED)
