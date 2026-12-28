from __future__ import annotations
from tkinter import ttk

from app.ui.widgets import LogView, label


class LogsPage(ttk.Frame):
    title = "Activity"

    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        label(self, "Title.TLabel", text="Activity").pack(anchor="w", pady=(0, 10))
        ttk.Button(self, text="Clear", command=lambda: self.log.clear()).pack(side="bottom", anchor="w", pady=(8, 0))
        self.log = LogView(self)
        self.log.pack(fill="both", expand=True)
