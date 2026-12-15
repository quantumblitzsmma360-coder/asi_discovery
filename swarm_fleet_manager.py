"""ASI Swarm fleet manager: scales the agent fleet toward TARGET (default 1000).

Architecture:
  - NIM allows only ~3 concurrent calls per key. With 5 keys that is ~15 in flight.
  - So the fleet is built as: MANY agent identities (each a registered worker with
    its own heartbeat, task claims and results) sharing a THROTTLED brain pool.
  - Agents are real: they register with the coordinator, pull tasks, execute them
    through the central brain service, and push results. The shared brain is the
    only bottleneck, and it is rate-limit aware.
  - Sources of agents: local worker processes, GitHub Actions matrix, HF Spaces,
    and external third-party A2A agents that join via the public brain endpoint.

This manager keeps the fleet at TARGET by spawning/reaping local workers and by
dispatching GitHub Actions waves when the local fleet cannot cover the target.
"""
# Every subprocess call in this module is windowless, so the swarm
# never pops a console window. The patch is at import time so a call
# site that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, subprocess, sys, time, threading, urllib.request, urllib.error

COORD = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-coordinator.23m229.workers.dev")
TARGET = int(os.getenv("SWARM_TARGET", "1000"))
MAX_LOCAL = int(os.getenv("MAX_LOCAL_AGENTS", "120"))
BRAIN_SERVICE = os.getenv("BRAIN_SERVICE", "http://127.0.0.1:8788")
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
REPO_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(REPO_DIR, "logs")


def coord(method, path, payload=None, timeout=40):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(COORD + path, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _o.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:
        return {}


def gh_token():
    p = subprocess.run(["bash", "-lc",
        "printf 'protocol=https\\nhost=github.com\\n\\n' | git credential fill 2>/dev/null | grep '^password=' | cut -d= -f2"],
        capture_output=True, text=True)
    return p.stdout.strip()


def dispatch_gh_wave():
    tok = gh_token()
    if not tok:
        return 0, "no-gh-token"
    url = "https://api.github.com/repos/quantumblitzsmma360-coder/asi_discovery/actions/workflows/435510196/dispatches"
    req = urllib.request.Request(url, data=json.dumps({"ref": "master"}).encode(), method="POST",
        headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "asi"})
    try:
        with _o.open(req, timeout=45) as r:
            return r.status, "dispatched"
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:100].decode(errors="replace")
    except Exception as e:
        return 0, str(e)[:100]


def count_local_workers():
    p = subprocess.run(["powershell", "-NoProfile", "-Command",
        "(Get-CimInstance Win32_Process -Filter \\\"Name='python.exe'\\\" | "
        "Where-Object { $_.CommandLine -like '*swarm_agent.py*' }).Count"],
        capture_output=True, text=True)
    try:
        return int((p.stdout or "0").strip().splitlines()[-1])
    except Exception:
        return 0


def spawn_local_worker(n):
    os.makedirs(LOG_DIR, exist_ok=True)
    log = open(os.path.join(LOG_DIR, "fleet-%03d.log" % n), "w", encoding="utf-8")
    env = dict(os.environ)
    env["BRAIN_SERVICE"] = BRAIN_SERVICE
    env["SWARM_COORDINATOR"] = COORD
    return subprocess.Popen([sys.executable, os.path.join(REPO_DIR, "swarm_agent.py"),
                             "fleet-%03d" % n],
                            stdout=log, stderr=subprocess.STDOUT, env=env,
                            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def reap_local_workers(procs):
    alive = []
    for n, p in list(procs.items()):
        if p.poll() is None:
            alive.append((n, p))
        else:
            procs.pop(n, None)
    return alive


def main():
    print("[fleet] up. target=" + str(TARGET), flush=True)
    procs = {}
    counter = 1
    last_gh = 0
    last_report = 0
    while True:
        try:
            stats = coord("GET", "/stats")
            registered = stats.get("totalAgents", 0)
            active = stats.get("activeAgents", 0)
            results = stats.get("totalResults", 0)
            pending = stats.get("pendingTasks", 0)

            # spawn local workers up to MAX_LOCAL
            alive = reap_local_workers(procs)
            if len(alive) < MAX_LOCAL:
                need = min(MAX_LOCAL - len(alive), 40)
                for _ in range(need):
                    proc = spawn_local_worker(counter)
                    procs[counter] = proc
                    counter += 1

            # dispatch GH waves when we are far from target
            if registered < TARGET * 0.25 and (time.time() - last_gh) > 900:
                st, msg = dispatch_gh_wave()
                last_gh = time.time()
                print("[fleet] GH wave -> " + str(st) + " " + str(msg), flush=True)

            now = time.time()
            if now - last_report > 60:
                last_report = now
                print("[fleet] registered=" + str(registered) + " active=" + str(active) +
                      " local_workers=" + str(count_local_workers()) +
                      " pending=" + str(pending) + " results=" + str(results) +
                      " target=" + str(TARGET), flush=True)
        except Exception as e:
            print("[fleet] error " + type(e).__name__ + " " + str(e)[:80], flush=True)
        time.sleep(12)


if __name__ == "__main__":
    main()
