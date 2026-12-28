from __future__ import annotations
import logging
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from app.config import CONFIG, apply_settings, load_settings, save_settings
from app.ui.logs_page import LogsPage
from app.ui.process_page import ProcessPage
from app.ui.settings_page import SettingsPage
from app.ui.setup_page import SetupPage
from app.ui.theme import apply_theme
from app.ui.widgets import label
from app.utils.device import check_environment
from app.utils.paths import ASSETS_DIR, DEFAULT_OUTPUT, SETUP_FLAG

log = logging.getLogger(__name__)


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(CONFIG.get("app_name", "Vocal Reducer App"))
        self.settings = load_settings()
        apply_settings(self.settings)
        self._set_log_level()
        self.output_dir = Path(self.settings.get("output_dir") or DEFAULT_OUTPUT)
        self.events: queue.Queue = queue.Queue()
        self.env = None
        self.checking = False
        self._check_again = False
        self._set_icon()
        self.ui_scale = max(1.0, self.winfo_fpixels("1i") / 96)  # Windows display scaling
        width = min(int(1040 * self.ui_scale), self.winfo_screenwidth() - 40)
        height = min(int(660 * self.ui_scale), self.winfo_screenheight() - 90)
        self.geometry(f"{width}x{height}")
        self.minsize(min(int(900 * self.ui_scale), width), min(int(580 * self.ui_scale), height))
        self.colors = apply_theme(self, self.settings["theme"])
        self._build()
        self.recolor()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._pump)
        self.show("Process" if SETUP_FLAG.exists() else "Setup")
        self.check_environment()

    def _set_icon(self):
        try:
            self._icon = tk.PhotoImage(file=str(ASSETS_DIR / "icon.png"))
            self.iconphoto(True, self._icon)
            self.iconbitmap(default=str(ASSETS_DIR / "icon.ico"))
        except tk.TclError:
            pass  # .ico files only work on Windows

    def _build(self):
        side = ttk.Frame(self, style="Side.TFrame", padding=(10, 18))
        side.pack(side="left", fill="y")
        label(side, "Brand.TLabel", text="Vocal Reducer App").pack(anchor="w", padx=8, pady=(0, 18))
        content = ttk.Frame(self)
        content.pack(side="left", fill="both", expand=True)
        content.rowconfigure(0, weight=1)
        content.columnconfigure(0, weight=1)
        self.process_page = ProcessPage(content, self)
        self.setup_page = SetupPage(content, self)
        self.logs_page = LogsPage(content, self)
        self.settings_page = SettingsPage(content, self)
        self.pages, self.nav = {}, {}
        for page in (self.process_page, self.setup_page, self.logs_page, self.settings_page):
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[page.title] = page
            button = ttk.Button(side, text=page.title, style="Nav.TButton", width=11,
                                command=lambda name=page.title: self.show(name))
            button.pack(fill="x", pady=2)
            self.nav[page.title] = button

    def show(self, name: str):
        for title, page in self.pages.items():
            if title == name:
                page.grid()
            else:
                page.grid_remove()  # hidden pages also leave the Tab order
            self.nav[title].configure(style="Current.Nav.TButton" if title == name else "Nav.TButton")

    def recolor(self):
        self.setup_page.log.recolor(self.colors)
        self.logs_page.log.recolor(self.colors)
        stack = [self.settings_page]
        while stack:
            widget = stack.pop()
            stack.extend(widget.winfo_children())
            if isinstance(widget, ttk.Combobox):
                popdown = self.tk.call("ttk::combobox::PopdownWindow", widget)
                self.tk.call(f"{popdown}.f.l", "configure", "-background", self.colors["field"],
                             "-foreground", self.colors["text"], "-selectbackground", self.colors["accent"])

    def change(self, key, value):
        self.settings[key] = value
        save_settings(self.settings)
        if key == "theme":
            self.colors = apply_theme(self, value)
            self.recolor()
        elif key == "verbose":
            self._set_log_level()
        elif not self.process_page.busy:
            apply_settings(self.settings)

    def _set_log_level(self):
        logging.getLogger().setLevel(logging.DEBUG if self.settings["verbose"] else logging.INFO)

    @property
    def setup_busy(self) -> bool:
        return self.setup_page.busy

    def refresh_controls(self):
        self.process_page._set_busy(self.process_page.busy)

    def check_environment(self):
        if self.checking:
            self._check_again = True
            return
        self.checking = True
        self.process_page.set_status("Checking components...")
        threading.Thread(target=lambda: self.events.put(("env", check_environment())), daemon=True).start()
        self.setup_page.check_system()

    def _pump(self):
        try:
            for _ in range(500):  # leave time to redraw during very chatty installs
                kind, data = self.events.get_nowait()
                try:
                    self._handle(kind, data)
                except Exception:
                    log.exception("Could not handle %s", kind)
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def _handle(self, kind, data):
        if kind == "env":
            self.checking = False
            self.env = data
            apply_settings(self.settings)
            self.process_page.set_environment(data)
            self.setup_page.set_environment(data)
            for problem in data.problems:
                self.logs_page.log.add(problem)
            if self._check_again:
                self._check_again = False
                self.check_environment()
        elif kind == "system":
            self.setup_page.set_system(data)
        elif kind == "log":
            self.logs_page.log.add(data["text"])
            log.debug(data["text"])
        elif kind.startswith("setup_"):
            self.setup_page.on_event(kind, data)
            if kind == "setup_end":
                self.refresh_controls()
        else:
            self.process_page.on_event(kind, data)

    def _on_close(self):
        busy = [page for page in (self.process_page, self.setup_page) if page.busy]
        if busy:
            if not messagebox.askyesno("Still working", "Stop the current work and quit?"):
                return
            if self.process_page.busy:
                self.process_page.cancel_event.set()
                self.process_page.worker.join(timeout=8)
            if self.setup_page.busy:
                self.setup_page.runner.stop()
        save_settings(self.settings)
        self.destroy()
