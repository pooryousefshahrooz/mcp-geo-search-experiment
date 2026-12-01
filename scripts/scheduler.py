#!/usr/bin/env python3
"""Run measurement rounds on a fixed 30-minute UTC grid. Stops after --rounds rounds, or at --deadline if given.
Rounds that overrun skip to the next grid slot, so sites that use the same --start-at stay aligned."""
import argparse, datetime, time, shutil, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure import Round, load_frozen, HERE
def iso(ts): return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True); ap.add_argument("--deadline", default=None, help="ISO UTC time; if given, keep running rounds until then (overrides --rounds)")
    ap.add_argument("--rounds", type=int, default=1); ap.add_argument("--start-at", default=None, help="ISO UTC time; first round starts on the first 30-min grid slot at/after this time")
    ap.add_argument("--interval", type=int, default=1800); ap.add_argument("--repeats", type=int, default=4)
    ap.add_argument("--workers", type=int, default=int(os.environ.get("WORKERS", 400))); ap.add_argument("--min-free-gb", type=float, default=3.0)
    a = ap.parse_args()
    def ts(x):   # ISO time; a time without zone is taken as UTC
        d = datetime.datetime.fromisoformat(x.strip().replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).timestamp()
    deadline = ts(a.deadline) if a.deadline else None
    targets, queries = load_frozen(); root = HERE / "results" / a.label; root.mkdir(parents=True, exist_ok=True)
    log = lambda m: print(datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%SZ"), m, flush=True)
    earliest = max(time.time(), ts(a.start_at)) if a.start_at else time.time()
    grid = lambda t: -(-int(t) // a.interval) * a.interval     # first grid slot >= t
    slot = grid(earliest) if a.start_at else (int(earliest) // a.interval + 1) * a.interval
    n_done = 0
    log(f"label={a.label} first slot {iso(slot)} " + (f"deadline {iso(deadline)}" if deadline else f"rounds={a.rounds}") + f" tools={len(targets)} queries={len(queries)} repeats={a.repeats}")
    while (slot < deadline) if deadline else (n_done < a.rounds):
        while time.time() < slot: time.sleep(min(5, max(0.1, slot - time.time())))   # wall-clock wait: survives laptop sleep
        free = shutil.disk_usage(root).free / 1e9
        if free < a.min_free_gb: log(f"STOP: only {free:.1f} GB free (< {a.min_free_gb}); not starting a new round"); break
        out = root / iso(slot)
        if out.exists(): out.rename(root / (iso(slot) + ".incomplete_" + str(int(time.time()))))
        log(f"=== round {iso(slot)} start (free {free:.1f} GB)")
        status = Round(out, a.label, iso(slot), targets, queries, repeats=a.repeats, workers=a.workers, min_free_gb=1.5, log=log).run()
        log(f"=== round {iso(slot)} {status}"); n_done += 1
        if status != "COMPLETE" and "disk_low" in status: log("STOP: disk low"); break
        slot = (int(time.time()) // a.interval + 1) * a.interval
    log("scheduler finished")
if __name__ == "__main__": main()
