from __future__ import annotations
import os
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.audio.ffmpeg import decode_to_wav, find_ffmpeg, mix_to_mp3
from app.audio.tags import read_tags, tag_mp3, tag_wav
from app.config import CONFIG
from app.separation.runner import DemucsFailure, DemucsRunner, explain_failure, is_oom
from app.utils.disk import fmt_size, free_bytes
from app.utils.errors import Cancelled, ProcessingError
from app.utils.filenames import OutputSet
from app.utils.logs import prune_old
from app.utils.paths import LOGS_DIR, TEMP_DIR, ensure_dirs

SUPPORTED = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aiff", ".aif"}
GB = 1024 ** 3

Emit = Callable[..., None]


@dataclass
class JobRequest:
    input_path: Path
    output_dir: Path
    device: str            # "cuda" or "cpu"
    vocal_percent: int     # 0..100
    outputs: OutputSet
    save: tuple = ("vocals", "no_vocals", "reduced")  # which of the three files to keep
    keep_tags: bool = True  # copy tags, lyrics and cover art to the outputs
    keep_temp: bool = False  # keep temp files if the job fails


def _validate(req: JobRequest) -> None:
    p = req.input_path
    if not p.is_file():
        raise ProcessingError("File not found", f"The selected audio file no longer exists:\n{p}")
    if p.suffix.lower() not in SUPPORTED:
        raise ProcessingError("Unsupported audio format",
                              f"'{p.suffix}' is not supported. Supported: " + ", ".join(sorted(SUPPORTED)))
    try:
        with open(p, "rb") as f:
            f.read(1)
    except PermissionError:
        raise ProcessingError("Permission denied", f"Cannot read the file:\n{p}")
    if req.device not in ("cuda", "cpu"):
        raise ProcessingError("Invalid device", f"Unknown device '{req.device}'.")
    out = req.output_dir
    try:
        out.mkdir(parents=True, exist_ok=True)
        probe = out / f".write_test_{os.getpid()}"
        probe.write_bytes(b"x")
        probe.unlink()
    except OSError as e:
        raise ProcessingError("Output folder unavailable",
                              f"Cannot write to:\n{out}\n\n{e}\n\nChoose a different output folder.")


def _atomic_copy(src: Path, dst: Path) -> None:
    part = dst.with_name(dst.name + ".part")
    try:
        shutil.copyfile(src, part)
        os.replace(part, dst)
    except PermissionError:
        part.unlink(missing_ok=True)
        raise ProcessingError("Permission denied", f"Cannot write '{dst.name}'. It may be open in another program.")
    except OSError as e:
        part.unlink(missing_ok=True)
        if e.errno == 28:
            raise ProcessingError("Disk full", "Not enough free space in the output folder.")
        raise ProcessingError("Could not write output", f"{dst}\n\n{e}")


