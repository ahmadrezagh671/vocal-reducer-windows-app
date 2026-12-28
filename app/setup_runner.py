from __future__ import annotations
import os
import signal
import subprocess
import sys
import threading

from app.utils.errors import Cancelled, ProcessingError
from app.utils.paths import FROZEN, IS_WINDOWS, NO_WINDOW, ROOT, child_env


def _powershell(script: str) -> list:
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "setup" / script)]


class SetupRunner:
    def __init__(self, on_line):
        self.on_line = on_line
        self.cancel = threading.Event()
        self.proc: subprocess.Popen | None = None

    def stop(self) -> None:
        self.cancel.set()
        proc = self.proc
        if not proc or proc.poll() is not None:
            return
        if IS_WINDOWS:  # also stops pip and other grandchildren
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=NO_WINDOW)
        else:
            os.killpg(proc.pid, signal.SIGTERM)

    def _stream(self, cmd: list) -> tuple[int, list]:
        if self.cancel.is_set():
            raise Cancelled()
        self.proc = subprocess.Popen([str(c) for c in cmd], cwd=str(ROOT), env=child_env(), stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                     errors="replace", creationflags=NO_WINDOW, start_new_session=not IS_WINDOWS)
        lines = []
        for line in self.proc.stdout:
            lines.append(line.rstrip())
            self.on_line(lines[-1])
        self.proc.wait()
        if self.cancel.is_set():
            raise Cancelled()
        return self.proc.returncode, lines

    def find_python(self) -> str:
        if not FROZEN:
            return sys.executable.replace("pythonw.exe", "python.exe")
        private = ROOT / "runtime" / "python" / "python.exe"
        if private.exists() and self._stream([private, ROOT / "setup" / "pycheck.py"])[0] == 0:
            return str(private)
        self.on_line("Looking for an installed Python...")
        code, lines = self._stream(_powershell("find_python.ps1"))
        if code == 0 and lines:
            return lines[-1]
        self.on_line("Installing Python...")
        if self._stream(_powershell("install_python.ps1"))[0] != 0 or not private.exists():
            raise ProcessingError("Python could not be installed", "See the setup output for the reason.")
        return str(private)

    def run(self, build: str = "auto", repair: bool = False) -> None:
        cmd = [self.find_python(), "-u", ROOT / "setup" / "bootstrap.py"]
        if build in ("gpu", "cpu"):
            cmd.append(f"--{build}")
        if repair:
            cmd.append("--repair")
        if self._stream(cmd)[0] != 0:
            raise ProcessingError("Setup did not finish", "See the setup output for the reason and how to fix it.")
