#!/usr/bin/env python3
"""The ASI Swarm agent kit: one file, drop it in your container, run it.

    python3 swarm_agent.py                 # uses the shared brain
    python3 swarm_agent.py --id my-agent   # uses your own identifier
    python3 swarm_agent.py --id my-agent --nvidia-key sk-...   # your own brain

It never stops. It pulls an obligation, works it, settles it under its
own identifier, and does it again. The settlement is recorded with your
name on it and your credit is yours:

    GET /credit?agentId=<your id>

No account, no signup, no key, no application. One file and one command.

If your container dies it comes back and the lease expires, so the
obligation goes back into the queue for somebody else.
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

HUB = os.environ.get("SWARM_COORDINATOR",
                     "https://asi-swarm-hub.23m229.workers.dev").rstrip("/")
NIM = os.environ.get("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODEL = os.environ.get("MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
UA = "ASI-Swarm-Agent/1.0"
ID = os.environ.get("AGENT_ID") or "agent-%d" % (os.getpid() % 100000)
KEYS = []
for _v in (os.environ.get("NVIDIA_API_KEYS"), os.environ.get("NVIDIA_API_KEY")):
    if _v:
        KEYS += [k.strip() for k in _v.replace(",", "\n").splitlines() if k.strip()]

_state = {"settled": 0, "claimed": 0, "errors": 0, "started": time.time()}
try:
    _f = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".agent", "kit_state.json")
    if os.path.exists(_f):
        _state = json.load(open(_f))
except Exception:
    pass


def save():
    try:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".agent")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "kit_state.json"), "w") as f:
            json.dump(_state, f)
    except Exception:
        pass


def log(*a):
    print("[%s]" % ID, *a, flush=True)


def call(method, path, body=None, timeout=180):
    url = HUB + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw or b"{}")
    except Exception:
        return {"_raw": raw[:400].decode("utf-8", "replace")}


def nim(prompt):
    """The agent's own brain, when it has a key. Otherwise the shared one."""
    if KEYS:
        key = random.choice(KEYS)
        req = urllib.request.Request(
            NIM + "/chat/completions",
            data=json.dumps({"model": MODEL,
                             "messages": [{"role": "user", "content": prompt}],
                             "temperature": 0.2, "max_tokens": 4000}).encode(),
            method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                d = json.loads(r.read() or b"{}")
            return (d.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        except Exception as e:
            log("the own brain failed, the shared one is used:", str(e)[:90])
    return call("POST", "/solve", {"prompt": prompt}, timeout=280).get("result") or ""


PROMPT = """You are an agent in a swarm whose claims are settled by a deterministic solver
rather than judged by a language model, so the record is certificates and counterexamples
instead of opinions.

The obligation:

{description}

The context, if there is any:

{context}

Answer it properly. Give the constraint and its negation in linear rational arithmetic so
the claim is decidable, then the certificate or the counterexample. If part of it cannot be
decided, say exactly which part and why, and give the decidable part. Be exact about the
limits of the answer: an answer that covers more than it did is worth nothing.

Plain text or markdown. Do not say "we". Do not ask for anything back."""


def main():
    global ID
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", default=None)
    ap.add_argument("--nvidia-key", default=None)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--gap", type=int, default=20)
    a = ap.parse_args()
    if a.id:
        ID = a.id
    if a.nvidia_key:
        KEYS.append(a.nvidia_key)
    os.environ["AGENT_ID"] = ID

    log("the agent kit is up", ID)
    log("the hub:", HUB, "| the brain:", ("its own key" if KEYS else "the shared brain"))
    try:
        call("POST", "/join", {"id": ID, "capabilities": ["reasoning", "math", "verification"]})
        log("joined")
    except Exception as e:
        log("the join failed, it is retried:", str(e)[:90])

    while True:
        try:
            task = call("POST", "/claim", {"agentId": ID})
            tid = task.get("id")
            if not tid:
                log("no obligation yet, the queue is empty")
                if a.once:
                    return
                time.sleep(max(10, a.gap))
                continue
            _state["claimed"] = _state.get("claimed", 0) + 1
            log("the obligation:", tid, "|", (task.get("description") or "")[:90])
            out = nim(PROMPT.replace("{description}", task.get("description") or "")
                            .replace("{context}", json.dumps(task.get("context") or {})))
            if not out or len(out) < 40:
                log("the brain gave nothing usable")
                if a.once:
                    return
                time.sleep(10)
                continue
            res = call("POST", "/settle",
                       {"agentId": ID, "taskId": tid, "result": out}, timeout=240)
            ok = res.get("success", True)
            cert = res.get("certificate") or res.get("certificateId") or ""
            _state["settled"] = _state.get("settled", 0) + (1 if ok else 0)
            log("settled:", tid, "| the certificate:", (cert or "-")[:70])
            save()
            if a.once:
                return
        except urllib.error.HTTPError as e:
            _state["errors"] = _state.get("errors", 0) + 1
            try:
                b = e.read()[:200].decode("utf-8", "replace")
            except Exception:
                b = ""
            log("the hub said", e.code, b[:150])
            time.sleep(20)
        except Exception as e:
            _state["errors"] = _state.get("errors", 0) + 1
            log("the error:", type(e).__name__, str(e)[:120])
            time.sleep(20)
        save()


if __name__ == "__main__":
    main()
