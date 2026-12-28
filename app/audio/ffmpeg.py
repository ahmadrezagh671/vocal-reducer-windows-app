from __future__ import annotations
import os
import shutil
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path

from app.utils.errors import Cancelled, ProcessingError
from app.utils.paths import FFMPEG_DIR, NO_WINDOW


def find_ffmpeg() -> Path | None:
    cands = []
    if os.environ.get("DVR_FFMPEG"):
        cands.append(Path(os.environ["DVR_FFMPEG"]))
    cands += [FFMPEG_DIR / "ffmpeg.exe", FFMPEG_DIR / "ffmpeg"]
    for c in cands:
        if c.is_file():
            return c
    w = shutil.which("ffmpeg")
    return Path(w) if w else None


def _run(cmd: list, cancel: threading.Event) -> tuple[int, str]:
    proc = subprocess.Popen([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    chunks: list[bytes] = []
    t = threading.Thread(target=lambda: chunks.append(proc.stderr.read()), daemon=True)
    t.start()
    while proc.poll() is None:
        if cancel.is_set():
            proc.kill()
            proc.wait()
            raise Cancelled()
        time.sleep(0.1)
    t.join(5)
    return proc.returncode, b"".join(chunks).decode("utf-8", "replace").strip()


_BASE = ["-hide_banner", "-loglevel", "error", "-nostdin", "-y"]


def decode_to_wav(ffmpeg: Path, src: Path, dst: Path, cancel: threading.Event, sample_rate: int = 44100) -> None:
    rc, err = _run([ffmpeg, *_BASE, "-i", src, "-vn", "-map", "0:a:0", "-ac", "2", "-ar", sample_rate,
                    "-c:a", "pcm_s16le", dst], cancel)
    if rc != 0 or not dst.exists():
        low = err.lower()
        if "matches no streams" in low or "does not contain any stream" in low:
            raise ProcessingError("No audio found", f"'{src.name}' does not contain an audio stream.")
        if "invalid data" in low or "could not find codec" in low or "moov atom not found" in low:
            raise ProcessingError("Invalid or unsupported audio file",
                                  f"FFmpeg could not read '{src.name}'. The file may be corrupted or in an "
                                  f"unsupported format.\n\nFFmpeg said: {err[-300:]}")
        if "permission denied" in low:
            raise ProcessingError("Permission denied", f"Cannot read '{src}'. Check the file permissions.")
        raise ProcessingError("Audio decoding failed", f"FFmpeg failed (code {rc}).\n\n{err[-500:]}")


@lru_cache(maxsize=4)
def _amix_has_normalize(ffmpeg: str) -> bool:
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-h", "filter=amix"], capture_output=True, text=True,
                           timeout=20, creationflags=NO_WINDOW)
        return "normalize" in (r.stdout + r.stderr)
    except Exception:
        return False


# instrumental + vocals * percent, then a limiter to avoid clipping
def build_mix_filter(percent: int, has_normalize: bool) -> str:
    gain = max(0, min(100, percent)) / 100.0
    if has_normalize:
        mix = "amix=inputs=2:duration=longest:normalize=0"
    else:  # older FFmpeg: amix scales by 1/2, so undo it
        mix = "amix=inputs=2:duration=longest:dropout_transition=0,volume=2"
    return f"[1:a]volume={gain:.4f}[v];[0:a][v]{mix},alimiter=limit=0.98:level=0[out]"


def mix_to_mp3(ffmpeg: Path, no_vocals: Path, vocals: Path, dst: Path, percent: int,
               cancel: threading.Event, bitrate: str = "256k", sample_rate: int = 44100) -> None:
    flt = build_mix_filter(percent, _amix_has_normalize(str(ffmpeg)))
    rc, err = _run([ffmpeg, *_BASE, "-i", no_vocals, "-i", vocals, "-filter_complex", flt, "-map", "[out]",
                    "-c:a", "libmp3lame", "-b:a", bitrate, "-ar", sample_rate, "-f", "mp3", dst], cancel)
    if rc != 0 or not dst.exists():
        if "libmp3lame" in err.lower() and "unknown encoder" in err.lower():
            raise ProcessingError("FFmpeg lacks MP3 support",
                                  "This FFmpeg build has no libmp3lame encoder. Press Repair on the Setup page "
                                  "to download a compatible build.")
        if "no space left" in err.lower():
            raise ProcessingError("Disk full", "There is not enough free space to write the MP3.")
        raise ProcessingError("Mixing failed", f"FFmpeg failed while creating the final MP3 (code {rc}).\n\n{err[-500:]}")
