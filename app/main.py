from __future__ import annotations
import logging
import sys

from app.utils.paths import FROZEN, LOGS_DIR


def _prepare_windows() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on scaled screens
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VocalReducerApp")  # taskbar icon
        if FROZEN:  # stop child Pythons from loading the .exe's own DLLs
            ctypes.windll.kernel32.SetDllDirectoryW(None)
    except Exception:
        pass


def main() -> int:
    from tkinter import messagebox
    try:
        from app.utils.logs import setup_logging
        from app.utils.paths import ensure_dirs
        ensure_dirs()
        setup_logging()
        _prepare_windows()
        from app.ui.main_window import MainWindow
        MainWindow().mainloop()
        return 0
    except Exception as e:
        logging.getLogger("main").exception("Fatal error")
        try:
            messagebox.showerror("Vocal Reducer App", f"The app crashed: {e}\n\nDetails: {LOGS_DIR / 'app.log'}")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
