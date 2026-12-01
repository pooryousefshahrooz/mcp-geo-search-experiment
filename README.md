# mcp-geo-search-experiment

Measures whether the **geographic location of an MCP client** changes what remote MCP search tools return.
The same frozen set of servers, tools and queries is called from two vantage points (Sweden and USA) and the raw responses are compared afterwards.

## What you need to do (USA side)

Requirements: macOS or Linux, Python 3.9 or newer (standard library only, nothing to install), about 10 GB free disk, a normal internet connection from your real location (**no VPN**).

```bash
cd mcp-geo-search-experiment
bash run.sh USA
```

- Keep the laptop **plugged in, awake and the lid open** for the whole run (about 2 to 2.5 hours per round). `run.sh` uses `caffeinate` on macOS, but a closed lid still interrupts the run.
- First a verification and a smoke test run (1 to 2 minutes). If the smoke test fails, nothing is started and the error is printed.
- Then one measurement round runs: 4 repeats over all servers, about 1.1 million tool calls, about 1.6 GB of output.
- To run several rounds, add `--deadline <UTC time>` to the `scheduler.py` line in `run.sh`, for example `--deadline 2026-12-02T07:00:00+00:00`. Rounds start on a fixed 30-minute UTC grid; a round that overruns skips to the next slot.
- You can stop with Ctrl-C. Output already written is kept; an interrupted round is marked `INCOMPLETE_*`.

When it finishes, send back the results folder:

```bash
zip -r USA_results.zip results/USA
```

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
results/USA/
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
