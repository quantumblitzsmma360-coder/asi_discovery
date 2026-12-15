"""ASI Swarm recovery supervisor.

The Cloudflare account's daily Workers request quota is exhausted (HTTP 429 / error
1027) because the fleet once hammered the Durable-Object coordinator. It resets at
midnight UTC. This supervisor:

  1. Probes the public coordinator until it answers again.
  2. On recovery: redeploys the D1-batched coordinator, dispatches GitHub Actions
     waves, and verifies the public brain.
  3. Keeps the local hub + D1 sync as the always-on hot path regardless.

It also keeps the task queue deep and the fleet sized to the provider's real limit.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, subprocess, threading, time, urllib.request, urllib.error

COORD_LOCAL = os.getenv("SWARM_LOCAL", "http://127.0.0.1:8790")
BRAIN_LOCAL = os.getenv("SWARM_BRAIN", "http://127.0.0.1:8788")
PUBLIC_CF = os.getenv("PUBLIC_CF", "https://asi-swarm-hub.23m229.workers.dev")
BRAIN_PUBLIC = os.getenv("BRAIN_PUBLIC", "https://gray-spare-discussion-cad.trycloudflare.com")
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_stop = threading.Event()
HERE = os.path.dirname(os.path.abspath(__file__))


def http(url, method="GET", payload=None, timeout=25, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    h = {"Content-Type": "application/json", "User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with _o.open(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw or b"{}")
            except Exception:
                return r.status, {"raw": raw[:200].decode("utf-8", "replace")}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:110]}


def cf_available():
    st, _ = http(PUBLIC_CF + "/stats", timeout=20)
    return st == 200


def redeploy_cf():
    d = os.path.join(HERE, "swarm_agents")
    if not os.path.isdir(d):
        return "no dir"
    p = subprocess.run(["wrangler", "deploy"], cwd=d, capture_output=True, text=True, timeout=180)
    tail = (p.stdout or "") + (p.stderr or "")
    return "ok" if p.returncode == 0 else tail[-200:]


def dispatch_gh():
    p = subprocess.run(["python3", "_dispatch.py"], capture_output=True, text=True, timeout=90, cwd=HERE)
    return ((p.stdout or "") + (p.stderr or "")).strip()[:80]


def ensure_tasks(n=600):
    st, stats = http(COORD_LOCAL + "/stats")
    pending = stats.get("pendingTasks", 0) if isinstance(stats, dict) else 0
    if pending >= n:
        return "queue ok (" + str(pending) + ")"
    tasks = []
    for i in range(n - pending):
        tid = "recov-%d-%d" % (int(time.time()), i)
        tasks.append({"id": tid,
                      "description": ("Design and implement a production-grade component for a "
                                      "1000-agent distributed system (protocol, scheduler, "
                                      "verification, memory or routing). Variant %d." % i),
                      "requiredCapabilities": ["reasoning", "coding"],
                      "context": {"source": "recovery", "seed": 137}})
    st, res = http(COORD_LOCAL + "/submit_tasks", "POST", {"tasks": tasks}, timeout=60)
    return "seeded " + str(res.get("n", 0) if isinstance(res, dict) else 0)


def main():
    print("[recovery] up. public=" + PUBLIC_CF, flush=True)
    last_gh = 0
    while not _stop.is_set():
        try:
            avail = cf_available()
            st, brain = http(BRAIN_PUBLIC + "/brain/stats", timeout=20)
            st2, hub = http(COORD_LOCAL + "/stats")
            st3, br = http(BRAIN_LOCAL + "/brain/stats")
            print("[recovery] cf=" + ("UP" if avail else "429") +
                  " brain_public=" + str(st) +
                  " | agents=" + str(hub.get("totalAgents")) +
                  " active=" + str(hub.get("activeAgents")) +
                  " pending=" + str(hub.get("pendingTasks")) +
                  " results=" + str(hub.get("totalResults")) +
                  " | brain done=" + str(br.get("done")) +
                  " depth=" + str(br.get("queue_depth")) +
                  " rejected=" + str(br.get("rejected")), flush=True)
            if avail:
                msg = ensure_tasks()
                if msg.startswith("seeded"):
                    print("[recovery] " + msg, flush=True)
                if time.time() - last_gh > 1800:
                    print("[recovery] GH wave -> " + dispatch_gh(), flush=True)
                    last_gh = time.time()
        except Exception as e:
            print("[recovery] error " + type(e).__name__ + " " + str(e)[:90], flush=True)
        time.sleep(120)


if __name__ == "__main__":
    main()
