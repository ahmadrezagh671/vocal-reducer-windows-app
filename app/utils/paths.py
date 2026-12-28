from __future__ import annotations
import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # True when running as the built .exe
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
LOGS_DIR = ROOT / "logs"
TEMP_DIR = ROOT / "temp"
MODELS_DIR = ROOT / "models"
FFMPEG_DIR = ROOT / "ffmpeg"
ASSETS_DIR = ROOT / "assets"
# The .exe saves to the user's Music folder; running from source saves next to the code.
DEFAULT_OUTPUT = Path.home() / "Music" / "Vocal Reducer App" if FROZEN else ROOT / "output"
CONFIG_FILE = ROOT / "config.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
SETUP_FLAG = DATA_DIR / "setup_complete.flag"

IS_WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW


def env_python() -> Path:
    if os.environ.get("DVR_PYTHON"):
        return Path(os.environ["DVR_PYTHON"])
    return ROOT / "env" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def child_env() -> dict:
    env = os.environ.copy()
    for key in ("TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    return env


def ensure_dirs() -> None:
    for d in (DATA_DIR, LOGS_DIR, TEMP_DIR, MODELS_DIR):
        d.mkdir(parents=True, exist_ok=True)
