from __future__ import annotations
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from app.audio.ffmpeg import find_ffmpeg
from app.utils.paths import IS_WINDOWS, NO_WINDOW, SETUP_FLAG, child_env, env_python

# runs in a subprocess so the GUI never imports torch
_PROBE = r'''
import json, importlib.util, sys
r = {"missing": [], "torch": None, "cuda_build": None, "cuda_available": False,
     "gpu_name": None, "cuda_error": None, "error": None}
for m in ("numpy", "soundfile", "demucs", "einops", "julius", "lameenc", "openunmix", "yaml", "tqdm"):
    if importlib.util.find_spec(m) is None:
        r["missing"].append(m)
try:
    import torch
    r["torch"] = torch.__version__
    r["cuda_build"] = torch.version.cuda
    if torch.cuda.is_available():
        try:
            x = torch.ones(8, device="cuda") * 2
            x.sum().item()
            r["cuda_available"] = True
            r["gpu_name"] = torch.cuda.get_device_name(0)
        except Exception as e:
            r["cuda_error"] = str(e)[:300]
    try:
        import torchaudio  # noqa: F401
    except Exception as e:
        r["error"] = "torchaudio: " + repr(e)
except Exception as e:
    r["error"] = "torch: " + repr(e)
print("@@" + json.dumps(r))
'''


@dataclass
class EnvStatus:
    ok: bool = False
    problems: list = field(default_factory=list)
    cuda_ok: bool = False
    gpu_name: str | None = None
    cuda_reason: str = ""
    torch_version: str | None = None
    ffmpeg: Path | None = None
    packages_ok: bool = False


def _nvidia_smi() -> str | None:
    exe = shutil.which("nvidia-smi")
    if exe:
        return exe
    for base in (os.environ.get("SystemRoot", r"C:\Windows") + r"\System32",
                 os.environ.get("ProgramFiles", r"C:\Program Files") + r"\NVIDIA Corporation\NVSMI"):
        p = Path(base) / "nvidia-smi.exe"
        if p.exists():
            return str(p)
    return None


def gpu_hardware() -> str:
    if not IS_WINDOWS:
        return ""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        return next((l.strip() for l in r.stdout.splitlines() if "nvidia" in l.lower()), "")
    except Exception:
        return ""


def nvidia_driver() -> str:
    smi = _nvidia_smi()
    if not smi:
        return ""
    try:
        r = subprocess.run([smi, "--query-gpu=driver_version", "--format=csv,noheader"], capture_output=True,
                           text=True, timeout=30, creationflags=NO_WINDOW)
        return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
    except Exception:
        return ""


def vc_runtime_ok() -> bool:
    if not IS_WINDOWS:
        return True
    sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    return all((sysdir / d).exists() for d in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"))


def check_environment() -> EnvStatus:
    st = EnvStatus()
    st.ffmpeg = find_ffmpeg()
    if not st.ffmpeg:
        st.problems.append("FFmpeg was not found in the application's ffmpeg folder.")
    python = env_python()
    if not python.exists():
        st.problems.append("The AI components are not installed yet.")
        st.cuda_reason = "Components are not installed yet."
        return st
    try:
        r = subprocess.run([str(python), "-c", _PROBE], env=child_env(), capture_output=True, text=True,
                           timeout=240, creationflags=NO_WINDOW,
                           encoding="utf-8", errors="replace")
        line = next((l for l in r.stdout.splitlines()[::-1] if l.startswith("@@")), None)
        data = json.loads(line[2:]) if line else None
    except Exception as e:  # timeout, etc.
        data = None
        st.problems.append(f"Environment check failed to run: {e}")

    if data is None:
        if not st.problems:
            st.problems.append("Environment check produced no result.")
        st.cuda_reason = "Environment check failed."
        return st

    if data.get("error"):
        st.problems.append(f"PyTorch problem: {data['error']}")
    if data.get("missing"):
        st.problems.append("Missing Python packages: " + ", ".join(data["missing"]))
    st.torch_version = data.get("torch")

    if data.get("cuda_available"):
        st.cuda_ok, st.gpu_name = True, data.get("gpu_name")
    else:
        smi = _nvidia_smi()
        if data.get("cuda_error"):
            st.cuda_reason = ("CUDA is present but failed a test (" + data["cuda_error"] +
                              "). Update your NVIDIA driver or press Repair on the Setup page.")
        elif not smi:
            st.cuda_reason = "No NVIDIA GPU / driver was detected (nvidia-smi not found)."
        elif not data.get("cuda_build"):
            st.cuda_reason = ("An NVIDIA GPU was found, but PyTorch was installed without CUDA support. "
                              "On the Setup page, choose GPU and press Repair.")
        else:
            st.cuda_reason = ("PyTorch has CUDA support but cannot use the GPU. "
                              "Update your NVIDIA driver (then restart the app).")
    st.packages_ok = not data.get("missing")
    if not SETUP_FLAG.exists():
        st.problems.append("Setup has not finished. Open the Setup page and press Download and install.")
    st.ok = not st.problems
    return st
