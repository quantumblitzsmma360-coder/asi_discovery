
"""The GitHub-backed queue for the ASI swarm.

The cloudflare free tier has hard daily limits. The kv has a thousand
writes a day and the d1 has five million row reads a day, and both are
exhausted often enough that a queue which depends on them is a queue
which stops working.

Github has no such cap and the token works, so the queue lives in the
repository:

    .agent/queue.json     the pending obligations
    .agent/claims.jsonl   one line per claim and per settled result

The claim is an append to the claims log and a read of the queue. The
append is a put of the whole file, so a concurrent claim can lose the
race, and the loser retries. At a hundred agents with a few claims a
minute the retry settles in one or two rounds.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, threading, time, urllib.request, urllib.error

ROOT = r"C:\Users\Kashy\asi_discovery"
os.chdir(ROOT)
TOKEN_FILE = os.path.join(ROOT, ".agent", "gh_token.txt")
REPO = "https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery"
QUEUE_PATH = ".agent/queue.json"
CLAIMS_PATH = ".agent/claims.jsonl"
UA = "ASI-Swarm-Agent/1.0"
_lock = threading.Lock()


def _token():
    try:
        return open(TOKEN_FILE, encoding="utf-8").read().strip()
    except Exception:
        return ""


def _call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(REPO + path, data=data, method=method,
        headers={"Authorization": "Bearer " + _token(),
                 "Accept": "application/vnd.github+json", "User-Agent": UA,
                 "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=90) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:100]}


def _read_text(path):
    import base64
    st, d = _call("GET", "/contents/" + path)
    if st != 200:
        return "", None
    try:
        return base64.b64decode(d.get("content") or "").decode("utf-8", "replace"), d.get("sha")
    except Exception:
        return "", d.get("sha")


def _write_text(path, text, sha=None):
    import base64
    payload = {"message": "the swarm queue: " + path,
               "content": base64.b64encode(text.encode()).decode()}
    if sha:
        payload["sha"] = sha
    st, d = _call("PUT", "/contents/" + path, payload)
    return st


def queue():
    """The pending obligations."""
    txt, sha = _read_text(QUEUE_PATH)
    if not txt:
        return []
    try:
        j = json.loads(txt)
    except Exception:
        return []
    if isinstance(j, dict):
        return j.get("tasks") or []
    return j if isinstance(j, list) else []


def claims():
    """The claim log, one json object per line."""
    txt, sha = _read_text(CLAIMS_PATH)
    out = []
    for line in (txt or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _append_claim(record):
    """Append one line to the claims log."""
    txt, sha = _read_text(CLAIMS_PATH)
    line = json.dumps(record, separators=(",", ":")) + "\n"
    return _write_text(CLAIMS_PATH, (txt or "") + line, sha)


def claim(agent_id):
    """Take one obligation for the agent.

    The task is the first one in the queue that is not already claimed
    by somebody. The claim is written to the log, and the whole thing is
    retried when another agent wrote first.
    """
    for attempt in range(6):
        with _lock:
            tasks = queue()
            if not tasks:
                return None
            taken = set()
            for c in claims():
                if c.get("kind") == "claim" and c.get("task"):
                    taken.add(c["task"])
            pick = None
            for t in tasks:
                tid = t.get("id") if isinstance(t, dict) else str(t)
                if tid and tid not in taken:
                    pick = t
                    break
            if pick is None:
                return None
            tid = pick.get("id") if isinstance(pick, dict) else str(pick)
            rec = {"kind": "claim", "task": tid, "agent": agent_id,
                   "at": int(time.time())}
            st = _append_claim(rec)
            if st in (200, 201):
                return pick
            # somebody else wrote first. the loop reads again.
        time.sleep(0.7 + attempt * 0.4)
    return None


def settle(agent_id, task_id, result, certificate=None):
    """Record the settled result."""
    rec = {"kind": "settled", "task": task_id, "agent": agent_id,
           "chars": len(result or ""), "at": int(time.time())}
    if certificate:
        rec["certificate"] = certificate
    st = _append_claim(rec)
    return st in (200, 201)


def credit(agent_id):
    """How many the agent has settled."""
    n = 0
    for c in claims():
        if c.get("kind") == "settled" and c.get("agent") == agent_id:
            n += 1
    working = None
    for c in reversed(claims()):
        if c.get("agent") == agent_id and c.get("kind") == "claim":
            working = c.get("task")
            break
    return n, working


def roster():
    """Who is working now."""
    out = {}
    for c in claims():
        if c.get("kind") == "claim":
            out[c.get("agent")] = c.get("task")
        elif c.get("kind") == "settled":
            out.pop(c.get("agent"), None)
    return out


def put_queue(tasks):
    """Write the queue file."""
    import base64
    payload = {"message": "the swarm queue",
               "content": base64.b64encode(json.dumps({"tasks": tasks}).encode()).decode()}
    st, d = _call("GET", "/contents/" + QUEUE_PATH)
    if st == 200:
        payload["sha"] = d.get("sha")
    return _call("PUT", "/contents/" + QUEUE_PATH, payload)[0]
