#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, math, os, re, shutil, struct, subprocess, sys, tempfile, time, traceback, urllib.request, wave, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0
ENV_DIR = ROOT / "env"
VENV_PY = ENV_DIR / ("Scripts/python.exe" if IS_WIN else "bin/python")
DATA_DIR, LOGS_DIR, FFDIR, MODELS, TEMP = ROOT / "data", ROOT / "logs", ROOT / "ffmpeg", ROOT / "models", ROOT / "temp"
FLAG = DATA_DIR / "setup_complete.flag"
LOG_FILE = LOGS_DIR / "setup.log"
GB = 1024 ** 3


class SetupError(Exception):
    def __init__(self, msg, hint=""):
        super().__init__(msg)
        self.hint = hint


def _log(t):
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(t + "\n")
    except OSError:
        pass


def say(m=""):
    print(m, flush=True); _log(m)


def status(label, result):
    say(f"{label}... {result}")


def run(cmd, env=None, quiet=False):
    _log("$ " + " ".join(map(str, cmd)))
    p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                         text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        _log(line)
        if not quiet:
            print("    " + line, flush=True)
        tail.append(line); del tail[:-80]
    p.wait()
    return p.returncode, "\n".join(tail)


def explain_pip_failure(text):
    low = text.lower()
    if "no space left" in low or "errno 28" in low:
        return "The disk is full. Free several GB on this drive and try the setup again."
    if any(k in low for k in ("connectionerror", "timed out", "temporary failure", "getaddrinfo", "max retries", "ssl")):
        return "Network problem while downloading. Check your internet/proxy/firewall and try the setup again (it resumes)."
    if "could not find a version" in low or "no matching distribution" in low:
        return ("pip could not find a compatible package for this Python/OS. Make sure you are on 64-bit Windows, "
                "then press Repair. Details are in logs\\setup.log.")
    if "permission" in low or "winerror 5" in low or "winerror 32" in low:
        return "A file is locked or access was denied. Close the app and any antivirus scan, then try the setup again."
    return "See logs\\setup.log for details, then try the setup again."


def pip(*args, label):
    cmd = [VENV_PY, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off",
           "--retries", "5", "--timeout", "60", *args]
    rc, out = run(cmd)
    if rc != 0:
        raise SetupError(f"pip failed while installing {label}.", explain_pip_failure(out))


def venv_json(code):
    r = subprocess.run([str(VENV_PY), "-c", code], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, creationflags=NO_WINDOW)
    for line in reversed(r.stdout.splitlines()):
        if line.startswith("@@"):
            return json.loads(line[2:])
    return {"ok": False, "error": (r.stderr or "no output")[-400:]}