def run_job(req: JobRequest, emit: Emit, cancel: threading.Event) -> dict:
    ensure_dirs()
    prune_old()
    t0 = time.time()
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise ProcessingError("FFmpeg not found", "Press Repair on the Setup page.")
    _validate(req)
    if free_bytes(TEMP_DIR) < 1 * GB:
        raise ProcessingError("Not enough disk space", f"Only {fmt_size(free_bytes(TEMP_DIR))} free on the drive used "
                              "for temporary files. At least 1 GB is needed (more for long songs).")

    job_dir = Path(tempfile.mkdtemp(prefix=f"job_{time.strftime('%Y%m%d_%H%M%S')}_", dir=TEMP_DIR))
    log_path = job_dir / "job.log"
    logf = open(log_path, "a", encoding="utf-8")
    success = False
    saved_log = None

    def log(msg: str) -> None:
        logf.write(msg + "\n")
        logf.flush()
        emit("log", text=msg)

    def check_cancel() -> None:
        if cancel.is_set():
            raise Cancelled()

    try:
        sr = CONFIG["export"]["sample_rate"]
        log(f"Input: {req.input_path}")
        log(f"Device: {req.device}   Vocal volume: {req.vocal_percent}%")

        # 1) decode
        emit("status", text="Reading and decoding audio...")
        emit("progress", value=0.01)
        wav = job_dir / "input.wav"
        decode_to_wav(ffmpeg, req.input_path, wav, cancel, sr)
        wav_size = wav.stat().st_size
        log(f"Decoded WAV: {fmt_size(wav_size)}")
        need_tmp, need_out = 4 * wav_size + 200 * 1024 ** 2, 3 * wav_size + 100 * 1024 ** 2
        if free_bytes(TEMP_DIR) < need_tmp:
            raise ProcessingError("Not enough disk space", f"Demucs needs about {fmt_size(need_tmp)} of temporary "
                                  f"space but only {fmt_size(free_bytes(TEMP_DIR))} is free.")
        if free_bytes(req.output_dir) < need_out:
            raise ProcessingError("Not enough disk space", f"The output folder needs about {fmt_size(need_out)} "
                                  f"but only {fmt_size(free_bytes(req.output_dir))} is free.")
        emit("progress", value=0.05)
        check_cancel()

        # 2) Demucs
        dev_name = "GPU (CUDA)" if req.device == "cuda" else "CPU"
        emit("status", text=f"Separating vocals with Demucs on {dev_name}...")
        runner = DemucsRunner(cancel)
        out_dir = job_dir / "demucs_out"

        def on_prog(frac: float) -> None:
            emit("progress", value=0.05 + 0.80 * frac)
            emit("status", text=f"Separating vocals with Demucs on {dev_name}... {int(frac * 100)}%")

        segment = None
        for attempt in (1, 2):
            try:
                stems = runner.run(wav, out_dir, req.device, log, on_prog, segment)
                break
            except DemucsFailure as f:
                retry_seg = CONFIG["demucs"].get("oom_retry_segment")
                if attempt == 1 and req.device == "cuda" and is_oom(f) and retry_seg:
                    log(f"GPU out of memory - retrying with --segment {retry_seg}")
                    emit("status", text="GPU out of memory - retrying with smaller chunks...")
                    shutil.rmtree(out_dir, ignore_errors=True)
                    segment = retry_seg
                    continue
                raise explain_failure(f, req.device)
        check_cancel()
        wav.unlink(missing_ok=True)

        # 3) export stems
        emit("status", text="Saving separated stems...")
        emit("progress", value=0.87)
        tags = None
        if req.keep_tags:
            try:
                tags = read_tags(ffmpeg, req.input_path, job_dir, cancel)
                for name, key in (("vocals.wav", "vocals"), ("no_vocals.wav", "no_vocals")):
                    if key in req.save:
                        tag_wav(stems / name, tags)
            except Cancelled:
                raise
            except Exception as e:  # tags are a bonus: never lose the audio over them
                log(f"Could not copy the tags: {e}")

        if "vocals" in req.save:
            _atomic_copy(stems / "vocals.wav", req.outputs.vocals)
        check_cancel()
        if "no_vocals" in req.save:
            _atomic_copy(stems / "no_vocals.wav", req.outputs.no_vocals)
        check_cancel()

        # 4) mix
        if "reduced" in req.save:
            emit("status", text=f"Mixing final MP3 (instrumental + vocals x {req.vocal_percent}%)...")
            emit("progress", value=0.92)
            part = req.outputs.reduced.with_name(req.outputs.reduced.name + ".part")
            try:
                mix_to_mp3(ffmpeg, stems / "no_vocals.wav", stems / "vocals.wav", part, req.vocal_percent, cancel,
                           CONFIG["export"]["mp3_bitrate"], sr)
                if tags:
                    try:
                        tag_mp3(part, tags)
                    except OSError as e:
                        log(f"Could not copy the tags to the MP3: {e}")
                os.replace(part, req.outputs.reduced)
            except PermissionError:
                raise ProcessingError("Permission denied", f"Cannot write '{req.outputs.reduced.name}'. "
                                      "It may be open in another program.")
            finally:
                part.unlink(missing_ok=True)

        lyrics = req.input_path.with_suffix(".lrc")  # timed lyrics stored next to the song
        if req.keep_tags and lyrics.is_file():
            for key in req.save:
                copy = getattr(req.outputs, key).with_suffix(".lrc")
                try:
                    if not copy.exists():
                        shutil.copyfile(lyrics, copy)
                except OSError as e:
                    log(f"Could not copy the .lrc lyrics: {e}")
        emit("progress", value=1.0)
        success = True
        log("Done.")
        saved = [str(getattr(req.outputs, key)) for key in ("vocals", "no_vocals", "reduced") if key in req.save]
        return {"outputs": saved, "seconds": time.time() - t0}

    except Cancelled:
        success = True  # nothing to investigate, so always clean up
        raise
    except Exception as e:
        logf.write(f"\nFAILED: {e!r}\n")
        logf.flush()
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            saved_log = LOGS_DIR / f"{job_dir.name}.log"
            shutil.copyfile(log_path, saved_log)
        except OSError:
            saved_log = None
        if isinstance(e, ProcessingError):
            e.log_path = saved_log
        raise
    finally:
        logf.close()
        if success or not req.keep_temp:
            shutil.rmtree(job_dir, ignore_errors=True)
