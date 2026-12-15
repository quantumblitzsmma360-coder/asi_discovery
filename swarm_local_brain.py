"""Local inference tier for the shared swarm brain.

The shared brain (swarm_brain/v2) is a GPT-2 fine-tuned on the swarm's own findings.
It is fast on CPU and free - unlike the Nemotron tier, it has no rate limit. That makes
it the right brain for the high-volume tier of work, while Nemotron (via the brain
service) handles the hard tier.

Routing:
  - local brain   : cheap/quick tasks (most of the queue)
  - nemotron tier : hard tasks, anything asking for deep reasoning, and public callers
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, threading, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import ThreadingMixIn
import urllib.parse

BRAIN_DIR = os.getenv("SWARM_LOCAL_BRAIN_DIR", "swarm_brain/v2")
NEMOTRON = os.getenv("SWARM_BRAIN", "http://127.0.0.1:8788")
COORD = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
PORT = int(os.getenv("LOCAL_BRAIN_PORT", "8789"))
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_lock = threading.Lock()
_tok = None
_model = None
_stats = {"local": 0, "nemotron": 0, "failed": 0, "chars": 0}


def log(m):
    print("[local-brain] " + str(m), flush=True)


def load_model():
    global _tok, _model
    try:
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        # Cap threads hard: torch spawns a pool per inter-op op and it explodes to
        # thousands, starving every other process on the box.
        th = int(os.getenv("LOCAL_BRAIN_THREADS", "4"))
        torch.set_num_threads(th)
        try:
            torch.set_num_interop_threads(1)
        except Exception:
            pass
        os.environ["OMP_NUM_THREADS"] = str(th)
        _tok = AutoTokenizer.from_pretrained(BRAIN_DIR)
        _tok.pad_token = _tok.eos_token
        _model = AutoModelForCausalLM.from_pretrained(BRAIN_DIR, torch_dtype=torch.float32)
        _model.eval()
        log("loaded shared brain from " + BRAIN_DIR)
    except Exception as e:
        log("model load failed: " + str(e)[:160])


def local_generate(task, max_new=128):
    if _model is None:
        return ""
    try:
        import torch
        prompt = "### TASK\n" + str(task).strip() + "\n\n### SOLUTION\n"
        ids = _tok(prompt, return_tensors="pt").input_ids
        with torch.no_grad():
            out = _model.generate(ids, max_new_tokens=max_new, do_sample=False,
                                  pad_token_id=_tok.eos_token_id)
        base = _tok.decode(ids[0], skip_special_tokens=True)
        gen = _tok.decode(out[0], skip_special_tokens=True)[len(base):]
        return gen.strip()
    except Exception as e:
        log("generate failed: " + str(e)[:120])
        return ""


def is_hard(task):
    """Route only genuinely deep tasks to Nemotron.

    The queue is dominated by "Design and implement X" engineering tasks - those are
    exactly what the shared brain was trained on (it learned them from the swarm's
    own outputs), so they belong on the free local tier. Only tasks that need
    genuine reasoning go to the rate-limited Nemotron tier.
    """
    t = str(task).lower()
    hard_words = ("prove", "formal verification", "z3", "theorem", "proof",
                  "correctness proof", "safety analysis", "adversarial attack",
                  "mathematical derivation", "novel algorithm")
    return any(w in t for w in hard_words)


def coord(method, path, payload=None, timeout=40):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(COORD + path, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _o.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:
        return {}


def nemotron(task):
    req = urllib.request.Request(NEMOTRON + "/brain/solve", data=json.dumps(
        {"description": task, "context": {}}).encode(), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 "X-Swarm-Internal": "1"})
    try:
        with _o.open(req, timeout=420) as r:
            j = json.loads(r.read() or b"{}")
        return j.get("result") or ""
    except Exception:
        return ""


BUSY_TIMEOUT = float(os.getenv("LOCAL_BRAIN_BUSY_TIMEOUT", "20"))


class _Gate:
    # A ticket for the CPU. If every worker is busy and none frees up inside
    # the window, the answer is no, and the caller uses the frontier tier
    # instead of waiting minutes for a cheap answer.
    def __init__(self, limit):
        self.sem = threading.BoundedSemaphore(limit)
        self.limit = limit

    def take(self):
        return self.sem.acquire(timeout=BUSY_TIMEOUT)

    def give(self):
        try:
            self.sem.release()
        except ValueError:
            pass


_GATE = _Gate(int(os.getenv("LOCAL_BRAIN_WORKERS", "4")))


def solve(task, force=None):
    # Local generation only. A hard task is not a reason to block here: the
    # brain service has the queue and the 72 buckets, and the pool falls back
    # to it when this answer is too short.
    if force == "nemotron":
        with _lock:
            _stats["nemotron"] += 1
        return ""
    if not _GATE.take():
        # Every CPU worker is busy and none frees up in the window: answer
        # no at once so the caller falls through to the frontier tier rather
        # than waiting minutes for a cheap answer.
        with _lock:
            _stats["busy"] = _stats.get("busy", 0) + 1
        return ""
    try:
        out = local_generate(task)
    finally:
        _GATE.give()
    if out and len(out) > 120:
        with _lock:
            _stats["local"] += 1
            _stats["chars"] += len(out)
        return out
    with _lock:
        _stats["nemotron"] += 1
    return ""

def _handle(server, request, client_address):
    """One request, on a worker thread, with the server's own bookkeeping."""
    try:
        server.finish_request(request, client_address)
    except Exception:
        pass
    finally:
        try:
            server.shutdown_request(request)
        except Exception:
            pass


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/stats":
            with _lock:
                s = dict(_stats)
            s["model"] = BRAIN_DIR
            s["loaded"] = _model is not None
            return self._send(200, s)
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            p = json.loads(raw or b"{}")
        except Exception:
            p = {}
        if u.path == "/solve":
            task = p.get("description") or p.get("task") or ""
            res = solve(task, p.get("force"))
            if res:
                aid = p.get("agent_id") or p.get("agentId") or "local-brain"
                tid = p.get("task_id") or p.get("taskId") or ("lb-" + str(int(time.time())))
                coord("POST", "/push_result", {"agentId": aid, "taskId": tid, "result": res})
            return self._send(200, {"result": res, "chars": len(res), "brain": BRAIN_DIR})
        return self._send(404, {"error": "not found"})


if __name__ == "__main__":
    load_model()
    class Bounded(ThreadingHTTPServer):
        # A fixed number of worker threads: a request that waits for a
        # generation holds its thread for the whole generation, and an
        # unbounded server grew to 1,103 threads and 2.7 GB on this box.
        daemon_threads = True
        request_queue_size = 64
        def process_request(self, request, client_address):
            _POOL.submit(_handle, self, request, client_address)
        def handle_error(self, request, client_address):
            pass

    import socketserver
    import queue
    _Q = queue.Queue()
    _POOL = ThreadPoolExecutor(max_workers=int(os.getenv("LOCAL_BRAIN_WORKERS", "4")),
                             thread_name_prefix="lb")
    Bounded.allow_reuse_address = True
    Bounded(("0.0.0.0", PORT), H).serve_forever()
