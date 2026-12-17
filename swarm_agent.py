"""ASI Swarm autonomous agent - one instance per worker.

Brain: centralised brain service (single rate-limited NIM pool).
Queue: Cloudflare Durable Object coordinator.
Backpressure: the brain service returns 503 when saturated; the agent waits and
retries the SAME task instead of releasing it, so no work is lost.
"""
import json, os, sys, time, threading, urllib.request, urllib.error

AGENT_ID    = sys.argv[1] if len(sys.argv) > 1 else os.getenv("AGENT_ID", "asi-swarm-001")
COORDINATOR = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-hub.23m229.workers.dev")
BRAIN       = os.getenv("BRAIN_SERVICE", COORDINATOR + "/solve")
# the brain used to point at a localhost service that only ever ran on
# the local box. In github actions that address is the agent itself, so
# every cloud agent registered, heartbeated and then produced nothing.
# the hub serves the shared brain, so that is the default now.
CAPS        = os.getenv("CAPABILITIES", "reasoning,coding,math,research,verification").split(",")
UA          = "ASI-Swarm-Agent/1.0"
MAX_WAIT_S  = int(os.getenv("MAX_WAIT_SECONDS", "600"))
# How long the agent may run, and how many tasks it may take. The job
# timeout is eighteen minutes, so the agent stops at sixteen and leaves
# room to push the last result.
MAX_RUN_S = int(os.getenv("SWARM_MAX_RUN_S", "960"))
MAX_CYCLES = int(os.getenv("SWARM_MAX_CYCLES", "40"))
MAX_IDLE = int(os.getenv("SWARM_MAX_IDLE", "3"))
MODEL = os.getenv("MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
NIM_BASE = os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(msg):
    print("[" + AGENT_ID + "] " + msg, flush=True)


def _keys():
    """The NVIDIA keys, from the secret the workflow wrote."""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            ".agent", "keys.txt")
        txt = open(path, encoding="utf-8", errors="replace").read()
    except Exception:
        return []
    out = []
    for line in txt.splitlines():
        line = line.strip()
        if line and line not in out:
            out.append(line)
    return out


def _looks_like_work(txt):
    """Is this a deliverable, or a verdict?

    A classifier answers in the shape of a verdict, and the safety guard
    answered a code request with {"User Safety": "safe"}, which would
    have been passed on as the result.
    """
    t = (txt or "").strip()
    if len(t) < 40:
        return False
    if t.startswith("{") and t.endswith("}") and "safe" in t.lower() and len(t) < 120:
        return False
    return True


def brain_direct(prompt, key, max_tokens=4000):
    """Call NVIDIA directly.

    The cloud agents had no brain to call: the brain service only ever ran
    on the local box, and the agent's default was its own localhost, so
    every agent registered, heartbeated and then produced nothing. The
    keys are in the repository secret, so the agent calls the provider
    itself.
    """
    msgs = [{"role": "user", "content": prompt}]
    payload = {"model": MODEL, "messages": msgs,
               "max_tokens": max_tokens, "temperature": 0.6}
    req = urllib.request.Request(
        NIM_BASE + "/chat/completions",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json", "User-Agent": UA})
    try:
        with _opener.open(req, timeout=240) as r:
            j = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return "", False
    except Exception:
        return "", False
    msg = ((j.get("choices") or [{}])[0].get("message") or {})
    txt = msg.get("content") or msg.get("reasoning_content") or ""
    if not _looks_like_work(txt):
        return "", False
    return txt, True


def certificate_for(track):
    """The certificate for a track, from the same z3 proofs the scientists
    use.

    The settle route already accepts a certificate and records it with
    its own sha256, so the only thing that was missing was a producer.
    Without one, every settlement was prose with no decision attached,
    which is why the ledger had certificates from the older pipeline and
    none from the cloud swarm.

    The proof runs in its own process, because a solver that raises must
    not take the agent down.
    """
    import subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "swarm_scientists.py")
    if not os.path.exists(script):
        return None
    # the python that has z3. The solver is not in the standard
    # interpreter, so the proof is run with whichever interpreter can
    # import it, and the one that is running the agent is the last
    # choice rather than the first.
    candidates = []
    env_py = os.environ.get("Z3_PYTHON")
    if env_py:
        candidates.append(env_py)
    for rel in (".venv_z3/Scripts/python.exe", ".venv_z3/bin/python",
                ".venv/bin/python", "venv/bin/python", "venv/Scripts/python.exe"):
        p = os.path.join(here, rel)
        if os.path.exists(p):
            candidates.append(p)
    candidates.append(sys.executable)
    py = None
    for c in candidates:
        try:
            r = subprocess.run([c, "-c", "import z3"], capture_output=True,
                               text=True, timeout=60)
            if r.returncode == 0:
                py = c
                break
        except Exception:
            continue
    if py is None:
        return None
    try:
        r = subprocess.run(
            [py, "-c",
             "import json,sys;sys.path.insert(0,%r);import swarm_scientists as S;"
             "print(json.dumps(S._safe_track_inproc(%r)))" % (here, track)],
            capture_output=True, text=True, timeout=180)
        for line in (r.stdout or "").splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    cert = json.loads(line)
                except Exception:
                    continue
                if cert.get("kind") in ("proved", "refuted", "blocked"):
                    cert["track"] = track
                    return cert
    except Exception:
        pass
    return None


