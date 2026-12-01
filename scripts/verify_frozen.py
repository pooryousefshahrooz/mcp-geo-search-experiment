#!/usr/bin/env python3
import json, hashlib, sys
from pathlib import Path
H = Path(__file__).resolve().parent.parent / "frozen"
info = json.load(open(H / "FREEZE_INFO.json"))
for f, want in info["sha256"].items():
    got = hashlib.sha256((H / f).read_bytes()).hexdigest()
    if got != want: sys.exit(f"FROZEN FILE CHANGED: {f}")
print("frozen files verified:", info["n_tools"], "tools,", info["n_endpoints"], "endpoints,", info["n_queries"], "queries")
