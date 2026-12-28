import subprocess, sys, tempfile, threading, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
from app import pipeline
from app.audio.ffmpeg import find_ffmpeg, build_mix_filter
from app.separation import runner
from app.utils.errors import Cancelled
from app.utils.filenames import safe_stem, output_set, unique_output_set
from app.utils.paths import TEMP_DIR

FF = str(find_ffmpeg())
def ff(*a): subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", *a], check=True)

# --- filenames
assert safe_stem('a<b>:"c"|?*.mp3') == "a_b___c____"
assert safe_stem("CON.mp3") == "_CON" and safe_stem("...mp3") != "" and safe_stem("x"*300+".mp3") == "x"*100
assert build_mix_filter(25, True).count("0.2500") == 1

tmp = Path(tempfile.mkdtemp())
src = tmp / "My Song (live).mp3"
ff("-f", "lavfi", "-i", "sine=f=220:d=4", "-f", "lavfi", "-i", "sine=f=880:d=4", "-filter_complex",
   "[0:a]volume=0.3[a];[1:a]volume=0.3[b];[a][b]amix=inputs=2:normalize=0,pan=stereo|c0=c0|c1=c0", "-c:a", "libmp3lame", str(src))

class FakeRunner:
    def __init__(self, cancel): self.cancel = cancel
    def run(self, wav, out, device, log, prog, segment=None):
        d = runner.stems_dir(out, wav); d.mkdir(parents=True)
        ff("-f", "lavfi", "-i", "sine=f=880:d=4,volume=0.3", "-ac", "2", "-ar", "44100", str(d / "vocals.wav"))
        ff("-f", "lavfi", "-i", "sine=f=220:d=4,volume=0.3", "-ac", "2", "-ar", "44100", str(d / "no_vocals.wav"))
        for f in (0.5, 1.0): prog(f)
        return d
pipeline.DemucsRunner = FakeRunner

def amp(path, freq):
    wav = tmp / "d.wav"; ff("-i", str(path), "-ac", "1", "-ar", "44100", str(wav))
    with wave.open(str(wav)) as w: x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float)
    x = x[44100:44100 * 3]; t = np.arange(len(x)) / 44100
    return abs(np.sum(x * np.exp(-2j * np.pi * freq * t))) * 2 / len(x)

out = tmp / "out"
for pct in (25, 0, 100):
    outs = output_set(out, f"{safe_stem(src.name)}{pct}")
    ev = []
    res = pipeline.run_job(pipeline.JobRequest(src, out, "cpu", pct, outs), lambda k, **kw: ev.append(k), threading.Event())
    assert all(p.exists() and p.stat().st_size > 1000 for p in outs.all()), outs
    inst, voc = amp(outs.reduced, 220), amp(outs.reduced, 880)
    ref_i, ref_v = amp(outs.no_vocals, 220), amp(outs.vocals, 880)
    print(f"{pct}%: instrumental ratio {inst/ref_i:.3f} (want 1), vocals ratio {voc/ref_v:.3f} (want {pct/100})")
    assert abs(inst / ref_i - 1) < 0.08 and abs(voc / ref_v - pct / 100) < 0.05 + 0.0
    assert not list(out.glob("*.part"))
assert not list(TEMP_DIR.glob("job_*")), "temp not cleaned"
print("bitrate:", subprocess.run([FF, "-hide_banner", "-i", str(outs.reduced)], capture_output=True, text=True).stderr.split("bitrate:")[-1].split("\n")[0].strip())

# unique naming
assert "(2)" in unique_output_set(out, safe_stem(src.name) + "25").stem

# cancel
ev = threading.Event(); ev.set()
try:
    pipeline.run_job(pipeline.JobRequest(src, out, "cpu", 25, output_set(out, "cx")), lambda *a, **k: None, ev); raise SystemExit("no cancel")
except Cancelled: pass
assert not list(TEMP_DIR.glob("job_*"))

# invalid file
bad = tmp / "bad.mp3"; bad.write_bytes(b"not audio at all" * 100)
try:
    pipeline.run_job(pipeline.JobRequest(bad, out, "cpu", 25, output_set(out, "bad")), lambda *a, **k: None, threading.Event()); raise SystemExit("no error")
except Exception as e: print("invalid file ->", getattr(e, "title", e))
# batch: same names never collide, one bad file does not stop the rest, unselected outputs are not written
from app.batch import run_batch
(tmp / "x").mkdir(); twin = tmp / "x" / src.name; twin.write_bytes(src.read_bytes())
b = tmp / "batch"; events = []
result = run_batch([(1, src), (2, bad), (3, twin)], b, "cpu", 25, ("reduced",), False, False,
                   lambda k, **kw: events.append((k, kw)), threading.Event())
assert result == {"done": 2, "failed": 1}, result
assert sorted(p.name for p in b.iterdir()) == ["My Song (live) (2)_reduced_vocals.mp3", "My Song (live)_reduced_vocals.mp3"]
assert max(kw["value"] for k, kw in events if k == "progress") <= 1
assert not list(TEMP_DIR.glob("job_*"))
print("ALL TESTS PASSED")
