from __future__ import annotations
import re
from dataclasses import dataclass
from pathlib import Path

_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_stem(filename: str, max_len: int = 100) -> str:
    stem = Path(filename).stem
    stem = _ILLEGAL.sub("_", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    if not stem:
        stem = "track"
    if stem.upper() in _RESERVED:
        stem = "_" + stem
    return stem[:max_len].strip(" .") or "track"


@dataclass(frozen=True)
class OutputSet:
    stem: str
    vocals: Path
    no_vocals: Path
    reduced: Path

    def all(self) -> list[Path]:
        return [self.vocals, self.no_vocals, self.reduced]


def output_set(directory: Path, stem: str) -> OutputSet:
    return OutputSet(stem, directory / f"{stem}_vocals.wav",
                     directory / f"{stem}_no_vocals.wav",
                     directory / f"{stem}_reduced_vocals.mp3")


def existing_files(outs: OutputSet) -> list[Path]:
    return [p for p in outs.all() if p.exists()]


def unique_output_set(directory: Path, stem: str) -> OutputSet:
    n = 2
    while True:
        cand = output_set(directory, f"{stem} ({n})")
        if not existing_files(cand):
            return cand
        n += 1
