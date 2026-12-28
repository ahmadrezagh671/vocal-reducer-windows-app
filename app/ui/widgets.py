from __future__ import annotations
import tkinter as tk
from tkinter import ttk


def label(parent, style="TLabel", wrap=False, **kw) -> ttk.Label:
    widget = ttk.Label(parent, style=style, justify="left", **kw)
    if wrap:  # re-wrap whenever the column changes width
        widget.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(100, e.width - 4)))
    return widget


def tree(parent, columns: list, height=6) -> tuple[ttk.Frame, ttk.Treeview]:
    frame = ttk.Frame(parent)
    view = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=height)
    scale = frame.winfo_fpixels("1i") / 96
    for key, heading, width, stretch in columns:
        view.heading(key, text=heading, anchor="w")
        view.column(key, width=int(width * scale), minwidth=int(60 * scale), stretch=stretch)
    bar = ttk.Scrollbar(frame, command=view.yview)
    view.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    view.pack(side="left", fill="both", expand=True)
    return frame, view


class LogView(ttk.Frame):
    def __init__(self, parent, height=6):
        super().__init__(parent)
        self.text = tk.Text(self, height=height, width=20, wrap="word", state="disabled", relief="flat",
                            highlightthickness=1, font=("Consolas", 9), padx=8, pady=6)
        bar = ttk.Scrollbar(self, command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

    def add(self, line: str) -> None:
        self.text.configure(state="normal")
        self.text.insert("end", line + "\n")
        count = int(self.text.index("end-1c").split(".")[0])
        if count > 1000:
            self.text.delete("1.0", f"{count - 1000}.0")
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def recolor(self, c: dict) -> None:
        self.text.configure(bg=c["field"], fg=c["text"], highlightbackground=c["line"], highlightcolor=c["accent"])
