# mcp-geo-search-experiment

Measures whether the **geographic location of an MCP client** changes what remote MCP search tools return.
The same frozen set of servers, tools and queries is called from two vantage points (Sweden and USA) and the raw responses are compared afterwards.

## How to run it (for every collaborator)

Requirements: macOS or Linux, Python 3.9 or newer (standard library only, nothing to install), about 10 GB free disk per round, and a normal internet connection from your real location.

```bash
git clone https://github.com/pooryousefshahrooz/mcp-geo-search-experiment.git
cd mcp-geo-search-experiment

cp location.conf.example location.conf     # 1. create your config
nano location.conf                         # 2. set LOCATION, COUNTRY, CITY, NETWORK_TYPE
bash run.sh                                # 3. run
```

`location.conf` is git-ignored, so your settings never conflict with `git pull`.

| Setting | Meaning |
|---|---|
| `LOCATION` | **Required.** Becomes the results folder: `results/<LOCATION>/`. Letters, digits, `_`, `-`. Example: `USA_NewYork`, `Sweden_Stockholm`. |
| `COUNTRY`, `CITY` | Where you physically are (for example `US`, `New York`). Stored with your results. |
| `NETWORK_TYPE` | `home`, `university`, `mobile`, `cloud` or `vpn`. Use a VPN only if the VPN exit is the location you want to measure. |
| `ROUNDS` | Number of rounds to run (default 1). One round is 4 repeats of everything. |
| `START_AT_UTC` | Optional. Start at the first 30-minute UTC slot at or after this time (for example `2026-12-05T10:00:00Z`). Collaborators who use the same value run in sync, so their rounds can be paired. |
| `NOTES` | Optional free text stored with your results. |

You can also skip the file for a quick run: `bash run.sh USA_Boston` uses that location name and the other values from `location.conf` (if present).

While it runs:
- A round takes about 2 to 2.5 hours and about 1.6 GB.
- Keep the computer plugged in, awake and the lid open. `run.sh` uses `caffeinate` on macOS, but a closed lid still interrupts the run, and that round should then be discarded.
- First a verification and a smoke test run (1 to 2 minutes). If the smoke test fails, nothing is started and the error is printed.
- Ctrl-C stops the run. A round that did not finish has no `COMPLETE` file. Do not use such a round.

## Sharing your results

Results are large, so they are not committed to git. When finished:

```bash
zip -r results_<LOCATION>.zip results/<LOCATION>
```

Send the zip to the project owner. Include only round folders that contain a `COMPLETE` file.

## What it does

| Item | Value |
|---|---|
| MCP endpoints (servers) | 8,215 on 7,931 hosts |
| Search tools | 9,419 |
| Queries | 30 (10 implicit local, 10 potentially geo-sensitive, 10 location-independent factual) |
| Calls per repeat | 282,570 |
| Repeats per round | 4 |

- Protocol: MCP Streamable HTTP (`initialize`, `notifications/initialized`, `tools/call`), JSON or SSE responses.
- Queries come unchanged from published datasets (Kliman-Silver 2015, Cozza 2019, Hannak 2013). No LLM is used anywhere. Query arguments are filled mechanically from each tool's schema.
- Servers needing authentication or payment, unreachable servers and rate-limited servers are recorded as skips or errors. They are retried in every repeat.
- Tools are tagged with a heuristic group (`general_web_search`, `shopping_specialized`, `local_specialized`, `other_domain_or_unspecified`) so specialised tools can be analysed separately.

## Frozen inputs (do not edit)

`frozen/targets.json` and `frozen/queries.csv` are checked against hashes in `frozen/FREEZE_INFO.json` before every run. If they differ, the run refuses to start. Editing them would make the USA and Sweden runs incomparable.

## Output layout

```
results/<LOCATION>/
  location_info.json     your location.conf settings + python/platform
  scheduler.log
  <UTC slot, e.g. 20261202T100000Z>/
    meta.json            run metadata (host, python, settings, start/finish)
    summary.json         outcome counts per repeat
    progress.json        live progress while running
    calls_r1..r4.jsonl.gz  one record per call (ts, endpoint, tool, query, args, status, outcome, latency, body_sha, ...)
    bodies.jsonl.gz      complete raw responses, de-duplicated by sha (body_sha in calls files points here)
    COMPLETE             written only when the round finished all 4 repeats
```

## Notes

- Disk guard: a round is not started with less than 3 GB free, and stops with a marker if disk runs low.
- `scripts/` contains the client (`mcpclient.py`), the round runner (`measure.py`), the scheduler, the smoke test and the freeze verifier.
- The server list is a snapshot from 2026-11-09, so some servers may have changed since.
