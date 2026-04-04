"""
main.py — Entry point for the Photogrammetry Image Prep Tool.
"""

import tkinter as tk
from app import App


def main():
    root = tk.Tk()
    root.resizable(True, True)

    try:
        root.iconbitmap(default="")  # suppress any missing-icon warnings
    except Exception:
        pass

    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
