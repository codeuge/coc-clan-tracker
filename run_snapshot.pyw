"""Snapshot + report senza finestra (da eseguire con pythonw.exe dall'Utilità di pianificazione).
L'output va in data/snapshot.log."""

import os
import sys
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)

with open(os.path.join(ROOT, "data", "snapshot.log"), "a", encoding="utf-8") as log:
    sys.stdout = sys.stderr = log
    try:
        from coc_tracker.cli import main
        main(["snapshot", "--report", "report.html"])
    except SystemExit as e:
        if e.code not in (None, 0):
            print(e.code)
    except Exception:
        traceback.print_exc()
