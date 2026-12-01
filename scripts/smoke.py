#!/usr/bin/env python3
"""Smoke test: (1) protocol/storage self-test against a local mock MCP server, (2) tiny live sample of the frozen endpoints."""
import json, threading, http.server, random, gzip, sys, time, shutil, datetime, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure import Round, load_frozen, HERE
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}"); m = b.get("method"); i = b.get("id")
        def send(code, ctype, body, extra=None):
            self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items(): self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)
        if m == "initialize": send(200, "application/json", json.dumps({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": "2025-03-26", "serverInfo": {"name": "mock"}}}).encode(), {"Mcp-Session-Id": "S1"})
        elif m == "notifications/initialized": send(202, "text/plain", b"")
        elif m == "tools/call":
            t = b["params"]["name"]; q = b["params"]["arguments"].get("query", "")
            if self.headers.get("Mcp-Session-Id") != "S1": return send(404, "text/plain", b"no session")
            res = {"jsonrpc": "2.0", "id": i, "result": {"content": [{"type": "text", "text": "results for " + q}]}}
            if t == "search_sse": send(200, "text/event-stream", ("event: message\ndata: " + json.dumps(res) + "\n\n").encode())
            elif t == "search_err": send(200, "application/json", json.dumps({"jsonrpc": "2.0", "id": i, "result": {"isError": True, "content": [{"type": "text", "text": "bad"}]}}).encode())
            elif t == "search_429": send(429, "text/plain", b"slow down", {"Retry-After": "5"})
            else: send(200, "application/json", json.dumps(res).encode())
        else: send(400, "text/plain", b"bad")
def mock_test(tmp):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
    T = [{"endpoint": url, "host": "127.0.0.1", "tool": t, "query_arg": "query", "fixed_args": {"limit": 3}, "plan_domain": "x", "tool_group": "general_web_search"} for t in ("search_json", "search_sse", "search_err")]
    T.append({"endpoint": url + "?e=429", "host": "127.0.0.1", "tool": "search_429", "query_arg": "query", "fixed_args": {}, "plan_domain": "x", "tool_group": "general_web_search"})
    T.append({"endpoint": "http://127.0.0.1:1/mcp", "host": "dead.invalid", "tool": "search", "query_arg": "q", "fixed_args": {}, "plan_domain": "x", "tool_group": "other_domain_or_unspecified"})
    Q = [{"qid": "q01", "query": "Starbucks", "group_name": "implicit_local", "category": "Local services"}, {"qid": "q02", "query": "what is gout", "group_name": "location_independent_factual", "category": "Health"}]
    out = tmp / "mock"; st = Round(out, "TEST", "T0", T, Q, repeats=2, workers=4, log=lambda m: None).run(); srv.shutdown()
    recs = [json.loads(l) for r in (1, 2) for l in gzip.open(out / f"calls_r{r}.jsonl.gz", "rt")]
    oc = collections.Counter((r["type"], r.get("tool"), r["outcome"]) for r in recs)
    need = [("call", "search_json", "ok"), ("call", "search_sse", "ok"), ("call", "search_err", "tool_error"), ("call", "search_429", "rate_limited")]
    assert all(oc[k] == 4 for k in need[:3]), oc          # 2 queries x 2 repeats; a 429 stops only that endpoint for the repeat
    assert oc[("call", "search_429", "rate_limited")] >= 1, oc
    assert any(r["outcome"] == "not_attempted_unreachable" for r in recs), "dead endpoint must be recorded as skipped"
    assert st == "COMPLETE", st
    bodies = [json.loads(l) for l in gzip.open(out / "bodies.jsonl.gz", "rt")]
    assert any("results for Starbucks" in b["body"] for b in bodies) and any("event: message" in b["body"] for b in bodies)
    print("mock protocol/storage test OK:", dict(oc))
def live_test(tmp):
    T, Q = load_frozen(); rng = random.Random(1)
    eps = sorted({t["endpoint"] for t in T}); pick = set(rng.sample(eps, 60))
    S = [t for t in T if t["endpoint"] in pick]; Qs = [Q[0], Q[14]]
    out = tmp / "live"; t0 = time.time()
    st = Round(out, "SMOKE", "S0", S, Qs, repeats=1, workers=30, log=lambda m: None).run()
    recs = [json.loads(l) for l in gzip.open(out / "calls_r1.jsonl.gz", "rt")]
    oc = collections.Counter(r["outcome"] for r in recs if r["type"] == "call")
    calls = sum(oc.values()); size = sum(f.stat().st_size for f in out.iterdir())
    print(f"live sample: {len(pick)} endpoints, {len(S)} tools, {calls} calls in {time.time()-t0:.0f}s; outcomes {dict(oc)}; stored {size/1e3:.0f} KB ({size/max(calls,1):.0f} B/call compressed)")
    if oc["ok"] < 1: print("FAIL: no successful live call - check internet connection"); sys.exit(1)
if __name__ == "__main__":
    tmp = HERE / "results" / "_smoke" / datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"); tmp.mkdir(parents=True)
    mock_test(tmp); live_test(tmp); print("SMOKE TEST PASSED")
