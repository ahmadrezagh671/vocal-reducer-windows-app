from __future__ import annotations
import json
from app.utils.paths import CONFIG_FILE, SETTINGS_FILE, DATA_DIR

_DEFAULTS = {
    "demucs": {"model": "htdemucs", "two_stems": "vocals", "shifts": 1, "overlap": 0.25,
               "segment": None, "oom_retry_segment": 4, "jobs": 0},
    "export": {"mp3_bitrate": "256k", "default_vocal_percent": 25, "sample_rate": 44100},
}
MODELS = ("htdemucs", "htdemucs_ft")
BITRATES = ("128k", "192k", "256k", "320k")
SHIFTS = (1, 2, 4)
OUTPUTS = ("vocals", "no_vocals", "reduced")


def _load() -> dict:
    cfg = json.loads(json.dumps(_DEFAULTS))
    try:
        user = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


CONFIG = _load()


def load_settings() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}

    def pick(key, allowed, default):
        if data.get(key) not in allowed:
            data[key] = default

    pick("theme", ("system", "light", "dark"), "system")
    pick("device", ("cuda", "cpu"), "cuda")
    pick("existing", ("ask", "keep", "overwrite"), "ask")
    pick("model", MODELS, CONFIG["demucs"]["model"])
    pick("bitrate", BITRATES, CONFIG["export"]["mp3_bitrate"])
    pick("shifts", SHIFTS, CONFIG["demucs"]["shifts"])
    for key in ("open_when_done", "verbose", "keep_temp"):
        data[key] = data.get(key) is True
    saved = data.get("outputs")
    data["keep_tags"] = data.get("keep_tags") is not False  # on unless switched off
    data["outputs"] = [o for o in OUTPUTS if isinstance(saved, list) and o in saved] or list(OUTPUTS)
    percent = data.get("vocal_percent", CONFIG["export"]["default_vocal_percent"])
    data["vocal_percent"] = max(0, min(100, int(percent))) if isinstance(percent, (int, float)) else 25
    if not isinstance(data.get("output_dir", ""), str):
        data.pop("output_dir")
    return data


def apply_settings(settings: dict) -> None:
    CONFIG["demucs"].update(model=settings["model"], shifts=settings["shifts"])
    CONFIG["export"]["mp3_bitrate"] = settings["bitrate"]


def save_settings(data: dict) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
