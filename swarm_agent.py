"""ASI Swarm autonomous agent - one instance per worker.

Brain: centralised brain service (single rate-limited NIM pool).
Queue: Cloudflare Durable Object coordinator.
Backpressure: the brain service returns 503 when saturated; the agent waits and
retries the SAME task instead of releasing it, so no work is lost.
"""
import json, os, sys, time, threading, urllib.request, urllib.error

AGENT_ID    = sys.argv[1] if len(sys.argv) > 1 else os.getenv("AGENT_ID", "asi-swarm-001")
COORDINATOR = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-hub.23m229.workers.dev")
BRAIN       = os.getenv("BRAIN_SERVICE", "http://127.0.0.1:8788")
CAPS        = os.getenv("CAPABILITIES", "reasoning,coding,math,research,verification").split(",")
UA          = "ASI-Swarm-Agent/1.0"
MAX_WAIT_S  = int(os.getenv("MAX_WAIT_SECONDS", "600"))
# How long the agent may run, and how many tasks it may take. The job
# timeout is eighteen minutes, so the agent stops at sixteen and leaves
# room to push the last result.
MAX_RUN_S = int(os.getenv("SWARM_MAX_RUN_S", "960"))
MAX_CYCLES = int(os.getenv("SWARM_MAX_CYCLES", "40"))
MAX_IDLE = int(os.getenv("SWARM_MAX_IDLE", "3"))

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(msg):
    print("[" + AGENT_ID + "] " + msg, flush=True)


def brain(prompt):
    payload = {"description": prompt, "context": {"agent": AGENT_ID}}
    req = urllib.request.Request(BRAIN + "/brain/solve", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _opener.open(req, timeout=900) as r:
            j = json.loads(r.read() or b"{}")
        out = j.get("result") or ""
        if out:
            return out, True
        return "", False
    except urllib.error.HTTPError as e:
        if e.code in (429, 503):
            return "", False   # saturated -> retry, do not release
        return "", False
    except Exception:
        return "", False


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


def main():
    log("start brain=" + BRAIN)
    register()
    cycle = 0
    idle = 0
    # The agent does a bounded number of tasks and then exits cleanly.
    # It used to loop forever, so the job was always killed by the
    # timeout and the task in flight was lost with it. The run has to end
    # before the next scheduled run begins.
    deadline = time.time() + MAX_RUN_S
    while cycle < MAX_CYCLES and time.time() < deadline:
        cycle += 1
        try:
            heartbeat()
            task = http_json("GET", "/pull_task?agentId=" + AGENT_ID)
            if not task or not task.get("id"):
                # nothing to do, so stop rather than spin on an empty queue
                idle += 1
                if idle >= MAX_IDLE:
                    log("the queue is empty, exiting")
                    break
                time.sleep(10)
                continue
            idle = 0
            tid = task["id"]
            desc = task.get("description", "")
            ctx = task.get("context", {})
            prompt = ("You are an autonomous ASI Swarm agent with expert-level reasoning. "
                      "Execute the task and return the concrete deliverable only.\n\n"
                      "TASK: " + desc + "\nCONTEXT: " + json.dumps(ctx) + "\n\n"
                      "Return a precise, technically substantive result. No preamble, no filler.")
            # Retry the SAME task until the brain succeeds or we exceed the wait budget.
            waited = 0
            result = ""
            while waited < MAX_WAIT_S:
                result, ok = brain(prompt)
                if ok:
                    break
                waited += 5
                time.sleep(5)
            if result:
                http_json("POST", "/push_result", {"agentId": AGENT_ID, "taskId": tid,
                                                  "result": result})
                log("done " + str(tid) + " (" + str(len(result)) + " chars)")
            else:
                http_json("POST", "/release_task", {"taskId": tid, "agentId": AGENT_ID})
                log("released " + str(tid) + " after " + str(waited) + "s wait")
        except Exception as e:
            log("cycle err " + type(e).__name__ + " " + str(e)[:70])
            time.sleep(8)
    log("exiting")


if __name__ == "__main__":
    main()
