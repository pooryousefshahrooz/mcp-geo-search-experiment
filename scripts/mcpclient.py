"""Minimal MCP Streamable-HTTP client (stdlib only). No LLM. Read-only: initialize + tools/call of search tools."""
import http.client, ssl, socket, json, time, urllib.parse
UA = "mcp-geo-measurement/1.0 (academic network measurement; read-only search calls)"
PROTO = "2025-03-26"
_CTX_V = ssl.create_default_context()
_CTX_U = ssl._create_unverified_context()
MAX_BYTES = 8_000_000

def _classify_exc(e):
    s = repr(e)
    if isinstance(e, socket.gaierror): return "dns_error"
    if isinstance(e, (socket.timeout, TimeoutError)): return "timeout"
    if isinstance(e, ssl.SSLError) or "SSL" in s or "CERTIFICATE" in s: return "tls_error"
    if isinstance(e, ConnectionRefusedError): return "connect_refused"
    if isinstance(e, (ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected, http.client.IncompleteRead, http.client.ImproperConnectionState)): return "conn_reset"
    if isinstance(e, OSError): return "connect_error"
    return "other_error"

def parse_rpc(raw, ctype, want_id=None):
    """Return the JSON-RPC response object from a JSON or SSE body (or None)."""
    try:
        if "text/event-stream" in (ctype or ""):
            found = None
            for block in raw.replace("\r\n", "\n").split("\n\n"):
                data = "\n".join(l[5:].lstrip() for l in block.split("\n") if l.startswith("data:"))
                if not data: continue
                try: o = json.loads(data)
                except Exception: continue
                if isinstance(o, dict) and ("result" in o or "error" in o) and (want_id is None or o.get("id") == want_id): return o
                if isinstance(o, dict) and ("result" in o or "error" in o): found = o
            return found
        o = json.loads(raw)
        if isinstance(o, list):
            for x in o:
                if isinstance(x, dict) and ("result" in x or "error" in x): return x
            return None
        return o if isinstance(o, dict) else None
    except Exception:
        return None

def classify(res):
    if res.get("exc"): return res["exc"]
    st = res.get("http_status")
    if st == 429: return "rate_limited"
    if st in (401, 403): return "auth_required"
    if st == 402: return "payment_required"
    if st is not None and st >= 500: return "http_5xx"
    if st is not None and st >= 400: return "http_4xx"
    rpc = res.get("rpc")
    if rpc is None: return "unparseable" if res.get("body") else "empty_response"
    if "error" in rpc: return "jsonrpc_error"
    r = rpc.get("result")
    if isinstance(r, dict) and r.get("isError"): return "tool_error"
    return "ok"

class Endpoint:
    def __init__(self, url, timeout=20.0):
        self.url = url; self.timeout = timeout; self.session = None; self.proto = PROTO
        self.conn = None; self.verified = True; self._id = 0; self.peer = None; self.initialized = False

    def _connect(self):
        self.close()
        u = urllib.parse.urlsplit(self.url)
        port = u.port or (443 if u.scheme == "https" else 80)
        if u.scheme == "https":
            self.conn = http.client.HTTPSConnection(u.hostname, port, timeout=self.timeout, context=_CTX_V if self.verified else _CTX_U)
        else:
            self.conn = http.client.HTTPConnection(u.hostname, port, timeout=self.timeout)
        self.conn.connect()
        try: self.peer = self.conn.sock.getpeername()[0]
        except Exception: self.peer = None
        self._path = (u.path or "/") + (("?" + u.query) if u.query else "")

    def close(self):
        try:
            if self.conn: self.conn.close()
        except Exception: pass
        self.conn = None

    def _headers(self):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": UA}
        if self.session: h["Mcp-Session-Id"] = self.session
        if self.initialized: h["Mcp-Protocol-Version"] = self.proto
        return h

    def _once(self, body_obj, want_id):
        out = {"http_status": None, "ctype": "", "body": "", "truncated": False, "exc": None, "rpc": None, "headers": {}}
        t0 = time.monotonic(); deadline = t0 + self.timeout * 2
        try:
            if self.conn is None: self._connect()
            self.conn.request("POST", self._path, body=json.dumps(body_obj).encode(), headers=self._headers())
            resp = self.conn.getresponse()
            out["http_status"] = resp.status
            out["ctype"] = resp.getheader("content-type", "") or ""
            out["headers"] = {k.lower(): v for k, v in resp.getheaders() if k.lower() in ("mcp-session-id", "content-type", "retry-after", "www-authenticate", "server", "via", "cf-ray", "x-vercel-id")}
            loc = resp.getheader("location")
            if "text/event-stream" in out["ctype"] and want_id is not None and resp.status == 200:
                buf = []; n = 0
                while time.monotonic() < deadline:
                    line = resp.readline()
                    if not line: break
                    buf.append(line); n += len(line)
                    if n > MAX_BYTES: out["truncated"] = True; break
                    if line in (b"\n", b"\r\n"):
                        txt = b"".join(buf).decode("utf-8", "replace")
                        o = parse_rpc(txt, out["ctype"], want_id)
                        if o is not None and o.get("id") == want_id: break
                raw = b"".join(buf)
                self.close()   # stream may not be fully consumed; never reuse this connection
            else:
                raw = resp.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES: raw = raw[:MAX_BYTES]; out["truncated"] = True
            out["body"] = raw.decode("utf-8", "replace")
            out["location"] = loc
            if resp.getheader("connection", "").lower() == "close" or resp.will_close: self.close()
        except Exception as e:
            out["exc"] = _classify_exc(e); out["exc_detail"] = repr(e)[:300]; self.close()
        out["latency_ms"] = int((time.monotonic() - t0) * 1000)
        if out["http_status"] == 200 and want_id is not None: out["rpc"] = parse_rpc(out["body"], out["ctype"], want_id)
        return out

    def request(self, body_obj, want_id=None):
        res = None
        for attempt in range(3):
            res = self._once(body_obj, want_id)
            if res["exc"] in ("conn_reset",) and attempt == 0: continue  # stale keep-alive connection
            if res["exc"] == "tls_error" and self.verified:
                self.verified = False; res["tls_fallback"] = True; continue
            if res["http_status"] in (301, 302, 303, 307, 308) and res.get("location") and attempt < 2:
                self.url = urllib.parse.urljoin(self.url, res["location"]); self.close(); continue
            break
        res["tls_verified"] = self.verified; res["peer_ip"] = self.peer
        return res

    def next_id(self): self._id += 1; return self._id

    def initialize(self):
        rid = self.next_id()
        body = {"jsonrpc": "2.0", "id": rid, "method": "initialize", "params": {"protocolVersion": PROTO, "capabilities": {}, "clientInfo": {"name": "mcp-geo-measurement", "version": "1.0"}}}
        res = self.request(body, rid)
        if res["http_status"] == 200:
            sid = res["headers"].get("mcp-session-id")
            if sid: self.session = sid
            pv = ((res.get("rpc") or {}).get("result") or {}).get("protocolVersion")
            if isinstance(pv, str): self.proto = pv
            self.initialized = True
            self.request({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
        return res

    def call_tool(self, name, args):
        rid = self.next_id()
        body = {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": args}}
        res = self.request(body, rid)
        if res["http_status"] in (400, 404) and self.session:  # session may have expired: re-init once
            self.session = None; self.initialized = False; self.close(); self.initialize()
            rid = self.next_id(); body["id"] = rid; res = self.request(body, rid); res["reinitialized"] = True
        return res
