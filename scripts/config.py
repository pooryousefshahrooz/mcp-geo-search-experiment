#!/usr/bin/env python3
"""Read + validate location.conf (KEY=VALUE lines, '#' comments), write results/<LOCATION>/location_info.json,
and print 'LOCATION<TAB>ROUNDS<TAB>START_AT_UTC' for run.sh. Usage: config.py [location_override]"""
import json, re, sys, datetime, platform
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
KEYS = ["LOCATION", "COUNTRY", "CITY", "NETWORK_TYPE", "ROUNDS", "START_AT_UTC", "NOTES"]
def die(msg): print("CONFIG ERROR: " + msg, file=sys.stderr); sys.exit(1)
conf = {}
f = HERE / "location.conf"
if f.exists():
    for ln in f.read_text().splitlines():
        ln = ln.split(" #")[0].strip() if not ln.strip().startswith("#") else ""
        if "=" in ln:
            k, v = ln.split("=", 1); k = k.strip().upper()
            if k in KEYS: conf[k] = v.strip().strip('"').strip("'")
if len(sys.argv) > 1 and sys.argv[1]: conf["LOCATION"] = sys.argv[1]
loc = conf.get("LOCATION", "")
if not loc:
    die("no location set. Run:  cp location.conf.example location.conf  then edit LOCATION (and COUNTRY, CITY, NETWORK_TYPE) in location.conf")
if not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", loc): die(f"LOCATION '{loc}' must be 2-40 characters: letters, digits, _ or - (it becomes the results folder name)")
if loc.upper().startswith("YOUR") or loc in ("CHANGE_ME", "EXAMPLE"): die("LOCATION still has the placeholder value; set your real location in location.conf")
rounds = conf.get("ROUNDS", "1") or "1"
if not rounds.isdigit() or not (1 <= int(rounds) <= 100): die("ROUNDS must be a whole number from 1 to 100")
start = conf.get("START_AT_UTC", "")
if start:
    try: datetime.datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError: die("START_AT_UTC must look like 2026-12-05T10:00:00Z")
nt = conf.get("NETWORK_TYPE", "").lower()
if nt in ("vpn", "proxy"): print("WARNING: NETWORK_TYPE=%s - results will reflect the VPN exit location, not your physical location." % nt, file=sys.stderr)
if not conf.get("COUNTRY"): print("WARNING: COUNTRY is empty; please set it (e.g. US, SE, DE) so results can be grouped.", file=sys.stderr)
out = HERE / "results" / loc; out.mkdir(parents=True, exist_ok=True)
info = {k: conf.get(k, "") for k in KEYS}; info.update(rounds=int(rounds), written_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), python=platform.python_version(), platform=platform.platform())
(out / "location_info.json").write_text(json.dumps(info, indent=1))
print(f"{loc}\t{rounds}\t{start}")
