"""HF Space agent: joins the ASI swarm, pulls tasks, executes via the public brain endpoint."""
import json, os, time, urllib.request, urllib.error

BRAIN = os.getenv("BRAIN_URL", "https://brochures-keywords-diesel-railroad.trycloudflare.com")
JOIN = os.getenv("JOIN_URL", "https://adventure-ira-gates-bloom.trycloudflare.com")
COORD = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-coordinator.23m229.workers.dev")
SPACE_ID = os.getenv("SPACE_ID", "hf-space-" + str(os.getpid()))
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(url, method="GET", payload=None, timeout=120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _o.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:110]}


def main():
    print("[hf-space] up id=" + SPACE_ID, flush=True)
    http(COORD + "/register", "POST", {"agentId": SPACE_ID,
        "capabilities": ["reasoning", "coding", "math", "research", "verification"],
        "endpoint": ""})
    print("[hf-space] registered", flush=True)
    cycle = 0
    while cycle < 100000:
        cycle += 1
        st, res = http(BRAIN + "/brain/agent_loop", "POST",
                       {"agent_id": SPACE_ID,
                        "capabilities": ["reasoning", "coding", "math", "research", "verification"]})
        if res.get("result"):
            print("[hf-space] cycle " + str(cycle) + " done task " +
                  str(res.get("task", {}).get("id")) + " (" +
                  str(res.get("chars")) + " chars)", flush=True)
        else:
            time.sleep(15)


if __name__ == "__main__":
    main()
