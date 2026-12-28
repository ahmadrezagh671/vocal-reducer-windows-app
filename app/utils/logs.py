from __future__ import annotations
import logging
import logging.handlers
import shutil
import time
from app.utils.paths import LOGS_DIR, TEMP_DIR


def setup_logging() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOGS_DIR / "app.log", maxBytes=1_000_000,
                                                   backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def prune_old(max_job_age_h: int = 24, max_log_age_days: int = 14) -> None:
    now = time.time()
    if TEMP_DIR.exists():
        for p in TEMP_DIR.glob("job_*"):
            try:
                if now - p.stat().st_mtime > max_job_age_h * 3600:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass
    if LOGS_DIR.exists():
        for p in LOGS_DIR.glob("job_*.log"):
            try:
                if now - p.stat().st_mtime > max_log_age_days * 86400:
                    p.unlink()
            except OSError:
                pass
