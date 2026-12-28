from __future__ import annotations
import threading
import webbrowser
from tkinter import messagebox, ttk
import tkinter as tk

from app.setup_runner import SetupRunner
from app.ui.widgets import LogView, label, tree
from app.utils.device import gpu_hardware, nvidia_driver, vc_runtime_ok
from app.utils.errors import Cancelled, ProcessingError

DRIVER_URL = "https://www.nvidia.com/Download/index.aspx"
ROWS = ("Python environment", "PyTorch and Demucs", "FFmpeg", "Visual C++ runtime", "NVIDIA driver")


class SetupPage(ttk.Frame):
    title = "Setup"

    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        self.app = app
        self.runner: SetupRunner | None = None
        self.worker: threading.Thread | None = None
        self.failure: tuple | None = None  # keeps a setup error visible after the re-check
        label(self, "Title.TLabel", text="Setup and repair").pack(anchor="w")
        label(self, "Muted.TLabel", wrap=True,
              text="The first install downloads about 1 GB (CPU) or 3-4 GB (GPU). It takes 10-20 minutes.").pack(
            fill="x", pady=(2, 10))

        frame, self.table = tree(self, [("name", "Component", 170, False), ("state", "Status", 340, True)],
                                 height=len(ROWS))
        frame.pack(fill="x")
        for name in ROWS:
            self.table.insert("", "end", iid=name, values=(name, "Checking..."))

        row = ttk.Frame(self)
        row.pack(fill="x", pady=10)
        label(row, "H.TLabel", text="Build").pack(side="left", padx=(0, 10))
        self.build_var = tk.StringVar(value="auto")
        self.radios = []
        for value, text in (("auto", "Automatic"), ("gpu", "GPU"), ("cpu", "CPU only")):
            radio = ttk.Radiobutton(row, text=text, value=value, variable=self.build_var)
            radio.pack(side="left", padx=(0, 12))
            self.radios.append(radio)

        row = ttk.Frame(self)
        row.pack(fill="x")
        self.btn_install = ttk.Button(row, text="Download and install", style="Accent.TButton",
                                      command=lambda: self.start(False))
        self.btn_repair = ttk.Button(row, text="Repair", command=lambda: self.start(True))
        self.btn_stop = ttk.Button(row, text="Stop", command=self.stop, state="disabled")
        self.btn_driver = ttk.Button(row, text="Get NVIDIA driver", command=lambda: webbrowser.open(DRIVER_URL))
        for button in (self.btn_install, self.btn_repair, self.btn_stop):
            button.pack(side="left", padx=(0, 8))
        self.btn_driver.pack(side="right")

        self.status = label(self, "Plain.TLabel", wrap=True, text="")
        self.status.pack(fill="x", pady=(10, 4))
        self.bar = ttk.Progressbar(self)
        self.bar.pack(fill="x")
        self.log = LogView(self, height=4)
        self.log.pack(fill="both", expand=True, pady=(8, 0))

    @property
    def busy(self) -> bool:
        return bool(self.worker and self.worker.is_alive())

    def set_environment(self, env):
        put = lambda name, text: self.table.set(name, "state", text)
        missing = "Missing: press Download and install"
        put("Python environment", "Ready" if env.torch_version else missing)
        put("PyTorch and Demucs", f"Ready (PyTorch {env.torch_version})" if env.torch_version and env.packages_ok
            else missing)
        put("FFmpeg", "Ready" if env.ffmpeg else missing)
        self.btn_install.configure(text="Update" if env.ok else "Download and install")
        if self.busy:
            return
        if self.failure:
            self.set_status(*self.failure)
        elif not env.ok:
            self.set_status("Not ready yet. Press Download and install.", "Warn")
        else:
            self.set_status("Everything needed is installed.", "Good")

    def check_system(self):
        def work():
            driver = nvidia_driver()
            card = "" if driver else gpu_hardware()
            self.app.events.put(("system", {"vc": vc_runtime_ok(), "driver": driver, "card": card}))
        threading.Thread(target=work, daemon=True).start()

    def set_system(self, data):
        self.table.set("Visual C++ runtime", "state", "Ready" if data["vc"] else "Missing: install or repair adds it")
        if data["driver"]:
            text = f"Ready (version {data['driver']})"
        elif data["card"]:
            text = f"Missing for {data['card']}: press Get NVIDIA driver"
        else:
            text = "No NVIDIA card found (CPU mode works)"
        self.table.set("NVIDIA driver", "state", text)

    def set_status(self, text, kind="Plain"):
        self.status.configure(text=text, style=f"{kind}.TLabel")

    def set_busy(self, busy):
        for widget in (self.btn_install, self.btn_repair, *self.radios):
            widget.configure(state="disabled" if busy else "normal")
        self.btn_stop.configure(state="normal" if busy else "disabled")

    def start(self, repair: bool):
        if self.busy or self.app.process_page.busy or self.app.checking:
            messagebox.showinfo("Please wait", "Wait for the current job to finish first.")
            return
        if repair and not messagebox.askokcancel("Repair", "Repair downloads and reinstalls the components. Continue?"):
            return
        self.log.clear()
        self.failure = None
        self.runner = SetupRunner(lambda line: self.app.events.put(("setup_line", {"text": line})))
        self.worker = threading.Thread(target=self._work, args=(self.build_var.get(), repair), daemon=True)
        self.worker.start()
        self.set_busy(True)
        self.app.refresh_controls()
        self.set_status("Setting up. You can watch the progress below.")
        self.bar.configure(mode="indeterminate")
        self.bar.start(12)

    def _work(self, build, repair):
        try:
            self.runner.run(build, repair)
            result = ("Setup complete.", "Good")
        except Cancelled:
            result = ("Stopped. Press the button again to resume.", "Warn")
        except ProcessingError as e:
            result = (f"{e.title}. {e.message}", "Bad")
        except Exception as e:
            result = (f"Setup failed: {e}", "Bad")
        self.app.events.put(("setup_end", {"result": result}))

    def stop(self):
        if self.runner:
            self.set_status("Stopping...")
            threading.Thread(target=self.runner.stop, daemon=True).start()

    def on_event(self, kind, data):
        if kind == "setup_line":
            line = data["text"]
            self.log.add(line)
            if line and not line.startswith(" "):
                self.set_status(line)
        elif kind == "setup_end":
            self.worker.join(timeout=5)
            self.bar.stop()
            self.bar.configure(mode="determinate", value=0)
            self.failure = data["result"] if data["result"][1] != "Good" else None
            self.set_busy(False)
            self.set_status(*data["result"])
            self.app.check_environment()
