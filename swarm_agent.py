"""ASI Swarm autonomous agent - one instance per worker.

Brain: NVIDIA NIM nemotron-3-ultra-550b-a55b.
Queue: Cloudflare Worker + D1 coordinator.
Rate limiting: NIM allows only a few concurrent requests per key, so we use a
global semaphore + exponential backoff on HTTP 429. Never give up: the task
stays claimed and is retried.
"""
import json, os, sys, time, threading, urllib.request, urllib.error

AGENT_ID    = sys.argv[1] if len(sys.argv) > 1 else os.getenv("AGENT_ID", "asi-swarm-001")
COORDINATOR = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-coordinator.23m229.workers.dev")
NIM_BASE    = os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODEL       = os.getenv("MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
CAPS        = os.getenv("CAPABILITIES", "reasoning,coding,math,research,verification").split(",")
KEYFILE     = os.getenv("KEYFILE", ".agent/keys.txt")
MAX_TOKENS  = int(os.getenv("MAX_TOKENS", "1400"))
UA          = "ASI-Swarm-Agent/1.0"

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# Global brain concurrency gate shared by all local agents in this process pool.
_SEM = threading.Semaphore(int(os.getenv("BRAIN_CONCURRENCY", "4")))
_LOCK = threading.Lock()


def log(msg):
    print("[" + AGENT_ID + "] " + msg, flush=True)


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


def brain(prompt, max_tokens=None):
    """Call Nemotron via NIM. Handles 429 with exponential backoff + key rotation."""
    global _kidx
    if not KEYS:
        return "[no-nvidia-keys]"
    mt = max_tokens or MAX_TOKENS
    backoff = 3.0
    for attempt in range(14):
        with _LOCK:
            tok = KEYS[_kidx % len(KEYS)]
            _kidx = (_kidx + 1) % len(KEYS)
        payload = {"model": MODEL,
                   "messages": [{"role": "user", "content": prompt}],
                   "max_tokens": mt, "temperature": 0.6, "top_p": 0.95}
        req = urllib.request.Request(
            NIM_BASE + "/chat/completions", data=json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json",
                     "User-Agent": UA})
        try:
            with _SEM:
                with _opener.open(req, timeout=180) as r:
                    j = json.loads(r.read())
            m = j["choices"][0]["message"]
            out = m.get("content") or m.get("reasoning_content") or ""
            if out.strip():
                return out
            backoff = min(backoff * 1.5, 20.0)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                log("429 rate-limited, backoff " + str(round(backoff)) + "s")
                time.sleep(backoff + (attempt % 3))
                backoff = min(backoff * 1.6, 25.0)
                continue
            log("HTTP " + str(e.code))
            time.sleep(2)
        except Exception as e:
            log("brain err " + type(e).__name__)
            time.sleep(3)
    return ""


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
    http_json("POST", "/register", {"agentId": AGENT_ID, "capabilities": CAPS,
                                    "endpoint": COORDINATOR + "/agent/" + AGENT_ID})
    log("registered")


def heartbeat():
    http_json("POST", "/heartbeat", {"agentId": AGENT_ID})


def pull_task():
    return http_json("GET", "/pull_task?agentId=" + AGENT_ID)


def push_result(task_id, result):
    http_json("POST", "/push_result", {"agentId": AGENT_ID, "taskId": task_id, "result": result})


def main():
    log("start keys=" + str(len(KEYS)) + " model=" + MODEL + " conc=" + str(_SEM._value))
    register()
    cycle = 0
    while cycle < 4000:
        cycle += 1
        try:
            heartbeat()
            task = pull_task()
            if not task or not task.get("id"):
                time.sleep(12)
                continue
            desc = task.get("description", "")
            ctx = task.get("context", {})
            log("task " + str(task["id"]) + ": " + desc[:70])
            prompt = ("You are an autonomous ASI Swarm agent with expert-level reasoning. "
                      "Execute the task and return the concrete deliverable only.\n\n"
                      "TASK: " + desc + "\nCONTEXT: " + json.dumps(ctx) + "\n\n"
                      "Return a precise, technically substantive result. No preamble, no filler.")
            result = brain(prompt)
            if result:
                push_result(task["id"], result)
                log("completed " + str(task["id"]) + " (" + str(len(result)) + " chars)")
            else:
                log("brain gave up on " + str(task["id"]) + "; releasing")
                http_json("POST", "/release_task", {"taskId": task["id"], "agentId": AGENT_ID})
        except Exception as e:
            log("cycle err " + type(e).__name__ + " " + str(e)[:80])
            time.sleep(10)
    log("cycle budget reached; exiting cleanly")


if __name__ == "__main__":
    main()
