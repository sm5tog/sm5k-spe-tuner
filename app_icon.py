"""app_icon.py - programmets ikon. Ett ansvar: ge fönstren och aktivitetsfältet SPE-tunerns egen ikon."""
import ctypes
import sys
import tkinter as tk
from pathlib import Path

ICON_FILE = Path(__file__).resolve().parent / "spe_tuner.ico"
APP_ID = "SM5K.SPETuner"


def set_app_icon(root):
    """Utan eget app-id samlar Windows fönstren under pythonw och visar Pythons ikon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass
    try:
        root.iconbitmap(default=str(ICON_FILE))
    except tk.TclError:
        pass
