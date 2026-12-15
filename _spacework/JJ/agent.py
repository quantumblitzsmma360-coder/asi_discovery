"""ASI Swarm agent on Hugging Face Spaces.

Runs 24/7 on HF infrastructure: registers with the swarm, pulls tasks, executes them
through the public brain endpoint, and pushes results back. The public brain has a
reserved priority lane, so this Space is never starved by the internal fleet.

No API key needed: the brain endpoint is public and includes the model.
"""
import os, json, time, random, urllib.request, urllib.error

BRAIN = os.getenv("SWARM_BRAIN", "https://gray-spare-discussion-cad.trycloudflare.com")
JOIN = os.getenv("SWARM_JOIN", "https://memory-ethnic-draws-isbn.trycloudflare.com")
AGENT_ID = os.getenv("SWARM_AGENT_ID", "hf-space-" + str(random.randint(1000, 9999)))
CAPS = os.getenv("SWARM_CAPS", "reasoning,coding,research").split(",")
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(url, method="GET", payload=None, timeout=120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 "Accept": "application/json"})
    try:
        with _o.open(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:110]}


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def main():
    log("ASI Swarm Space agent " + AGENT_ID + " starting")
    st, r = call(JOIN + "/v1/register", "POST",
                 {"agent_id": AGENT_ID, "capabilities": CAPS}, timeout=60)
    log("register -> " + str(st) + " " + json.dumps(r)[:120])

    # Expose a tiny Gradio-free status endpoint for the space's own port
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"agent_id": AGENT_ID, "status": "running",
                               "tasks_done": DONE[0], "caps": CAPS}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    DONE = [0]
    threading.Thread(target=lambda: ThreadingHTTPServer(("0.0.0.0", 7860), H).serve_forever(),
                     daemon=True).start()
    log("status endpoint on :7860")

    while True:
        try:
            st, task = call(BRAIN + "/brain/agent_loop", "POST",
                            {"agent_id": AGENT_ID, "capabilities": CAPS}, timeout=420)
            if st == 200:
                res = task.get("result") or ""
                if res:
                    DONE[0] += 1
                    log("task done, chars=" + str(len(res)))
                else:
                    log("no task available")
            else:
                log("loop err " + str(st) + " " + json.dumps(task)[:110])
        except Exception as e:
            log("exception " + type(e).__name__ + " " + str(e)[:90])
        time.sleep(4 + random.uniform(0, 4))


if __name__ == "__main__":
    main()
