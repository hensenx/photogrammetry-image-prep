"""
ui/settings_panel.py — Left panel with target count and filter toggles/thresholds.
"""

import tkinter as tk
from tkinter import ttk
from typing import Callable
from analysis import SelectionConfig


class SettingsPanel(ttk.Frame):
    def __init__(self, parent, on_change: Callable | None = None):
        super().__init__(parent, padding=8, relief=tk.GROOVE, borderwidth=1)
        self._on_change = on_change
        self._build()

    def _build(self):
        ttk.Label(self, text="Settings", font=("", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))

        # Target count
        ttk.Label(self, text="Target count:").grid(row=1, column=0, sticky=tk.W)
        self._target = tk.IntVar(value=500)
        ttk.Spinbox(self, from_=1, to=99999, textvariable=self._target, width=8,
                    command=self._notify).grid(row=1, column=1, sticky=tk.EW, padx=(4, 0))

        ttk.Separator(self, orient=tk.HORIZONTAL).grid(row=2, column=0, columnspan=2, sticky=tk.EW, pady=10)

        # Uniform sampling toggle
        self._use_uniform = tk.BooleanVar(value=True)
        ttk.Checkbutton(self, text="Uniform sampling", variable=self._use_uniform,
                        command=self._notify).grid(row=3, column=0, columnspan=2, sticky=tk.W)

        ttk.Separator(self, orient=tk.HORIZONTAL).grid(row=4, column=0, columnspan=2, sticky=tk.EW, pady=10)

        # Sharpness filter
        self._use_sharpness = tk.BooleanVar(value=True)
        ttk.Checkbutton(self, text="Sharpness filter", variable=self._use_sharpness,
                        command=self._on_sharpness_toggle).grid(row=5, column=0, columnspan=2, sticky=tk.W)

        ttk.Label(self, text="  Min score:").grid(row=6, column=0, sticky=tk.W)
        self._sharpness_min = tk.DoubleVar(value=50.0)
        self._spn_sharpness = ttk.Spinbox(self, from_=0, to=10000, increment=10,
                                           textvariable=self._sharpness_min, width=8,
                                           command=self._notify)
        self._spn_sharpness.grid(row=6, column=1, sticky=tk.EW, padx=(4, 0))

        ttk.Separator(self, orient=tk.HORIZONTAL).grid(row=7, column=0, columnspan=2, sticky=tk.EW, pady=10)

        # Difference filter
        self._use_difference = tk.BooleanVar(value=True)
        ttk.Checkbutton(self, text="Difference filter", variable=self._use_difference,
                        command=self._on_diff_toggle).grid(row=8, column=0, columnspan=2, sticky=tk.W)

        ttk.Label(self, text="  Min hash dist:").grid(row=9, column=0, sticky=tk.W)
        self._diff_min = tk.IntVar(value=8)
        self._spn_diff = ttk.Spinbox(self, from_=0, to=64, increment=1,
                                      textvariable=self._diff_min, width=8,
                                      command=self._notify)
        self._spn_diff.grid(row=9, column=1, sticky=tk.EW, padx=(4, 0))

        ttk.Separator(self, orient=tk.HORIZONTAL).grid(row=10, column=0, columnspan=2, sticky=tk.EW, pady=10)

        self._lbl_selected = ttk.Label(self, text="Selected: —", font=("", 9, "italic"), foreground="gray")
        self._lbl_selected.grid(row=11, column=0, columnspan=2, sticky=tk.W)

        self.columnconfigure(1, weight=1)

    # ------------------------------------------------------------------

    def _on_sharpness_toggle(self):
        state = tk.NORMAL if self._use_sharpness.get() else tk.DISABLED
        self._spn_sharpness.config(state=state)
        self._notify()

    def _on_diff_toggle(self):
        state = tk.NORMAL if self._use_difference.get() else tk.DISABLED
        self._spn_diff.config(state=state)
        self._notify()

    def _notify(self):
        if self._on_change:
            self._on_change()

    def get_config(self) -> SelectionConfig:
        return SelectionConfig(
            target_count=self._target.get(),
            use_uniform=self._use_uniform.get(),
            use_sharpness=self._use_sharpness.get(),
            sharpness_min=self._sharpness_min.get(),
            use_difference=self._use_difference.get(),
            difference_min=self._diff_min.get(),
        )

    def set_selected_count(self, count: int | None):
        if count is None:
            self._lbl_selected.config(text="Selected: —", foreground="gray")
        else:
            self._lbl_selected.config(text=f"Selected: {count}", foreground="black")
