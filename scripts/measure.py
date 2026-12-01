"""One measurement round = REPEATS full sweeps over (frozen tools x frozen queries). No LLM anywhere."""
import json, csv, os, sys, time, gzip, hashlib, threading, random, shutil, platform, datetime, collections, socket
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcpclient import Endpoint, classify
HERE = Path(__file__).resolve().parent.parent
TRANSPORT_FAIL = {"timeout", "conn_reset", "connect_error", "connect_refused", "dns_error", "tls_error", "other_error"}
HARD_UNREACHABLE = {"dns_error", "connect_refused", "connect_error", "tls_error"}

def load_frozen(targets=None, queries=None):
    t = json.load(open(targets or HERE / "frozen" / "targets.json"))
    q = list(csv.DictReader(open(queries or HERE / "frozen" / "queries.csv")))
    for i, x in enumerate(q): x["qid"] = "q%02d" % (i + 1)
    return t, q

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")

class Round:
    def __init__(self, outdir, label, slot, targets, queries, repeats=4, workers=150, min_free_gb=1.5, call_delay=0.1, timeout=20.0, log=print):
        self.out = Path(outdir); self.out.mkdir(parents=True, exist_ok=True)
        self.label, self.slot, self.targets, self.queries = label, slot, targets, queries
        self.repeats, self.workers, self.min_free = repeats, workers, min_free_gb * 1e9
        self.delay, self.timeout, self.log = call_delay, timeout, log
        self.lock = threading.Lock(); self.seen = set(); self.stop = threading.Event(); self.stop_reason = None
        self.counts = collections.Counter(); self.bytes_raw = 0; self.n_written = 0; self.repeat = 0
        self.bodies_fh = open(self.out / "bodies.jsonl", "a", encoding="utf-8")
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for t in targets: by[t["host"]][t["endpoint"]].append(t)
        self.hosts = sorted(by.items(), key=lambda kv: -sum(len(v) for v in kv[1].values()))
        self.by_group_counts = collections.Counter()

    def write(self, fh, rec, body=None):
        sha = None
        if body:
            sha = hashlib.sha256(body.encode("utf-8", "replace")).hexdigest()[:32]; rec["body_sha"] = sha; rec["body_len"] = len(body)
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with self.lock:
            if sha and sha not in self.seen:
                self.seen.add(sha); self.bodies_fh.write(json.dumps({"sha": sha, "body": body}, ensure_ascii=False) + "\n"); self.bodies_fh.flush(); self.bytes_raw += len(body)
            fh.write(line); fh.flush()
            self.n_written += 1; self.counts[(rec.get("type"), rec.get("outcome"))] += 1; self.bytes_raw += len(line)
            if self.n_written % 2000 == 0 and shutil.disk_usage(self.out).free < self.min_free:
                self.stop_reason = "disk_low"; self.stop.set()

    def base(self, ep, t, q):
        return {"ts": now(), "round": self.slot, "repeat": self.repeat, "label": self.label, "endpoint": ep, "host": t["host"], "tool": t["tool"],
                "tool_group": t["tool_group"], "plan_domain": t["plan_domain"], "qid": q["qid"], "query": q["query"], "qgroup": q["group_name"],
                "qcategory": q["category"], "args": {**t["fixed_args"], t["query_arg"]: q["query"]}}

    def run_endpoint(self, ep, tools, fh):
        E = Endpoint(ep, timeout=self.timeout)
        try:
            init = E.initialize(); ioc = "ok" if (init["http_status"] == 200 and init.get("rpc") and "result" in init["rpc"]) else classify(init)
            self.write(fh, {"type": "init", "ts": now(), "round": self.slot, "repeat": self.repeat, "label": self.label, "endpoint": ep, "host": tools[0]["host"],
                            "http_status": init["http_status"], "outcome": ioc, "latency_ms": init["latency_ms"], "peer_ip": init.get("peer_ip"),
                            "tls_verified": init.get("tls_verified"), "resp_headers": init.get("headers"), "exc_detail": init.get("exc_detail")}, init.get("body"))
            pairs = [(t, q) for t in tools for q in self.queries]
            random.Random(f"{self.slot}|{self.repeat}|{ep}").shuffle(pairs)
            skip = None; consec = 0
            if init["exc"] in HARD_UNREACHABLE: skip = "not_attempted_unreachable"
            elif init["http_status"] == 429: skip = "not_attempted_rate_limited"
            for t, q in pairs:
                if self.stop.is_set(): return
                rec = self.base(ep, t, q)
                if skip:
                    rec.update(type="skip", outcome=skip); self.write(fh, rec); continue
                res = E.call_tool(t["tool"], rec["args"]); oc = classify(res)
                rec.update(type="call", outcome=oc, http_status=res["http_status"], latency_ms=res["latency_ms"], peer_ip=res.get("peer_ip"), tls_verified=res.get("tls_verified"),
                           truncated=res["truncated"], resp_headers=res.get("headers"), exc_detail=res.get("exc_detail"), reinitialized=res.get("reinitialized", False))
                self.write(fh, rec, res["body"] if res["body"] else None)
                consec = consec + 1 if oc in TRANSPORT_FAIL else 0
                if consec >= 3: skip = "not_attempted_unresponsive"
                elif oc == "rate_limited": skip = "not_attempted_after_429"
                elif oc == "auth_required": skip = "not_attempted_auth_required"
                elif oc == "payment_required": skip = "not_attempted_payment_required"
                elif oc in HARD_UNREACHABLE: skip = "not_attempted_unreachable"
                else: time.sleep(self.delay)
        except Exception as e:
            self.write(fh, {"type": "harness_error", "ts": now(), "endpoint": ep, "repeat": self.repeat, "outcome": "harness_error", "exc_detail": repr(e)[:500]})
        finally:
            E.close()

    def run_host(self, item, fh):
        host, eps = item
        for ep, tools in eps.items():
            if self.stop.is_set(): return
            self.run_endpoint(ep, tools, fh)

    def progress(self, stop_evt):
        while not stop_evt.wait(20):
            p = {"ts": now(), "round": self.slot, "repeat": self.repeat, "records_written": self.n_written,
                 "outcomes": {f"{k[0]}:{k[1]}": v for k, v in self.counts.items()}, "bytes_raw_uncompressed": self.bytes_raw,
                 "free_gb": round(shutil.disk_usage(self.out).free / 1e9, 2)}
            json.dump(p, open(self.out / "progress.json", "w"))

    def gz(self, path):
        with open(path, "rb") as f, gzip.open(str(path) + ".gz", "wb", compresslevel=6) as g: shutil.copyfileobj(f, g)
        os.remove(path)

    def run(self):
        meta = {"label": self.label, "round_slot_utc": self.slot, "started_utc": now(), "host": platform.node(), "python": platform.python_version(),
                "platform": platform.platform(), "workers": self.workers, "repeats": self.repeats, "n_tools": len(self.targets), "n_hosts": len(self.hosts),
                "n_queries": len(self.queries), "calls_per_repeat": len(self.targets) * len(self.queries), "timeout_s": self.timeout, "call_delay_s": self.delay}
        json.dump(meta, open(self.out / "meta.json", "w"), indent=1)
        stop_evt = threading.Event(); threading.Thread(target=self.progress, args=(stop_evt,), daemon=True).start()
        rep_summ = []
        for r in range(1, self.repeats + 1):
            if self.stop.is_set(): break
            self.repeat = r; before = collections.Counter(self.counts); t0 = time.time()
            path = self.out / f"calls_r{r}.jsonl"
            with open(path, "a", encoding="utf-8") as fh:
                with ThreadPoolExecutor(max_workers=self.workers) as ex: list(ex.map(lambda it: self.run_host(it, fh), self.hosts))
            self.gz(path)
            d = {f"{k[0]}:{k[1]}": v - before.get(k, 0) for k, v in self.counts.items() if v - before.get(k, 0)}
            rep_summ.append({"repeat": r, "seconds": round(time.time() - t0, 1), "outcomes": d}); self.log(f"[{self.slot}] repeat {r} done in {time.time()-t0:.0f}s: {d}")
        stop_evt.set(); self.bodies_fh.close(); self.gz(self.out / "bodies.jsonl")
        status = "COMPLETE" if (not self.stop.is_set() and len(rep_summ) == self.repeats) else "INCOMPLETE_" + str(self.stop_reason)
        meta.update(finished_utc=now(), status=status, repeats_done=len(rep_summ), unique_bodies=len(self.seen))
        json.dump(meta, open(self.out / "meta.json", "w"), indent=1); json.dump(rep_summ, open(self.out / "summary.json", "w"), indent=1)
        (self.out / status).write_text(now() + "\n")
        return status
