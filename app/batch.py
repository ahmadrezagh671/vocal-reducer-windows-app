from __future__ import annotations
import logging
import threading
from pathlib import Path

from app.pipeline import SUPPORTED, JobRequest, run_job
from app.utils.errors import Cancelled, ProcessingError
from app.utils.filenames import OutputSet, output_set, safe_stem

log = logging.getLogger(__name__)


def audio_files_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED)


def clashes(source: Path, out_dir: Path, save: tuple) -> list[Path]:
    outs = output_set(out_dir, safe_stem(source.name))
    return [getattr(outs, key) for key in save if getattr(outs, key).exists()]


def plan_outputs(source: Path, out_dir: Path, save: tuple, keep_existing: bool, used: set) -> OutputSet:
    base = safe_stem(source.name)
    stem, n = base, 1
    while True:
        outs = output_set(out_dir, stem)
        if stem.lower() not in used and not (keep_existing and any(getattr(outs, k).exists() for k in save)):
            used.add(stem.lower())
            return outs
        n += 1
        stem = f"{base} ({n})"


def run_batch(items: list, out_dir: Path, device: str, percent: int, save: tuple, keep_existing: bool,
              keep_temp: bool, emit, cancel: threading.Event, keep_tags: bool = True) -> dict:
    used: set = set()
    done = failed = 0
    for index, (item_id, source) in enumerate(items):
        if cancel.is_set():
            raise Cancelled()

        def forward(kind, **data):
            if kind == "progress":
                emit("item", id=item_id, state="working", detail=f"{int(data['value'] * 100)}%")
                data["value"] = (index + data["value"]) / len(items)
            elif kind == "status":
                data["text"] = f"File {index + 1} of {len(items)}: {data['text']}"
            emit(kind, **data)

        emit("item", id=item_id, state="working", detail="0%")
        try:
            outs = plan_outputs(source, out_dir, save, keep_existing, used)
            run_job(JobRequest(source, out_dir, device, percent, outs, save, keep_tags, keep_temp), forward, cancel)
        except Cancelled:
            emit("item", id=item_id, state="cancelled", detail="")
            raise
        except ProcessingError as e:
            failed += 1
            log.error("%s: %s", source, e)
            emit("log", text=f"FAILED {source.name}: {e.title}. {e.message}")
            emit("item", id=item_id, state="failed", detail=f"{e.title}: {e.message}")
        except Exception as e:
            failed += 1
            log.exception("Unexpected error for %s", source)
            emit("log", text=f"FAILED {source.name}: {type(e).__name__}: {e}")
            emit("item", id=item_id, state="failed", detail=f"{type(e).__name__}: {e}")
        else:
            done += 1
            emit("item", id=item_id, state="done", detail="")
    return {"done": done, "failed": failed}
