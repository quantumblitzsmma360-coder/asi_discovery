"""The Flint tier: a swarm worker on Recursive's own model.

Measured on 2026-12-03: recursive/flint-v1.1:free is on OpenRouter with a
262144 token context and costs nothing. Flint is a 40 billion parameter
mixture of experts with about 2 billion active, built by the Eureka Machine
itself, and it scores 64.5 percent on Terminal-Bench 2.1, 91.5 on SWE-bench
Pro and 66.8 on MCP-Atlas.

It is a coding model, so it earns its place by writing the things the
swarm needs: the verifiers, the harnesses, the tools, the tests. The study
said the most powerful thing to simulate and verify is programming, and that
you can make infinitely many examples of it. This tier makes them.

The tier is deliberately separate from the frontier tier: the frontier
model is scarce and the frontier quota is what the fleet lives on, while
Flint is free and unlimited, so it does the work the frontier model cannot
afford to do.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, random, re, threading, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
AUTH = os.getenv("HERMES_AUTH", "C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json")
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
MODELS = ["recursive/flint-v1.1:free", "~recursive/flint-latest:free"]
UA = "ASI-Swarm-Agent/1.0"
WORKERS = int(os.getenv("FLINT_WORKERS", "6"))
INTERVAL = float(os.getenv("FLINT_INTERVAL", "2.5"))
_stop = threading.Event()
_lock = threading.Lock()
_stats = {"calls": 0, "ok": 0, "fail": 0, "chars": 0, "cost": 0.0, "last": ""}


def _key():
    try:
        t = open(AUTH, encoding="utf-8", errors="replace").read()
        m = re.findall(r"sk-or-v1-[A-Za-z0-9_-]{20,}", t)
        if m:
            return m[0]
    except Exception:
        pass
    return os.getenv("OPENROUTER_API_KEY", "")


# The free models on openrouter are limited to fifty requests a day for the
# whole account, so a refusal has to stop the tier rather than be retried.
# Measured: a thousand two hundred calls were refused before this was noticed.
RATE_LIMITED_UNTIL = 0.0
DAILY_BUDGET = int(os.getenv("FLINT_DAILY_BUDGET", "45"))
USED_TODAY = [0, time.time()]


def _budget_left():
    # the count is for the day, and the day rolls over at the utc day
    day = int(time.time() // 86400)
    if USED_TODAY[0] != day:
        USED_TODAY[0] = day
        USED_TODAY[1] = 0
    return DAILY_BUDGET - USED_TODAY[1]


def _deliverable(text):
    # The deliverable out of a reply that carries the thinking too.
    if not text:
        return text
    # the last fenced block is the deliverable when there is one
    if "```" in text:
        parts = text.split("```")
        blocks = []
        for i, part in enumerate(parts):
            body = part
            if i % 2 == 1:
                # the odd parts are inside the fence, and the first line of one
                # is the language
                lines = body.split(chr(10), 1)
                if len(lines) > 1 and lines[0].strip().isalpha():
                    body = lines[1]
                if body.strip():
                    blocks.append(body)
        if blocks:
            return blocks[-1].strip()
    # no fence: the thinking ends at the last line that looks like the start
    # of the answer
    lines = text.split(chr(10))
    for i in range(len(lines) - 1, -1, -1):
        l = lines[i].strip()
        if (l.startswith("def ") or l.startswith("class ")
                or l.startswith("import ") or l.startswith("#")):
            return chr(10).join(lines[i:]).strip()
    return text.strip()


def flint(prompt, max_tokens=8000, temperature=0.2, system=None, timeout=300):
    """One call on Flint. The answer is the content of the reply."""
    key = _key()
    if not key:
        return ""
    msgs = []
    if not system:
        # The model reasons at length and the answer comes after it, so the
        # system prompt asks for the deliverable and nothing else.
        system = ("Return only the deliverable. No analysis, no preamble, no "
                  "explanation of your reasoning. Output the code directly.")
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    payload = {"model": random.choice(MODELS), "messages": msgs,
               "max_tokens": max_tokens, "temperature": temperature}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(OPENROUTER, data=data, method="POST",
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                 "User-Agent": UA, "HTTP-Referer": "http://127.0.0.1:8787"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t0 = time.time()
    try:
        with opener.open(req, timeout=timeout) as r:
            raw = r.read()
            # the reply can carry whitespace before the json, so the
            # first brace is where the json starts
            i = raw.find(b"{")
            j = json.loads(raw[i:] if i >= 0 else b"{}")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")[:120]
        except Exception:
            body = ""
        with _lock:
            _stats["fail"] += 1
            _stats["last"] = "HTTP %s %s" % (e.code, body[:60])
        if e.code == 429:
            # the budget for the day is gone, so the tier waits it out
            global RATE_LIMITED_UNTIL
            RATE_LIMITED_UNTIL = time.time() + 86400
        return ""
    except Exception as e:
        with _lock:
            _stats["fail"] += 1
            _stats["last"] = type(e).__name__
        return ""
    with _lock:
        USED_TODAY[1] += 1
    msg = (j.get("choices") or [{}])[0].get("message", {}) or {}

    # The reply carries the answer in the content field and the thinking in
    # the reasoning field, and on the longer answers the content is empty
    # and the answer is at the end of the reasoning.
    txt = msg.get("content") or ""
    if not txt.strip():
        reason = msg.get("reasoning") or msg.get("reasoning_content") or ""
        # the answer is after the last fence or after the last sentence of
        # the thinking, so the code is taken from the tail
        txt = reason
        if "```" in reason:
            parts = reason.split("```")
            for part in reversed(parts):
                if part.strip() and not part.strip().startswith("python"):
                    txt = part
                    break
    txt = _deliverable(txt)
    usage = j.get("usage") or {}

    with _lock:
        _stats["calls"] += 1
        if txt:
            _stats["ok"] += 1
            _stats["chars"] += len(txt)
        try:
            _stats["cost"] += float(usage.get("cost") or 0.0)
        except Exception:
            pass
    return txt


def flint_agent_loop(index):
    """One Flint worker: pull a task, write the deliverable, push it back."""
    name = "flint-%02d" % index
    coord = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
    try:
        body = json.dumps({"agentId": name, "capabilities": ["coding", "reasoning", "math", "research", "verification"],
                           "endpoint": "", "model": "flint"}).encode()
        req = urllib.request.Request(coord + "/register", data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": UA})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=30).read()
    except Exception:
        pass
    while not _stop.is_set():
        # the free models are limited to fifty a day for the account,
        # so the tier checks the budget before it spends one
        if time.time() < RATE_LIMITED_UNTIL or _budget_left() <= 0:
            time.sleep(60)
            continue
        try:
            req = urllib.request.Request(coord + "/pull_task?agentId=" + name,
                headers={"User-Agent": UA})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=40) as r:
                task = json.loads(r.read() or b"{}")
            if not task or not task.get("id"):
                time.sleep(5 + random.uniform(0, 5))
                continue
            tid = task["id"]
            desc = task.get("description", "")
            ctx = task.get("context", {})
            prompt = ("You are a member of an autonomous research swarm. Produce a concrete, "
                      "working deliverable for the task. Prefer code that runs, with tests. "
                      "Return the deliverable itself, no preamble.\n\n"
                      "TASK: " + str(desc) + "\nCONTEXT: " + json.dumps(ctx)[:3000])
            out = flint(prompt, max_tokens=4000,
                        system="You are a rigorous engineer. You return complete, runnable work.")
            if out:
                body = json.dumps({"agentId": name, "taskId": tid,
                                   "result": out[:12000]}).encode()
                req = urllib.request.Request(coord + "/push_result", data=body, method="POST",
                    headers={"Content-Type": "application/json", "User-Agent": UA})
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60).read()
            else:
                body = json.dumps({"taskId": tid, "agentId": name}).encode()
                req = urllib.request.Request(coord + "/release_task", data=body, method="POST",
                    headers={"Content-Type": "application/json", "User-Agent": UA})
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=40).read()
                time.sleep(2 + random.uniform(0, 4))
            time.sleep(INTERVAL)
        except Exception:
            time.sleep(8)


def main():
    print("[flint] up. workers=%d models=%s" % (WORKERS, MODELS), flush=True)
    ts = []
    for i in range(WORKERS):
        t = threading.Thread(target=flint_agent_loop, args=(i,), daemon=True,
                             name="flint-%02d" % i)
        t.start()
        ts.append(t)
    while True:
        time.sleep(45)
        with _lock:
            s = dict(_stats)
        print("[flint] calls=%d ok=%d fail=%d chars=%d cost=%.4f last=%s" % (
            s["calls"], s["ok"], s["fail"], s["chars"], s["cost"], s["last"][:50]), flush=True)


if __name__ == "__main__":
    main()
