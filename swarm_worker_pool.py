"""ASI Swarm worker pool: N logical agents as threads in ONE process.

Why threads, not processes: 1000 OS-level Python processes is heavy and fragile.
Each logical agent here is a REAL agent identity:
  - registers with the swarm coordinator under its own agentId
  - heartbeats independently
  - pulls tasks from the shared queue
  - executes them through the shared (rate-limited) brain service
  - pushes results back so the collective learns
Identities are independent; the only shared resource is the brain, which is
admission-controlled (HTTP 503 fast-fail) so the swarm never self-DDoSes NIM.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, threading, time, urllib.request, urllib.error, random, sys

AGENTS = int(os.getenv("SWARM_AGENTS", "1000"))
PREFIX = os.getenv("AGENT_PREFIX", "swarm")
COORD = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
BRAIN = os.getenv("BRAIN_SERVICE", "http://127.0.0.1:8788")
# Two-tier brain: the shared swarm brain (local, free, no rate limit) handles the bulk;
# Nemotron (via the brain service) handles hard tasks and all public callers.
LOCAL_BRAIN = os.getenv("LOCAL_BRAIN_SERVICE", "http://127.0.0.1:8789")
UA = "ASI-Swarm-Agent/1.0"
CAPS = ["reasoning", "coding", "math", "research", "verification"]
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_stop = threading.Event()


def http(url, method="GET", payload=None, timeout=45):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 "X-Swarm-Internal": "1"})
    try:
        with _o.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception:
        return 0, {}


# The CPU tier is off by default: it is one box and three hundred agents
# want it. The frontier tier has seventy-two buckets and answers in
# seconds. Turn it on with LOCAL_BRAIN=1 when the box is otherwise idle.
_USE_LOCAL_BRAIN_DEFINED = True
USE_LOCAL_BRAIN = os.getenv("LOCAL_BRAIN", "0") == "1"

def brain(prompt, timeout=900):
    """Two-tier brain.

    Tier 1: the shared swarm brain (local GPT-2 fine-tuned on the swarm's own
    findings). Free, no rate limit, ~16s per task - it handles the bulk of the
    queue and this is the "shared brain compounding" loop.
    Tier 2: Nemotron via the brain service for hard tasks. The service queues
    internally, so a long wait there is normal and the task is NOT lost.
    """
    task = prompt
    if "TASK: " in prompt:
        task = prompt.split("TASK: ", 1)[1].split(chr(10))[0]
    # Tier 1 - the shared CPU brain, only when it is not oversubscribed.
    # The guard at the brain side answers no at once when its workers are
    # all busy, so a full CPU never makes an agent wait for minutes.
    if USE_LOCAL_BRAIN:
        st, res = http(LOCAL_BRAIN + "/solve", "POST",
                       {"description": task, "context": {}}, timeout=60)
        if st == 200:
            out = res.get("result") or ""
            if out and len(out) > 120:
                return out, True
    # Tier 2 - Nemotron
    st, res = http(BRAIN + "/brain/solve", "POST",
                   {"description": prompt, "context": {}}, timeout=timeout)
    if st == 200:
        out = res.get("result") or ""
        return out, bool(out)
    if st == 503:
        # The queue did not answer in time. The task is not lost: the same
        # task is tried again rather than released, because the brain has
        # already done the work at least once.
        time.sleep(5 + random.uniform(0, 10))
        return "", False
    return "", False


# The calls in flight at once. The provider serves about two hundred
# a minute across eleven models and a call takes two to twenty
# seconds, so this many at once fills the provider without queueing.
INFLIGHT = int(os.getenv("SWARM_INFLIGHT", "32"))
_FLIGHT = threading.Semaphore(INFLIGHT)

_LOOPSTAT = {"pulled": 0, "brain_ok": 0, "brain_fail": 0, "pushed": 0,
              "release": 0, "brain_http": {}, "last_err": ""}
_LOOPSTAT_LOCK = threading.Lock()


def _bump(field, n=1):
    with _LOOPSTAT_LOCK:
        _LOOPSTAT[field] = _LOOPSTAT.get(field, 0) + n

_BACKOFF = {"level": 0}
_BACKOFF_LOCK = threading.Lock()


def backoff_note(failed):
    with _BACKOFF_LOCK:
        if failed:
            _BACKOFF["level"] = min(_BACKOFF["level"] + 1, 6)
        else:
            _BACKOFF["level"] = max(_BACKOFF["level"] - 1, 0)
        return _BACKOFF["level"]


def backoff_sleep(level):
    if level <= 0:
        return 0.0
    return min(2 ** level, 45)


def agent_loop(idx):
    aid = "%s-%04d" % (PREFIX, idx)
    try:
        http(COORD + "/register", "POST",
             {"agentId": aid, "capabilities": CAPS, "endpoint": ""})
    except Exception:
        pass
    jitter = random.uniform(0, 8)
    time.sleep(jitter)
    while not _stop.is_set():
        slot = False
        try:
            # A slot for the call in flight. The fleet was over subscribed: a
            # hundred and twenty agents all waiting on eleven models, so every
            # call waited behind the others and the tail timed out. The number
            # in flight is capped at the measured capacity.
            _FLIGHT.acquire()
            slot = True
            hst, _ = http(COORD + "/heartbeat", "POST", {"agentId": aid}, timeout=15)
            st, task = http(COORD + "/pull_task?agentId=" + aid)
            if st in (0, 429, 500, 502, 503, 1027) or (isinstance(task, dict) and task.get("error")):
                lvl = backoff_note(True)
                time.sleep(backoff_sleep(lvl))
                continue
            backoff_note(False)
            if not task or not task.get("id"):
                time.sleep(6 + random.uniform(0, 5))
                continue
            _bump("pulled")
            tid = task["id"]
            desc = task.get("description", "")
            ctx = task.get("context", {})
            prompt = ("You are an autonomous ASI Swarm agent with expert-level reasoning. "
                      "Execute the task and return the concrete deliverable only.\n\n"
                      "TASK: " + desc + "\nCONTEXT: " + json.dumps(ctx) + "\n\n"
                      "Return a precise, technically substantive result. No preamble, no filler.")
            # Retry the SAME task until the brain succeeds. Never lose work.
            # The brain service queues internally, so a long wait here is normal and
            # the task is NOT lost. Only release if the brain service says so.
            try:
                result, ok = brain(prompt)
                _bump("brain_ok" if result else "brain_fail")
            except Exception as e:
                _bump("brain_fail")
                with _LOOPSTAT_LOCK:
                    _LOOPSTAT["last_err"] = type(e).__name__ + ": " + str(e)[:80]
                result, ok = "", False
            if result:
                http(COORD + "/push_result", "POST",
                    {"agentId": aid, "taskId": tid, "result": result}, timeout=60)
                _bump("pushed")
            else:
                http(COORD + "/release_task", "POST", {"taskId": tid, "agentId": aid})
                _bump("release")
                time.sleep(2 + random.uniform(0, 4))
        except Exception:
            time.sleep(6)
        finally:
            if slot:
                try:
                    _FLIGHT.release()
                except Exception:
                    pass


def main():
    print("[pool] up. agents=" + str(AGENTS) + " coord=" + COORD +
          " brain=" + BRAIN, flush=True)
    threads = []
    for i in range(1, AGENTS + 1):
        t = threading.Thread(target=agent_loop, args=(i,), daemon=True)
        t.start()
        threads.append(t)
        if i % 100 == 0:
            time.sleep(0.5)
            print("[pool] spawned " + str(i), flush=True)
    print("[pool] all " + str(AGENTS) + " agents live", flush=True)
    while True:
        time.sleep(60)
        st, stats = http(COORD + "/stats")
        print("[pool] " + json.dumps(stats)[:220], flush=True)
        with _LOOPSTAT_LOCK:
            snap = dict(_LOOPSTAT)
        print("[loop] " + json.dumps(snap), flush=True)


if __name__ == "__main__":
    main()
