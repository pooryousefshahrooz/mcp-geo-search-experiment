#!/usr/bin/env python3
"""Freeze targets (servers/tools/arguments) and queries. Run once by the experimenter; the ZIP ships the frozen files."""
import csv, json, re, hashlib, shutil, collections, datetime, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
SRC = HERE.parent / "mcp_servers" / "search_tool_targets.csv"
QSRC = HERE.parent / "queries_pilot.csv"
GENERAL = re.compile(r"^(web[_-]?search|search[_-]?web|websearch|internet[_-]?search|google[_-]?search|search[_-]?internet|search[_-]?engine|brave[_-]?(web[_-]?)?search|tavily[_-]?search|exa[_-]?search|serp|duckduckgo[_-]?search|bing[_-]?search|search[_-]?the[_-]?web|web[_-]?query|search[_-]?all)$", re.I)
SHOP = re.compile(r"product|shop|store|price|buy|deal|catalog|item|marketplace|commerce|coupon|retail|merchant|sku", re.I)
LOCAL = re.compile(r"nearby|local|place|restaurant|business|hotel|location|\bmap|poi|venue|locator|directions|civic|real_?estate|propert|rental|housing|food|cafe", re.I)
def group(tool, dom):
    if GENERAL.match(tool): return "general_web_search"
    if SHOP.search(tool) or dom == "shopping": return "shopping_specialized"
    if LOCAL.search(tool): return "local_specialized"
    return "other_domain_or_unspecified"
def main():
    rows = list(csv.DictReader(open(SRC)))
    tg = []
    for r in rows:
        tg.append({"endpoint": r["endpoint"], "host": r["host"], "tool": r["tool"], "query_arg": r["query_arg"],
                   "fixed_args": json.loads(r["fixed_other_args"]), "plan_domain": r["plan_domain"],
                   "tool_group": group(r["tool"], r["plan_domain"])})
    tg.sort(key=lambda t: (t["endpoint"], t["tool"]))
    (HERE / "frozen").mkdir(exist_ok=True)
    json.dump(tg, open(HERE / "frozen" / "targets.json", "w"), indent=0)
    shutil.copyfile(QSRC, HERE / "frozen" / "queries.csv")   # byte-identical copy
    h = {f: hashlib.sha256((HERE / "frozen" / f).read_bytes()).hexdigest() for f in ("targets.json", "queries.csv")}
    qs = list(csv.DictReader(open(HERE / "frozen" / "queries.csv")))
    info = {"frozen_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "n_tools": len(tg), "n_endpoints": len({t["endpoint"] for t in tg}),
            "n_hosts": len({t["host"] for t in tg}), "n_queries": len(qs), "calls_per_repeat": len(tg) * len(qs),
            "tool_groups": dict(collections.Counter(t["tool_group"] for t in tg)), "sha256": h,
            "tool_group_note": "heuristic from tool name + plan domain; no LLM; analysis may refine"}
    json.dump(info, open(HERE / "frozen" / "FREEZE_INFO.json", "w"), indent=1)
    print(json.dumps(info, indent=1))
if __name__ == "__main__": main()
