"""ASI Swarm autonomous agent - one instance per GitHub Actions worker.

Brain: NVIDIA NIM nemotron-3-ultra-550b-a55b (same model family as HERMES v3).
Loop: register -> heartbeat -> pull task -> execute -> push result -> repeat.
Keys: .agent/keys.txt (one per line) or NVIDIA_API_KEY(S) env.
"""
import json, os, sys, time, urllib.request, urllib.error

AGENT_ID    = sys.argv[1] if len(sys.argv) > 1 else os.getenv("AGENT_ID", "asi-swarm-001")
COORDINATOR = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-coordinator.23m229.workers.dev")
NIM_BASE    = os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODEL       = os.getenv("MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
CAPS        = os.getenv("CAPABILITIES", "reasoning,coding,math,research,verification").split(",")
KEYFILE     = os.getenv("KEYFILE", ".agent/keys.txt")

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
UA = "ASI-Swarm-Agent/1.0 (https://github.com/quantumblitzsmma360-coder/asi_discovery)"


def log(msg):
    print(f"[{AGENT_ID}] {msg}", flush=True)


def load_keys():
    keys = []
    if os.path.exists(KEYFILE):
        with open(KEYFILE) as f:
            keys = [l.strip() for l in f if l.strip() and not l.strip().startswith("#")]
    raw = os.getenv("NVIDIA_API_KEYS", "")
    keys += [k.strip() for k in raw.replace(",", "\n").split("\n") if k.strip()]
    single = os.getenv("NVIDIA_API_KEY", "")
    if single:
        keys.append(single.strip())
    seen, out = set(), []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


KEYS = load_keys()
_kidx = 0


def brain(prompt, max_tokens=1200):
    """Call Nemotron via NIM with key rotation."""
    global _kidx
    if not KEYS:
        return "[no-nvidia-keys]"
    for attempt in range(len(KEYS)):
        tok = KEYS[(_kidx + attempt) % len(KEYS)]
        payload = {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.6,
            "top_p": 0.95,
        }
        req = urllib.request.Request(
            NIM_BASE + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": UA},
        )
        try:
            with _opener.open(req, timeout=150) as r:
                j = json.loads(r.read())
                m = j["choices"][0]["message"]
                out = m.get("content") or m.get("reasoning_content") or ""
                _kidx = (_kidx + attempt + 1) % len(KEYS)
                if out.strip():
                    return out
        except Exception as e:
            log(f"brain attempt {attempt} failed: {type(e).__name__}")
    return "[brain-unavailable]"


def http_json(method, path, payload=None, timeout=45):
    url = COORDINATOR + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _opener.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:
        return {}


def register():
    http_json("POST", "/register", {
        "agentId": AGENT_ID,
        "capabilities": CAPS,
        "endpoint": COORDINATOR + "/agent/" + AGENT_ID,
    })
    log("registered")


def heartbeat():
    http_json("POST", "/heartbeat", {"agentId": AGENT_ID})


def pull_task():
    return http_json("GET", "/pull_task?agentId=" + AGENT_ID)


def push_result(task_id, result):
    http_json("POST", "/push_result", {
        "agentId": AGENT_ID, "taskId": task_id, "result": result})


def main():
    log(f"start keys={len(KEYS)} coordinator={COORDINATOR} model={MODEL}")
    register()
    cycle = 0
    while cycle < 40:
        cycle += 1
        try:
            heartbeat()
            task = pull_task()
            if not task or not task.get("id"):
                time.sleep(20)
                continue
            desc = task.get("description", "")
            ctx = task.get("context", {})
            log(f"task {task['id']}: {desc}")
            prompt = (
                "You are an autonomous ASI Swarm agent with expert-level reasoning. "
                "Execute the task and return the concrete deliverable only.\n\n"
                f"TASK: {desc}\nCONTEXT: {json.dumps(ctx)}\n\n"
                "Return a precise, technically substantive result. No preamble, no filler."
            )
            result = brain(prompt)
            push_result(task["id"], result)
            log(f"completed {task['id']} ({len(result)} chars)")
        except Exception as e:
            log(f"cycle error: {type(e).__name__} {e}")
            time.sleep(15)
    log("cycle budget reached; exiting cleanly")


if __name__ == "__main__":
    main()
