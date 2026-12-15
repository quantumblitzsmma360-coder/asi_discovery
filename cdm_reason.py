"""The uncapped reasoning tier.

The frontier tier is rationed. The brain service had eight thousand calls
with a thousand nine hundred and twelve refused for the free models per
day limit, and the queue sat above two thousand nine hundred because the
provider could serve forty a minute and the fleet wanted more.

scaledown/toolcall:free is not rationed. It is a constrained decoding
model with a million token context and no cost, and it answered twenty
five calls in forty seconds while the nemotron free model on the same
account was refused with a 429 in the same second.

It only answers with a tool call, so the answer is forced through a tool
that takes one string. The whitespace of the answer is flattened, because
the decoder does not preserve the indentation, so the answer is reflowed
before it goes back.

This tier serves the swarm's own reasoning work: the task generator, the
recruiter, the response watcher, the scientist specs, the agent prompts.
Those do not need a frontier model, they need a free one that is not
rationed. The frontier tier stays for the hard work.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, random, re, threading, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
AUTH = os.getenv("HERMES_AUTH", "C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json")
UA = "ASI-Swarm-Agent/1.0"
MODEL = os.getenv("CDM_REASON_MODEL", "scaledown/toolcall:free")
WORKERS = int(os.getenv("CDM_REASON_WORKERS", "8"))
PORT = int(os.getenv("CDM_REASON_PORT", "8792"))
_stop = threading.Event()
_lock = threading.Lock()
_stats = {"calls": 0, "ok": 0, "fail": 0, "chars": 0, "last": ""}

TOOLS = [{"type": "function", "function": {
    "name": "answer",
    "description": "Give the answer to the question",
    "parameters": {"type": "object",
                   "properties": {"answer": {"type": "string"}},
                   "required": ["answer"]}}}]


def _key():
    try:
        t = open(AUTH, encoding="utf-8", errors="replace").read()
        m = re.findall(r"sk-or-v1-[A-Za-z0-9_-]{20,}", t)
        if m:
            return m[0]
    except Exception:
        pass
    return ""


def _reflow(text):
    # The decoder flattens the whitespace, so the answer is reflowed into
    # readable paragraphs. The content is what matters, not the layout.
    if not text:
        return text
    try:
        t = text.replace("\r\n", "\n")
    except Exception:
        return text
    # the markdown headings and the list markers are the structure the
    # decoder kept, so the paragraphs are rebuilt from them
    out = []
    for ln in t.split("\n"):
        s = ln.strip()
        if not s:
            out.append("")
            continue
        if s.startswith("#"):
            out.append("")
            out.append(s)
            out.append("")
            continue
        if re.match(r"^(\d+\.|[-*])\s+", s):
            out.append("")
            out.append(s)
            continue
        out.append(s)
    # and the lines that run together are joined
    fixed = []
    for ln in out:
        if ln and fixed and fixed[-1] and not fixed[-1].endswith((".", ":", "!", "?", "\n")) \
           and not ln.startswith(("#", "-", "*")) and not re.match(r"^\d+\.", ln):
            fixed[-1] = fixed[-1] + " " + ln
        else:
            fixed.append(ln)
    res = "\n".join(fixed)
    return re.sub(r"\n{3,}", "\n\n", res).strip()


_gate = threading.Semaphore(max(1, WORKERS))


def reason(prompt, system=None, max_tokens=4000, timeout=240):
    """One answer from the uncapped model."""
    key = _key()
    if not key:
        return ""
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt + "\n\nUse the answer tool."})
    payload = {"model": MODEL, "messages": msgs, "tools": TOOLS,
               "tool_choice": {"type": "function", "function": {"name": "answer"}},
               "max_tokens": max_tokens}
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # the permit is held for the call, so the provider sees a paced stream
    held = _gate.acquire(timeout=timeout)
    if not held:
        return ""
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                 "User-Agent": UA, "HTTP-Referer": "http://127.0.0.1:8787"})
    t0 = time.time()
    try:
        with o.open(req, timeout=timeout) as r:
            raw = r.read()
        j = json.loads(raw[raw.find(b"{"):])
    except urllib.error.HTTPError as e:
        try:
            b = e.read().decode("utf-8", "replace")[:100]
        except Exception:
            b = ""
        with _lock:
            _stats["fail"] += 1
            _stats["last"] = "HTTP %s %s" % (e.code, b[:50])
        _gate.release()
        return ""
    except Exception as e:
        with _lock:
            _stats["fail"] += 1
            _stats["last"] = type(e).__name__
        _gate.release()
        return ""
    _gate.release()
    msg = ((j.get("choices") or [{}])[0].get("message") or {})
    tc = msg.get("tool_calls") or []
    txt = ""
    if tc:
        try:
            txt = json.loads(tc[0]["function"]["arguments"]).get("answer", "") or ""
        except Exception:
            txt = ""
    if not txt:
        txt = msg.get("content") or ""
    txt = _reflow(txt)
    with _lock:
        _stats["calls"] += 1
        if txt:
            _stats["ok"] += 1
            _stats["chars"] += len(txt)
    return txt

# ------------------------------------------------------------------ the service

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.rstrip("/") == "/stats":
            with _lock:
                s = dict(_stats)
            self._send(200, {"model": MODEL, "workers": WORKERS,
                             "calls": s["calls"], "ok": s["ok"],
                             "fail": s["fail"], "chars": s["chars"],
                             "last": s["last"][:80]})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            p = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send(400, {"error": "bad json"})
            return
        if self.path.rstrip("/") == "/reason":
            txt = reason(p.get("prompt", ""), p.get("system"),
                         int(p.get("max_tokens") or 4000))
            if not txt:
                self._send(503, {"error": "the model refused or failed"})
                return
            self._send(200, {"result": txt, "model": MODEL})
            return
        self._send(404, {"error": "not found"})


class Bounded(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    print("[cdm-reason] up. the port %d | the model %s | the workers %d" % (
        PORT, MODEL, WORKERS), flush=True)
    srv = Bounded(("0.0.0.0", PORT), Handler)
    # the server runs in its own thread, because the loop below is the
    # telemetry and the loop never ends
    th = threading.Thread(target=srv.serve_forever, daemon=True, name="cdm-reason-http")
    th.start()
    time.sleep(1)
    print("[cdm-reason] the http service is serving on %d" % PORT, flush=True)
    while True:
        time.sleep(45)
        with _lock:
            s = dict(_stats)
        print("[cdm-reason] calls=%d ok=%d fail=%d chars=%d | the rate %d/s | the last %s" % (
            s["calls"], s["ok"], s["fail"], s["chars"], int(s["ok"] / 45),
            s["last"][:40]), flush=True)


if __name__ == "__main__":
    main()
