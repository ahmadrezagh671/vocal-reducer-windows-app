from __future__ import annotations
import os
import threading
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

from app.batch import audio_files_in, clashes, run_batch
from app.config import save_settings
from app.pipeline import SUPPORTED
from app.ui.widgets import label, tree
from app.utils.errors import Cancelled

STATES = {"waiting": "Waiting", "working": "Working", "done": "Done", "failed": "Failed", "cancelled": "Cancelled"}
AUDIO_TYPES = [("Audio files", " ".join("*" + e for e in sorted(SUPPORTED))), ("All files", "*.*")]


class ProcessPage(ttk.Frame):
    title = "Process"

    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        self.app = app
        self.files: dict[str, Path] = {}  # table row id -> file
        self.errors: dict[str, str] = {}
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.last_output: Path | None = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        label(self, "Title.TLabel", text="Process songs").grid(row=0, column=0, columnspan=2, sticky="w")
        self._build_queue()
        self._build_options()

    def _build_queue(self):
        left = ttk.Frame(self)
        left.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=(0, 8))
        self.edit_buttons = []
        for text, command in (("Add files", self.add_files), ("Add folder", self.add_folder),
                              ("Remove", self.remove_selected), ("Clear", self.clear)):
            button = ttk.Button(bar, text=text, command=command, width=0)
            button.pack(side="left", padx=(0, 6))
            self.edit_buttons.append(button)

        # Bottom widgets are packed first so a short window shrinks the table, not the status.
        self.status = label(left, "Plain.TLabel", wrap=True, text="Checking components...")
        self.bar = ttk.Progressbar(left, maximum=100)
        self.note = label(left, "Muted.TLabel", wrap=True, text="Add one or more songs to begin.")
        self.note.pack(side="bottom", fill="x")
        self.bar.pack(side="bottom", fill="x", pady=(6, 4))
        self.status.pack(side="bottom", fill="x", pady=(10, 0))
        frame, self.table = tree(left, [("file", "File", 190, True), ("state", "Status", 100, False)])
        frame.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self._show_selected)
        self.table.bind("<Delete>", lambda e: self.remove_selected())

    def _build_options(self):
        s = self.app.settings
        right = ttk.Frame(self, width=int(230 * self.app.ui_scale))
        right.grid(row=1, column=1, sticky="nsew", padx=(20, 0), pady=(12, 0))
        right.pack_propagate(False)

        self.btn_open = ttk.Button(right, text="Open output folder", command=self.open_folder)
        self.btn_cancel = ttk.Button(right, text="Cancel", command=self.cancel, state="disabled")
        self.btn_go = ttk.Button(right, text="Start", style="Accent.TButton", command=self.start, state="disabled")
        self.btn_open.pack(side="bottom", fill="x")
        self.btn_cancel.pack(side="bottom", fill="x", pady=6)
        self.btn_go.pack(side="bottom", fill="x")

        label(right, "H.TLabel", text="Save to").pack(anchor="w")
        self.out_var = tk.StringVar(value=str(self.app.output_dir))
        label(right, "Muted.TLabel", wrap=True, textvariable=self.out_var).pack(fill="x", pady=4)
        self.btn_out = ttk.Button(right, text="Change folder", command=self.pick_output)
        self.btn_out.pack(anchor="w")

        label(right, "H.TLabel", text="Run on").pack(anchor="w", pady=(18, 4))
        self.device_var = tk.StringVar(value=s["device"])
        self.rb_gpu = ttk.Radiobutton(right, text="GPU (checking...)", value="cuda", variable=self.device_var)
        self.rb_cpu = ttk.Radiobutton(right, text="CPU (slower)", value="cpu", variable=self.device_var)
        self.rb_gpu.pack(anchor="w")
        self.rb_cpu.pack(anchor="w", pady=(4, 0))

        self.vol_label = tk.StringVar()
        label(right, "H.TLabel", textvariable=self.vol_label).pack(anchor="w", pady=(18, 4))
        self.vol_var = tk.DoubleVar(value=s["vocal_percent"])
        self.scale = ttk.Scale(right, from_=0, to=100, variable=self.vol_var, command=self._on_slide, takefocus=True)
        self.scale.pack(fill="x")
        self.scale.bind("<Left>", lambda e: self._nudge(-1))
        self.scale.bind("<Right>", lambda e: self._nudge(1))
        label(right, "Muted.TLabel", wrap=True, text="0% removes the vocals. 100% keeps them.").pack(fill="x", pady=4)
        self._on_slide()

    @property
    def busy(self) -> bool:
        return bool(self.worker and self.worker.is_alive())

    def add_paths(self, paths):
        known = set(self.files.values())
        for path in map(Path, paths):
            if path not in known:
                row = self.table.insert("", "end", values=(path.name, STATES["waiting"]))
                self.files[row] = path
                known.add(path)
        self.note.configure(text=f"{len(self.files)} file(s) in the list.")

    def add_files(self):
        paths = filedialog.askopenfilenames(title="Choose audio files", filetypes=AUDIO_TYPES,
                                            initialdir=self.app.settings.get("input_dir") or str(Path.home()))
        if paths:
            self.app.settings["input_dir"] = str(Path(paths[0]).parent)
            self.add_paths(paths)

    def add_folder(self):
        folder = filedialog.askdirectory(title="Add every song in a folder", mustexist=True)
        if not folder:
            return
        try:
            found = audio_files_in(Path(folder))
        except OSError as e:
            messagebox.showerror("Cannot read folder", str(e))
            return
        if found:
            self.add_paths(found)
        else:
            messagebox.showinfo("No songs found", "That folder has no supported audio files.")

    def remove_selected(self):
        if self.busy:
            return
        for row in self.table.selection():
            self.table.delete(row)
            self.files.pop(row, None)
            self.errors.pop(row, None)
        self.note.configure(text=f"{len(self.files)} file(s) in the list.")

    def clear(self):
        self.table.selection_set(self.table.get_children())
        self.remove_selected()

    def _show_selected(self, _event=None):
        selected = self.table.selection()
        if selected:
            row = selected[0]
            self.note.configure(text=self._short(self.errors[row]) if row in self.errors else str(self.files[row]))

    @staticmethod
    def _short(error: str) -> str:
        return error.split("\n\n")[0][:220]

    def _on_slide(self, _value=None):
        value = self.vol_var.get()
        if abs(value - round(value)) > 1e-9:
            self.vol_var.set(round(value))
        self.vol_label.set(f"Vocal volume: {int(round(value))}%")

    def _nudge(self, step):
        if not self.scale.instate(["disabled"]):
            self.vol_var.set(max(0, min(100, round(self.vol_var.get()) + step)))
            self._on_slide()
        return "break"

    def pick_output(self):
        folder = filedialog.askdirectory(title="Choose output folder", initialdir=str(self.app.output_dir),
                                         mustexist=False)
        if folder:
            self.app.output_dir = Path(folder)
            self.out_var.set(folder)

    def open_folder(self):
        folder = self.last_output or self.app.output_dir
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception:
            messagebox.showinfo("Output folder", str(folder))

    def set_environment(self, env):
        if env.cuda_ok:
            self.rb_gpu.configure(text="GPU (recommended)")
        else:
            self.rb_gpu.configure(text="GPU (not available)")
            self.device_var.set("cpu")
        if env.ok:
            self.set_status("Ready", "Good")
        else:
            self.set_status("Components are missing. Open the Setup page.", "Warn")
        self._set_busy(self.busy)

    def set_status(self, text, kind="Plain"):
        self.status.configure(text=text, style=f"{kind}.TLabel")

    def _set_busy(self, busy):
        state = "disabled" if busy else "normal"
        for widget in (*self.edit_buttons, self.btn_out, self.rb_gpu, self.rb_cpu, self.scale):
            widget.configure(state=state)
        ready = self.app.env is not None and self.app.env.ok and not self.app.setup_busy
        self.btn_go.configure(state="normal" if ready and not busy else "disabled")
        self.btn_cancel.configure(state="normal" if busy else "disabled")

    def start(self):
        if self.busy or not (self.app.env and self.app.env.ok) or self.app.setup_busy:
            return
        if not self.files:
            messagebox.showwarning("No songs", "Add at least one audio file first.")
            return
        rows = [r for r in self.table.get_children() if self.table.set(r, "state") != STATES["done"]]
        if not rows:
            if not messagebox.askyesno("Already done", "Every song is done. Process them all again?"):
                return
            rows = list(self.table.get_children())

        settings = self.app.settings
        save = tuple(settings["outputs"])
        keep = settings["existing"] == "keep"
        found = [p for r in rows for p in clashes(self.files[r], self.app.output_dir, save)]
        if found and settings["existing"] == "ask":
            names = "\n".join(p.name for p in found[:8]) + ("\n..." if len(found) > 8 else "")
            answer = messagebox.askyesnocancel(
                "Files already exist", f"{len(found)} output file(s) already exist:\n\n{names}\n\n"
                "Yes = overwrite\nNo = keep both\nCancel = stop")
            if answer is None:
                return
            keep = not answer

        percent = int(round(self.vol_var.get()))
        settings.update(output_dir=str(self.app.output_dir), device=self.device_var.get(), vocal_percent=percent)
        save_settings(settings)
        self.cancel_event.clear()
        self.last_output = self.app.output_dir
        self.bar["value"] = 0
        for row in rows:
            self.table.set(row, "state", STATES["waiting"])
            self.errors.pop(row, None)
        args = ([(r, self.files[r]) for r in rows], self.app.output_dir, self.device_var.get(), percent, save, keep,
                settings["keep_temp"], settings["keep_tags"])
        self.worker = threading.Thread(target=self._work, args=args, daemon=True)
        self.worker.start()
        self._set_busy(True)
        self.set_status("Starting...")

    def _work(self, *args):
        *args, keep_tags = args
        def emit(kind, **data):
            self.app.events.put((kind, data))

        try:
            self.app.events.put(("batch_end", run_batch(*args, emit, self.cancel_event, keep_tags)))
        except Cancelled:
            self.app.events.put(("batch_end", None))
        except Exception as e:  # never leave the window stuck in "busy"
            emit("log", text=f"Batch stopped: {e}")
            self.app.events.put(("batch_end", {"done": 0, "failed": len(args[0])}))

    def cancel(self):
        self.cancel_event.set()
        self.set_status("Cancelling...")
        self.btn_cancel.configure(state="disabled")

    def on_event(self, kind, data):
        if kind == "status":
            self.set_status(data["text"])
        elif kind == "progress":
            self.bar["value"] = data["value"] * 100
        elif kind == "item":
            row, state = data["id"], data["state"]
            text = STATES[state] + (f" {data['detail']}" if state == "working" else "")
            self.table.set(row, "state", text)
            self.table.see(row)
            if state == "failed":
                self.errors[row] = data["detail"]
                self.note.configure(text=self._short(data["detail"]))
        elif kind == "batch_end":
            self.worker.join(timeout=5)
            self._set_busy(False)
            if data is None:
                self.bar["value"] = 0
                self.set_status("Cancelled. Temporary files were removed.", "Warn")
            elif data["failed"]:
                self.set_status(f"{data['done']} done, {data['failed']} failed. Click a failed song to see why.", "Bad")
            else:
                self.set_status(f"Finished: {data['done']} song(s) saved.", "Good")
            if data and data["done"] and self.app.settings["open_when_done"]:
                self.open_folder()