def download(url, dest, label):
    req = urllib.request.Request(url, headers={"User-Agent": "VocalReducerApp-Setup/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, last = 0, -1
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk); done += len(chunk)
            if total and done * 10 // total != last:
                last = done * 10 // total
                say(f"    {label}: {done * 100 // total}% of {total // 1048576} MB")


def check_python():
    mn, mx = tuple(CFG["python"]["min"]), tuple(CFG["python"]["max_exclusive"])
    if not (mn <= sys.version_info[:2] < mx):
        raise SetupError(f"Python {sys.version.split()[0]} is not compatible (need {mn[0]}.{mn[1]} - 3.12).",
                         "Delete the 'runtime' folder and run the setup again to install Python 3.12 automatically.")
    if sys.maxsize <= 2 ** 32:
        raise SetupError("32-bit Python detected.", "A 64-bit Python is required (PyTorch has no 32-bit builds).")
    try:
        import venv, ensurepip  # noqa: F401
    except ImportError:
        raise SetupError("This Python has no 'venv'/'ensurepip' module.", "Delete 'runtime' and run the setup again.")
    status("Checking Python", f"OK ({sys.version.split()[0]})")


def check_disk(need_gpu):
    need = CFG["disk"]["setup_min_free_gb_gpu" if need_gpu else "setup_min_free_gb_cpu"]
    free = shutil.disk_usage(ROOT).free / GB
    if free < need:
        raise SetupError(f"Not enough disk space: {free:.1f} GB free, about {need} GB needed.",
                         "Free some space on this drive (or move this folder to a bigger drive) and try the setup again.")
    status("Checking disk space", f"OK ({free:.0f} GB free)")


def ensure_vc_runtime():
    if not IS_WIN:
        return
    sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    if all((sysdir / d).exists() for d in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")):
        status("Checking Visual C++ runtime", "OK"); return
    say("Visual C++ runtime missing (required by PyTorch). Downloading from Microsoft...")
    say("    Windows will ask for permission (UAC) - this is the only step that needs administrator rights.")
    exe = Path(tempfile.gettempdir()) / "dvr_vc_redist.x64.exe"
    try:
        download("https://aka.ms/vs/17/release/vc_redist.x64.exe", exe, "vc_redist")
        ps = (f"$p = Start-Process -FilePath '{exe}' -ArgumentList '/install','/quiet','/norestart' "
              "-Verb RunAs -Wait -PassThru; exit $p.ExitCode")
        rc = subprocess.run(["powershell", "-NoProfile", "-Command", ps]).returncode
    except Exception as e:
        raise SetupError(f"Could not install the Visual C++ runtime: {e}",
                         "Install it manually from https://aka.ms/vs/17/release/vc_redist.x64.exe and try the setup again.")
    if rc not in (0, 1638, 3010):
        raise SetupError(f"Visual C++ runtime installer failed (code {rc}).",
                         "Approve the administrator prompt, or install https://aka.ms/vs/17/release/vc_redist.x64.exe manually.")
    status("Installing Visual C++ runtime", "OK")


def _venv_ok():
    if not VENV_PY.exists():
        return False
    try:
        r = subprocess.run([str(VENV_PY), "-c", "import sys,pip;print(sys.version_info[:2])"], capture_output=True,
                           text=True, timeout=60, creationflags=NO_WINDOW)
        if r.returncode != 0:
            return False
        v = tuple(int(x) for x in re.findall(r"\d+", r.stdout)[:2])
        return tuple(CFG["python"]["min"]) <= v < tuple(CFG["python"]["max_exclusive"])
    except Exception:
        return False


def ensure_venv(repair):
    if _venv_ok() and not repair:
        status("Creating environment", "OK (already exists)"); return
    if ENV_DIR.exists():
        say("Existing environment is broken or repair requested - recreating it.")
        shutil.rmtree(ENV_DIR, ignore_errors=True)
        if ENV_DIR.exists():
            raise SetupError("Could not delete the old 'env' folder.", "Close the app and any programs using it, then retry.")
    rc, out = run([sys.executable, "-m", "venv", ENV_DIR])
    if rc != 0 or not VENV_PY.exists():
        raise SetupError("Could not create the Python virtual environment.",
                         "Check disk space/permissions and antivirus, then try the setup again.\n" + out[-300:])
    if run([VENV_PY, "-m", "pip", "--version"], quiet=True)[0] != 0:
        if run([VENV_PY, "-m", "ensurepip", "--upgrade"])[0] != 0:
            raise SetupError("pip is unavailable in the environment.", "Delete the 'env' folder and try the setup again.")
    pip("--upgrade", "pip", "wheel", "setuptools<81", label="pip/setuptools")
    status("Creating environment", "OK")


def detect_nvidia():
    exe = shutil.which("nvidia-smi")
    if not exe and IS_WIN:
        for b in (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32",
                  Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI"):
            if (b / "nvidia-smi.exe").exists():
                exe = str(b / "nvidia-smi.exe")
    if not exe:
        return None
    for fields in ("name,driver_version,compute_cap", "name,driver_version"):
        try:
            r = subprocess.run([exe, f"--query-gpu={fields}", "--format=csv,noheader"], capture_output=True,
                               text=True, timeout=30, creationflags=NO_WINDOW)
        except Exception:
            return None
        if r.returncode == 0 and r.stdout.strip():
            p = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            cc = float(p[2]) if len(p) > 2 and re.fullmatch(r"\d+(\.\d+)?", p[2]) else None
            return {"name": p[0], "driver": p[1], "cc": cc}
    return None


def nvidia_hardware_without_driver():
    if not IS_WIN:
        return False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        return "nvidia" in r.stdout.lower()
    except Exception:
        return False


def choose_profile(args, gpu):
    if args.cpu or not (gpu or args.gpu):
        return "cpu"
    return "cu128" if gpu and gpu["cc"] and gpu["cc"] >= 12.0 else "cu121"


TORCH_PROBE = r'''
import json
try:
    import torch, torchaudio
    ok = torch.cuda.is_available()
    print("@@" + json.dumps({"ok": True, "torch": torch.__version__, "cuda": torch.version.cuda, "cuda_available": ok,
                             "name": torch.cuda.get_device_name(0) if ok else None}))
except Exception as e:
    print("@@" + json.dumps({"ok": False, "error": repr(e)}))
'''


def ensure_torch(profile, repair):
    want = CFG["torch_profiles"][profile]
    cur = venv_json(TORCH_PROBE)
    keep = cur.get("ok") and not repair and (want["cuda"] is None or cur.get("cuda") == want["cuda"])
    if keep:
        status("Checking PyTorch", f"OK ({cur['torch']})"); return cur
    if cur.get("ok"):
        say(f"PyTorch {cur['torch']} does not match the wanted build ({profile}); replacing it.")
    say(f"Installing PyTorch {want['torch']} ({'CPU' if profile == 'cpu' else 'CUDA ' + want['cuda']}). "
        "This is a large download and can take several minutes...")
    args = [f"torch=={want['torch']}", f"torchaudio=={want['torchaudio']}", "--index-url", want["index"],
            "--extra-index-url", "https://pypi.org/simple"]
    pip(*args, label="PyTorch")
    cur = venv_json(TORCH_PROBE)
    if not cur.get("ok"):
        err = cur.get("error", "")
        hint = "Press Repair."
        if "126" in err or "dll" in err.lower():
            hint = "A DLL failed to load: install the Visual C++ runtime https://aka.ms/vs/17/release/vc_redist.x64.exe and try the setup again."
        raise SetupError(f"PyTorch was installed but cannot be imported: {err}", hint)
    status("Checking PyTorch", f"OK ({cur['torch']})")
    return cur


PKG_PROBE = r'''
import importlib.util, json
mods = ("numpy", "soundfile", "demucs", "einops", "julius", "lameenc", "openunmix", "dora", "yaml", "tqdm")
print("@@" + json.dumps({"missing": [m for m in mods if importlib.util.find_spec(m) is None]}))
'''


def ensure_packages(repair):
    miss = venv_json(PKG_PROBE).get("missing", ["?"])
    others = [m for m in miss if m != "demucs"]
    if repair or others:
        say("Installing Python packages (NumPy, SoundFile, openunmix, ...): " + (", ".join(others) or "repair"))
        args = ["-r", str(ROOT / "requirements.txt")]
        pip(*args, label="required packages")
    else:
        status("Checking NumPy and dependencies", "OK")
    if repair or "demucs" in miss or venv_json(PKG_PROBE).get("missing"):
        say(f"Installing {CFG['demucs']['package']} ...")
        pip("--no-deps", CFG["demucs"]["package"], label="Demucs")
    left = venv_json(PKG_PROBE).get("missing")
    if left:
        raise SetupError("Some packages are still missing after installation: " + ", ".join(left),
                         "Press Repair. Details are in logs\\setup.log.")
    status("Checking Demucs", "OK")


def _ffmpeg_ok():
    exe = FFDIR / "ffmpeg.exe"
    if not exe.is_file():
        return False
    try:
        v = subprocess.run([str(exe), "-version"], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        e = subprocess.run([str(exe), "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30,
                           creationflags=NO_WINDOW)
        return v.returncode == 0 and "libmp3lame" in e.stdout
    except Exception:
        return False


def ensure_ffmpeg(repair):
    if _ffmpeg_ok() and not repair:
        status("Checking FFmpeg", "OK"); return
    FFDIR.mkdir(parents=True, exist_ok=True)
    errors = []
    tmpdir = Path(tempfile.mkdtemp(prefix="dvr_ff_"))
    try:
        for url in CFG["ffmpeg"]["urls"]:
            z = tmpdir / "ffmpeg.zip"
            try:
                say(f"Downloading FFmpeg from {url.split('/')[2]} ...")
                download(url, z, "FFmpeg")
                with zipfile.ZipFile(z) as zf:
                    names = {Path(n).name.lower(): n for n in zf.namelist() if n.lower().endswith(".exe") and "/bin/" in n.lower()}
                    if "ffmpeg.exe" not in names:
                        raise RuntimeError("archive has no bin/ffmpeg.exe")
                    for exe in ("ffmpeg.exe", "ffprobe.exe"):
                        if exe in names:
                            tmp = FFDIR / (exe + ".new")
                            with zf.open(names[exe]) as src, open(tmp, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                            os.replace(tmp, FFDIR / exe)
                if _ffmpeg_ok():
                    break
                errors.append(f"{url}: downloaded build failed verification (no libmp3lame?)")
            except Exception as e:
                errors.append(f"{url}: {e}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if not _ffmpeg_ok():
        raise SetupError("Could not install FFmpeg.\n  " + "\n  ".join(errors),
                         "Check your internet connection/antivirus. Or download a Windows FFmpeg 'essentials' zip manually "
                         "and put ffmpeg.exe (and ffprobe.exe) into the 'ffmpeg' folder.")
    status("Checking FFmpeg", "OK")


def report_gpu(gpu, torch_info, profile):
    if torch_info.get("cuda_available"):
        status("Checking NVIDIA GPU", f"OK ({torch_info.get('name')}, CUDA {torch_info.get('cuda')})")
    elif gpu:
        status("Checking NVIDIA GPU", f"WARNING - {gpu['name']} found (driver {gpu['driver']}) but PyTorch cannot use it")
        say("    CPU mode will still work. For GPU: update the NVIDIA driver (nvidia.com/drivers) and press Repair.")
    elif nvidia_hardware_without_driver():
        status("Checking NVIDIA GPU", "WARNING - NVIDIA hardware found but no driver installed")
        say("    Install the driver from nvidia.com/drivers for GPU speed. CPU mode will work meanwhile.")
    else:
        status("Checking NVIDIA GPU", "not found (CPU mode will be used - that is fine)")


def selftest(repair):
    model = CFG["demucs"]["model"]
    stamp = DATA_DIR / "selftest.json"
    try:
        if not repair and json.loads(stamp.read_text())["model"] == model:
            status("Verifying Demucs separation", "OK (verified earlier)"); return
    except Exception:
        pass
    say(f"Verifying Demucs with a test file (downloads the '{model}' model, ~80 MB, on first run)...")
    work = TEMP / "selftest"
    shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
    wav = work / "selftest.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100)
        frames = bytearray()
        for i in range(44100 * 3):
            s = int(9000 * math.sin(2 * math.pi * 220 * i / 44100) + 4000 * math.sin(2 * math.pi * 880 * i / 44100))
            frames += struct.pack("<hh", s, s)
        w.writeframes(bytes(frames))
    env = os.environ.copy()
    env.update(TORCH_HOME=str(MODELS), PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    if (FFDIR / "ffmpeg.exe").exists():
        env["PATH"] = str(FFDIR) + os.pathsep + env.get("PATH", "")
    rc, out = run([VENV_PY, "-m", "demucs.separate", f"--two-stems={CFG['demucs']['two_stems']}", "-n", model, "-d", "cpu",
                   "-o", work / "out", wav], env=env)
    res = work / "out" / model / "selftest"
    ok = rc == 0 and (res / "vocals.wav").exists() and (res / "no_vocals.wav").exists()
    shutil.rmtree(work, ignore_errors=True)
    if not ok:
        hint = "See logs\\setup.log."
        low = out.lower()
        if any(k in low for k in ("urlopen", "connection", "timed out", "getaddrinfo")):
            hint = "The model download failed. Check your internet connection and try the setup again."
        elif "no module named" in low:
            hint = "A package is missing. Press Repair."
        raise SetupError(f"The Demucs test run failed (exit code {rc}).", hint)
    DATA_DIR.mkdir(exist_ok=True)
    stamp.write_text(json.dumps({"model": model, "time": time.time()}))
    status("Verifying Demucs separation", "OK")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--cpu", action="store_true", help="install the CPU build of PyTorch")
    g.add_argument("--gpu", action="store_true", help="install a CUDA build of PyTorch even if no GPU was detected")
    ap.add_argument("--repair", action="store_true", help="reinstall everything")
    args = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    for d in (DATA_DIR, LOGS_DIR, TEMP, MODELS, FFDIR):
        d.mkdir(parents=True, exist_ok=True)
    say(f"--- setup started {time.strftime('%Y-%m-%d %H:%M:%S')} ---")
    FLAG.unlink(missing_ok=True)
    try:
        check_python()
        gpu = detect_nvidia()
        profile = choose_profile(args, gpu)
        if args.repair or not (DATA_DIR / "selftest.json").exists():  # only before a real install
            check_disk(profile != "cpu")
        ensure_vc_runtime()
        ensure_venv(args.repair)
        torch_info = ensure_torch(profile, args.repair)
        ensure_packages(args.repair)
        ensure_ffmpeg(args.repair)
        report_gpu(gpu, torch_info, profile)
        selftest(args.repair)
        FLAG.write_text(json.dumps({"torch": torch_info.get("torch"), "profile": profile, "time": time.time()}))
        say("\nSetup complete.")
        return 0
    except SetupError as e:
        say(f"\nERROR: {e}")
        if e.hint:
            say(f"HOW TO FIX: {e.hint}")
        say(f"(Log file: {LOG_FILE})")
        return 1
    except KeyboardInterrupt:
        say("\nSetup cancelled. Try the setup again to resume."); return 130
    except Exception:
        say("\nUNEXPECTED ERROR:\n" + traceback.format_exc())
        say("Please check logs\\setup.log and try the setup again."); return 1


if __name__ == "__main__":
    sys.exit(main())
