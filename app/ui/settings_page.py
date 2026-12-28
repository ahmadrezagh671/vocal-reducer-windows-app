from __future__ import annotations
import os
import platform
import webbrowser
from tkinter import messagebox, ttk
import tkinter as tk

from app import __version__, links
from app.config import BITRATES, MODELS, SHIFTS
from app.ui.widgets import label
from app.utils.paths import LOGS_DIR, ROOT

THEMES = {"system": "Same as Windows", "light": "Light", "dark": "Dark"}
EXISTING = {"ask": "Ask me", "keep": "Keep both", "overwrite": "Overwrite"}
MODEL_NAMES = {"htdemucs": "Standard (htdemucs)", "htdemucs_ft": "Fine-tuned, 4x slower (htdemucs_ft)"}
SHIFT_NAMES = {1: "Normal", 2: "Better (2x slower)", 4: "Best (4x slower)"}
OUTPUT_NAMES = {"vocals": "Vocals (WAV)", "no_vocals": "Instrumental (WAV)", "reduced": "Reduced vocals (MP3)"}


class SettingsPage(ttk.Frame):
    title = "Settings"

    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        self.app = app
        s = app.settings
        self.columnconfigure((0, 1), weight=1, uniform="half")
        label(self, "Title.TLabel", text="Settings").grid(row=0, column=0, sticky="w", pady=(0, 6))
        left, right = ttk.Frame(self), ttk.Frame(self)
        left.grid(row=1, column=0, sticky="new", padx=(0, 16))
        right.grid(row=1, column=1, sticky="new", padx=(16, 0))

        self._choice(left, "Theme", "theme", THEMES)
        self._choice(left, "AI model", "model", {m: MODEL_NAMES[m] for m in MODELS})
        self._choice(left, "Separation quality", "shifts", {n: SHIFT_NAMES[n] for n in SHIFTS})
        self._choice(left, "MP3 bitrate", "bitrate", {b: b for b in BITRATES})
        self._choice(left, "If a file already exists", "existing", EXISTING)

        label(right, "H.TLabel", text="Files to save").pack(anchor="w", pady=(4, 2))
        self.output_vars = {}
        for key, text in OUTPUT_NAMES.items():
            var = self.output_vars[key] = tk.BooleanVar(value=key in s["outputs"])
            ttk.Checkbutton(right, text=text, variable=var, command=self._save_outputs).pack(anchor="w", pady=1)
        self._check(right, "Keep song info, lyrics and cover art", "keep_tags").pack(anchor="w", pady=(6, 1))
        self._check(right, "Open the folder when finished", "open_when_done").pack(anchor="w", pady=1)

        label(right, "H.TLabel", text="Debugging").pack(anchor="w", pady=(14, 2))
        self._check(right, "Detailed app log", "verbose").pack(anchor="w", pady=1)
        self._check(right, "Keep temporary files when a song fails", "keep_temp").pack(anchor="w", pady=1)
        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(8, 0))
        buttons.columnconfigure((0, 1), weight=1, uniform="b")
        actions = (("Open logs folder", self.open_logs), ("Copy diagnostics", self.copy_diagnostics),
                   ("Check components", self.check), ("Driver and repair", lambda: app.show("Setup")))
        for i, (text, command) in enumerate(actions):
            ttk.Button(buttons, text=text, command=command).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)

        label(right, "H.TLabel", text=f"Help  (version {__version__})").pack(anchor="w", pady=(14, 2))
        row = ttk.Frame(right)
        row.pack(fill="x")
        row.columnconfigure((0, 1), weight=1, uniform="help")
        for i, (text, url) in enumerate((("Repository", links.REPOSITORY), ("Report issue", links.ISSUES),
                                         ("Contact admin", links.CONTACT))):
            ttk.Button(row, text=text, command=lambda u=url: self.open_link(u)).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)

    def _choice(self, parent, title, key, names: dict):
        label(parent, "H.TLabel", text=title).pack(anchor="w", pady=(4, 2))
        box = ttk.Combobox(parent, state="readonly", values=list(names.values()))
        box.set(names[self.app.settings[key]])
        box.pack(fill="x", pady=(0, 6))
        keys = list(names)
        box.bind("<<ComboboxSelected>>", lambda e: self.app.change(key, keys[box.current()]))

    def _check(self, parent, text, key):
        var = tk.BooleanVar(value=self.app.settings[key])
        return ttk.Checkbutton(parent, text=text, variable=var, command=lambda: self.app.change(key, var.get()))

    def _save_outputs(self):
        chosen = [k for k, v in self.output_vars.items() if v.get()]
        if not chosen:
            for k, v in self.output_vars.items():
                v.set(k in self.app.settings["outputs"])
            messagebox.showinfo("Files to save", "Keep at least one file selected.")
            return
        self.app.change("outputs", chosen)

    def open_logs(self):
        try:
            os.startfile(str(LOGS_DIR))  # type: ignore[attr-defined]
        except Exception:
            messagebox.showinfo("Logs folder", str(LOGS_DIR))

    def open_link(self, url):
        if not webbrowser.open(url):
            url = url.removeprefix("mailto:")
            self.clipboard_clear()
            self.clipboard_append(url)
            messagebox.showinfo("Could not open", f"Copied to the clipboard:\n{url}")

    def diagnostics(self) -> str:
        env = self.app.env
        lines = [f"Vocal Reducer App {__version__}", f"Windows: {platform.platform()}", f"App folder: {ROOT}", f"Settings: {self.app.settings}"]
        if env:
            lines += [f"Ready: {env.ok}", f"PyTorch: {env.torch_version}", f"GPU: {env.gpu_name or env.cuda_reason}",
                      f"FFmpeg: {env.ffmpeg}", f"Problems: {env.problems}"]
        return "\n".join(lines + ["", "Activity:", self.app.logs_page.log.get()[-4000:]])

    def copy_diagnostics(self):
        self.clipboard_clear()
        self.clipboard_append(self.diagnostics())
        messagebox.showinfo("Copied", "Diagnostic details are on the clipboard. They include folder paths "
                            "and file names, so read them before sharing.")

    def check(self):
        self.app.check_environment()
        self.app.show("Setup")
