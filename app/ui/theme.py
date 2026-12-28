from __future__ import annotations
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk

PALETTES = {
    "light": dict(bg="#ffffff", side="#f1f2f6", field="#f7f7fa", line="#dfe1e8", text="#1c1f2a", muted="#5d6272",
                  accent="#4f46e5", accent_hover="#4338ca", disabled="#a9a7e8", select="#e4e3fb",
                  good="#047857", bad="#b91c1c", warn="#a14d06"),
    "dark": dict(bg="#181a21", side="#111218", field="#21242d", line="#343845", text="#e8e9ee", muted="#9ca1b1",
                 accent="#6366f1", accent_hover="#7c7ff5", disabled="#3b3c6b", select="#31325a",
                 good="#4ade80", bad="#f87171", warn="#fbbf24"),
}
FONT = "Segoe UI"


def system_mode() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
        except OSError:
            pass
    return "light"


def _dark_title_bar(window: tk.Tk, dark: bool) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        handle = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(int(dark))
        for attribute in (20, 19):  # 19 is the number on older Windows 10
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(value), 4) == 0:
                break
    except Exception:
        pass


def apply_theme(window: tk.Tk, choice: str) -> dict:
    mode = system_mode() if choice == "system" else choice
    c = PALETTES[mode]
    s = ttk.Style(window)
    s.theme_use("clam")
    window.configure(bg=c["bg"])
    s.configure(".", background=c["bg"], foreground=c["text"], font=(FONT, 10), bordercolor=c["line"],
                lightcolor=c["line"], darkcolor=c["line"], troughcolor=c["field"], fieldbackground=c["field"],
                insertcolor=c["text"], focuscolor=c["accent"])
    s.configure("Side.TFrame", background=c["side"])
    s.configure("Brand.TLabel", background=c["side"], font=(FONT, 11, "bold"))
    s.configure("Title.TLabel", font=(FONT, 17, "bold"))
    s.configure("H.TLabel", font=(FONT, 10, "bold"))
    s.configure("Muted.TLabel", foreground=c["muted"], font=(FONT, 9))
    for name, color in (("Good", c["good"]), ("Bad", c["bad"]), ("Warn", c["warn"]), ("Plain", c["text"])):
        s.configure(f"{name}.TLabel", foreground=color, font=(FONT, 10, "bold"))

    s.configure("TButton", background=c["field"], padding=(12, 6))
    s.map("TButton", background=[("disabled", c["bg"]), ("active", c["select"])],
          foreground=[("disabled", c["muted"])])
    s.configure("Accent.TButton", background=c["accent"], foreground="#ffffff", bordercolor=c["accent"],
                lightcolor=c["accent"], darkcolor=c["accent"], font=(FONT, 11, "bold"), padding=(16, 10))
    s.map("Accent.TButton", background=[("disabled", c["disabled"]), ("active", c["accent_hover"])],
          foreground=[("disabled", "#d4d4e4")])
    for name, back in (("Nav.TButton", c["side"]), ("Current.Nav.TButton", c["select"])):
        s.configure(name, background=back, bordercolor=c["side"], lightcolor=back, darkcolor=back, anchor="w",
                    padding=(14, 9))
        s.map(name, background=[("active", c["select"])])

    for name in ("TRadiobutton", "TCheckbutton"):
        s.configure(name, indicatorbackground=c["field"], indicatorforeground="#ffffff")
        s.map(name, background=[("active", c["bg"])], foreground=[("disabled", c["muted"])],
              indicatorbackground=[("selected", c["accent"])])
    s.configure("TCombobox", arrowcolor=c["text"], background=c["field"], padding=4)
    s.map("TCombobox", fieldbackground=[("readonly", c["field"])], foreground=[("readonly", c["text"])],
          selectbackground=[("readonly", c["field"])], selectforeground=[("readonly", c["text"])])
    for option, value in (("background", c["field"]), ("foreground", c["text"]),
                          ("selectBackground", c["accent"]), ("selectForeground", "#ffffff")):
        window.option_add(f"*TCombobox*Listbox.{option}", value)

    line = tkfont.Font(family=FONT, size=10).metrics("linespace")
    s.configure("Treeview", background=c["field"], fieldbackground=c["field"], rowheight=line + 10)
    s.map("Treeview", background=[("selected", c["select"])], foreground=[("selected", c["text"])])
    s.configure("Treeview.Heading", background=c["side"], font=(FONT, 9, "bold"), padding=(6, 5))
    s.map("Treeview.Heading", background=[("active", c["side"])])
    for name in ("Vertical.TScrollbar", "Horizontal.TScale"):
        s.configure(name, background=c["line"], arrowcolor=c["text"], troughcolor=c["field"], gripcount=0)
        s.map(name, background=[("disabled", c["field"]), ("active", c["accent"])],
              arrowcolor=[("disabled", c["muted"])])
    s.configure("Horizontal.TProgressbar", background=c["accent"], lightcolor=c["accent"], darkcolor=c["accent"])
    _dark_title_bar(window, mode == "dark")
    return c
