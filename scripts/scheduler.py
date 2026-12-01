#!/usr/bin/env python3
"""Run rounds on a fixed 30-minute UTC grid until the deadline. Rounds that overrun skip to the next grid slot (both sites stay aligned)."""
import argparse, datetime, time, shutil, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure import Round, load_frozen, HERE
def iso(ts): return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True); ap.add_argument("--deadline", default="2026-12-01T07:00:00+00:00")  # 08:00 Stockholm (CET)
    ap.add_argument("--interval", type=int, default=1800); ap.add_argument("--repeats", type=int, default=4)
    ap.add_argument("--workers", type=int, default=int(os.environ.get("WORKERS", 400))); ap.add_argument("--min-free-gb", type=float, default=3.0)
    a = ap.parse_args()
    deadline = datetime.datetime.fromisoformat(a.deadline).timestamp()
    targets, queries = load_frozen(); root = HERE / "results" / a.label; root.mkdir(parents=True, exist_ok=True)
    log = lambda m: print(datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%SZ"), m, flush=True)
    slot = (int(time.time()) // a.interval + 1) * a.interval
    if deadline <= slot:   # default deadline already passed: run exactly one full round (4 repeats); override with --deadline
        deadline = slot + 1
    log(f"label={a.label} first slot {iso(slot)} deadline {iso(deadline)} tools={len(targets)} queries={len(queries)} repeats={a.repeats}")
    while slot < deadline:
        while time.time() < slot: time.sleep(min(5, max(0.1, slot - time.time())))   # wall-clock wait: survives laptop sleep
        free = shutil.disk_usage(root).free / 1e9
        if free < a.min_free_gb: log(f"STOP: only {free:.1f} GB free (< {a.min_free_gb}); not starting a new round"); break
        out = root / iso(slot)
        if out.exists(): out.rename(root / (iso(slot) + ".incomplete_" + str(int(time.time()))))
        log(f"=== round {iso(slot)} start (free {free:.1f} GB)")
        status = Round(out, a.label, iso(slot), targets, queries, repeats=a.repeats, workers=a.workers, min_free_gb=1.5, log=log).run()
        log(f"=== round {iso(slot)} {status}")
        if status != "COMPLETE" and "disk_low" in status: log("STOP: disk low"); break
        slot = (int(time.time()) // a.interval + 1) * a.interval
    log("scheduler finished")
if __name__ == "__main__": main()