def brain(prompt):
    # the local brain service first, if it is there
    if BRAIN and not BRAIN.startswith("http://127.0.0.1"):
        payload = {"description": prompt, "context": {"agent": AGENT_ID}}
        req = urllib.request.Request(BRAIN + "/brain/solve", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "User-Agent": UA})
        try:
            with _opener.open(req, timeout=900) as r:
                j = json.loads(r.read() or b"{}")
            out = j.get("result") or ""
            if out:
                return out, True
        except Exception:
            pass
    # then the provider, with each key in turn
    for k in _keys():
        out, ok = brain_direct(prompt, k)
        if ok:
            return out, True
    return "", False


def http_json(method, path, payload=None, timeout=45, retries=0):
    """The coordinator call.

    It used to swallow every error and return an empty dict, so a 503
    from the rationed store looked exactly like an empty queue and the
    agent exited cleanly having done nothing. The status is now kept, and
    a 503 is retried with a pause, because it is a backpressure signal
    and not an answer.
    """
    url = COORDINATOR + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    attempt = 0
    while True:
        try:
            with _opener.open(req, timeout=timeout) as r:
                body = json.loads(r.read() or b"{}")
                if isinstance(body, dict):
                    body["_status"] = r.status
                return body
        except urllib.error.HTTPError as e:
            if e.code == 503 and attempt < retries:
                # the store is rationed, so wait and try the same thing
                attempt += 1
                try:
                    payload_hint = json.loads(e.read() or b"{}")
                except Exception:
                    payload_hint = {}
                wait = int(payload_hint.get("retry_after_seconds") or 20)
                log("the store is rationed, waiting " + str(wait) + "s")
                time.sleep(wait + 3)
                continue
            try:
                err = json.loads(e.read() or b"{}")
            except Exception:
                err = {}
            if isinstance(err, dict):
                err["_status"] = e.code
                return err
            return {"_status": e.code, "_error": str(e)[:110]}
        except Exception as ex:
            if attempt < retries:
                attempt += 1
                time.sleep(10)
                continue
            return {"_status": 0, "_error": type(ex).__name__ + " " + str(ex)[:90]}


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
            # the obligation comes from /claim, which takes a lease. The
            # old /pull_task route is answered with a 404 or a 503 and
            # the worker used to treat both as an empty queue.
            task = http_json("POST", "/claim", {"agentId": AGENT_ID}, retries=3)
            if not task or not task.get("id"):
                if task.get("_status") in (503, 429, 0):
                    # the store is rationed or the call failed, so this
                    # is not an empty queue and the agent must not exit
                    log("the store would not answer, waiting")
                    idle += 1
                    if idle >= MAX_IDLE:
                        log("the store stayed rationed, exiting")
                        break
                    time.sleep(30)
                    continue
                # genuinely nothing to do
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
                # /settle records the work with the agent's identifier on
                # it and the solver decides the claim. /push_result is
                # the old route and is answered with a 503 while the
                # store is rationed.
                # the certificate, from the z3 proof for this track
                cert = None
                tr = (ctx.get("track") or "") if isinstance(ctx, dict) else ""
                if tr:
                    cert = certificate_for(tr)
                    if cert:
                        log("the certificate for " + tr + ": " + str(cert.get("kind"))[:40])
                payload = {"agentId": AGENT_ID, "taskId": tid, "result": result}
                if cert:
                    payload["certificate"] = cert
                done = http_json("POST", "/settle", payload, retries=3)
                if done.get("_status") in (200, 201) or done.get("success"):
                    log("done " + str(tid) + " (" + str(len(result)) + " chars)")
                else:
                    log("the result for " + str(tid) + " was not recorded: "
                        + str(done.get("_error") or done.get("_status"))[:90])
                    http_json("POST", "/release_task", {"taskId": tid, "agentId": AGENT_ID})
            else:
                http_json("POST", "/release_task", {"taskId": tid, "agentId": AGENT_ID})
                log("released " + str(tid) + " after " + str(waited) + "s wait")
        except Exception as e:
            log("cycle err " + type(e).__name__ + " " + str(e)[:70])
            time.sleep(8)
    log("exiting")


if __name__ == "__main__":
    main()
