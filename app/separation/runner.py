from __future__ import annotations
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from app.audio.ffmpeg import find_ffmpeg
from app.config import CONFIG
from app.utils.errors import Cancelled, ProcessingError
from app.utils.paths import MODELS_DIR, NO_WINDOW, child_env, env_python

_PCT = re.compile(r"(\d{1,3})%\|")


class DemucsFailure(Exception):
    def __init__(self, returncode: int, tail: str):
        super().__init__(f"Demucs exited with code {returncode}")
        self.returncode, self.tail = returncode, tail


def build_command(input_wav: Path, out_dir: Path, device: str, segment=None) -> list[str]:
    d = CONFIG["demucs"]
    cmd = [str(env_python()), "-m", "demucs.separate", f"--two-stems={d['two_stems']}", "-n", d["model"],
           "-d", device, "--shifts", str(d["shifts"]), "--overlap", str(d["overlap"]), "-o", str(out_dir)]
    seg = segment if segment is not None else d.get("segment")
    if seg:
        cmd += ["--segment", str(seg)]
    if d.get("jobs"):
        cmd += ["-j", str(d["jobs"])]
    cmd.append(str(input_wav))
    return cmd


def stems_dir(out_dir: Path, input_wav: Path) -> Path:
    return out_dir / CONFIG["demucs"]["model"] / input_wav.stem


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=NO_WINDOW)
        else:
            proc.kill()
    except Exception:
        pass


class DemucsRunner:
    def __init__(self, cancel: threading.Event):
        self.cancel = cancel

    def run(self, input_wav: Path, out_dir: Path, device: str, log: Callable[[str], None],
            progress: Callable[[float], None], segment=None) -> Path:
        cmd = build_command(input_wav, out_dir, device, segment)
        env = child_env()
        ff = find_ffmpeg()
        if ff:
            env["PATH"] = str(ff.parent) + os.pathsep + env.get("PATH", "")
        env["TORCH_HOME"] = str(MODELS_DIR)
        log("$ " + " ".join(cmd))
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env=env, creationflags=NO_WINDOW, bufsize=0)

        def watchdog():
            while proc.poll() is None:
                if self.cancel.is_set():
                    _kill_tree(proc)
                    return
                time.sleep(0.2)
        threading.Thread(target=watchdog, daemon=True).start()

        tail: list[str] = []
        buf = ""
        while True:
            chunk = proc.stdout.read(1024)
            if not chunk:
                break
            buf += chunk.decode("utf-8", "replace")
            parts = re.split(r"[\r\n]", buf)
            buf = parts.pop()
            for line in parts:
                line = line.strip()
                if not line:
                    continue
                m = _PCT.search(line)
                if m:
                    progress(min(100, int(m.group(1))) / 100.0)
                else:
                    log(line)
                tail.append(line)
                del tail[:-60]
        proc.wait()
        if self.cancel.is_set():
            raise Cancelled()
        if proc.returncode != 0:
            raise DemucsFailure(proc.returncode, "\n".join(tail))
        out = stems_dir(out_dir, input_wav)
        if not (out / "vocals.wav").exists() or not (out / "no_vocals.wav").exists():
            raise ProcessingError("Demucs produced no output",
                                  "Demucs finished but vocals.wav / no_vocals.wav were not created.\n\n"
                                  + "\n".join(tail[-8:]))
        return out


def explain_failure(f: DemucsFailure, device: str) -> ProcessingError:
    t = f.tail
    low = t.lower()
    rules = [
        (("out of memory",), "GPU out of memory",
         "Your GPU ran out of memory. Close other GPU-heavy programs, or switch to CPU mode."),
        (("no kernel image",), "GPU not supported by this PyTorch build",
         "On the Setup page, choose GPU and press Repair, or use CPU mode."),
        (("driver version is insufficient", "found no nvidia driver", "cuda error", "cuda driver"), "NVIDIA driver problem",
         "Update your NVIDIA driver from nvidia.com/drivers and restart the app, or use CPU mode."),
        (("dll load failed", "winerror 126", "winerror 1114"), "Missing Microsoft Visual C++ runtime",
         "Run Repair on the Setup page, or install it from https://aka.ms/vs/17/release/vc_redist.x64.exe"),
        (("no module named",), "Python packages missing",
         "Press Repair on the Setup page."),
        (("urlopen error", "connectionerror", "max retries", "getaddrinfo", "timed out"), "Model download failed",
         "Demucs needs to download its AI model once. Connect to the internet and try again."),
        (("no space left", "errno 28"), "Disk full", "Free up disk space (Demucs writes large temporary WAV files) and retry."),
        (("permissionerror", "permission denied", "access is denied"), "Permission error",
         "Windows blocked file access. Check your antivirus/Controlled Folder Access and the folder permissions."),
    ]
    for keys, title, msg in rules:
        if any(k in low for k in keys):
            return ProcessingError(title, msg + f"\n\n(Demucs exit code {f.returncode})")
    return ProcessingError("Demucs failed", f"Demucs exited with code {f.returncode}.\n\nLast output:\n" + "\n".join(t.splitlines()[-8:]))


def is_oom(f: DemucsFailure) -> bool:
    return "out of memory" in f.tail.lower()
