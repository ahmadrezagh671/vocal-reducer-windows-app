import json, pathlib, sys
cfg = json.loads((pathlib.Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8"))
mn, mx = tuple(cfg["python"]["min"]), tuple(cfg["python"]["max_exclusive"])
v = sys.version_info[:2]
reason = None
if not (mn <= v < mx):
    reason = f"Python {v[0]}.{v[1]} is not supported (need {mn[0]}.{mn[1]} to 3.{mx[1]-1})"
elif sys.maxsize <= 2**32:
    reason = "32-bit Python (64-bit required)"
else:
    for mod, fix in (("tkinter", "tkinter is missing - re-run the Python installer, choose Modify, and tick 'tcl/tk and IDLE'"),
                     ("venv", "the venv module is missing"), ("ensurepip", "ensurepip is missing (Python installed without pip)")):
        try:
            __import__(mod)
        except Exception:
            reason = fix
            break
if reason:
    sys.stderr.write(reason)
    sys.exit(1)
print(sys.executable)
