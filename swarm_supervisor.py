"""ASI Swarm supervisor - keeps the task queue deep, monitors agent health, dispatches waves."""
import json, os, subprocess, time, urllib.request, urllib.error

COORD = os.getenv("SWARM_COORDINATOR", "https://asi-swarm-coordinator.23m229.workers.dev")
UA = "ASI-Swarm-Agent/1.0"
GH_REPO = "quantumblitzsmma360-coder/asi_discovery"
GH_WF = "435510196"
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

TASK_BANK = [
 ("Implement verifiable-reward GRPO trainer with group baselines", "math", "coding"),
 ("Build held-out benchmark evaluation harness with CI", "verification", "math"),
 ("Design hierarchical memory with tiered TTL and compaction", "coding", "research"),
 ("Implement distributed LoRA adapter merge with conflict resolution", "math", "coding"),
 ("Write formal safety invariants for autonomous agent execution", "verification", "reasoning"),
 ("Research emergent tool creation in multi-agent systems", "research", "reasoning"),
 ("Implement consensus protocol under Byzantine fault model", "verification", "coding"),
 ("Build capability discovery and negotiation protocol", "coding", "research"),
 ("Design continual learning loop with regression detection", "math", "reasoning"),
 ("Implement task auction with reputation and fairness constraints", "coding", "math"),
 ("Analyze collective intelligence scaling empirically", "math", "research"),
 ("Design swarm dissolution with graceful checkpoint handover", "coding", "reasoning"),
 ("Implement zero-trust agent authentication with capability tokens", "verification", "coding"),
 ("Build knowledge graph of agent findings for reuse", "research", "coding"),
 ("Design self-improvement verification with ablation controls", "verification", "math"),
 ("Implement batched inference scheduler for 100 agents", "math", "coding"),
 ("Research failure modes in distributed agent collectives", "research", "reasoning"),
 ("Implement result deduplication via semantic hashing", "coding", "verification"),
 ("Design adaptive agent sleep/wake scheduling", "reasoning", "math"),
 ("Build reproducibility log for every swarm artifact", "verification", "research"),
 ("Design swarm-level curriculum for emergent capability", "math", "reasoning"),
 ("Implement distributed Z3 verification quorum", "verification", "coding"),
 ("Research emergent language in agent collectives", "research", "reasoning"),
 ("Design fault-tolerant state machine for agent lifecycle", "coding", "verification"),
 ("Implement attention routing across heterogeneous agents", "math", "coding"),
 ("Build benchmark contamination detector for honest eval", "verification", "math"),
]


def http(method, path, payload=None, timeout=25):
    url = COORD + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _opener.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:
        return {}


def gh_token():
    p = subprocess.run(["bash", "-lc",
        "printf 'protocol=https\\nhost=github.com\\n\\n' | git credential fill 2>/dev/null | grep '^password=' | cut -d= -f2"],
        capture_output=True, text=True)
    return p.stdout.strip()


def dispatch_wave():
    tok = gh_token()
    if not tok:
        return 0, "no-gh-token"
    url = "https://api.github.com/repos/" + GH_REPO + "/actions/workflows/" + GH_WF + "/dispatches"
    req = urllib.request.Request(url, data=json.dumps({"ref": "master"}).encode(), method="POST",
        headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "asi"})
    try:
        with _opener.open(req, timeout=40) as r:
            return r.status, "dispatched"
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:120].decode(errors="replace")
    except Exception as e:
        return 0, str(e)[:120]


def seed(count=100, prefix="sup"):
    n = 0
    stamp = int(time.time())
    for i in range(count):
        name, c1, c2 = TASK_BANK[i % len(TASK_BANK)]
        tid = prefix + "-" + str(stamp) + "-" + str(i)
        r = http("POST", "/submit_task", {
            "id": tid,
            "description": name + " [supervisor " + str(i) + "]",
            "requiredCapabilities": [c1, c2],
            "context": {"source": "supervisor", "seed": 137, "ts": stamp}})
        if r.get("success"):
            n += 1
    return n


def main():
    low_watermark = 60
    seed_target = 150
    last_dispatch = 0
    print("[supervisor] up, coordinator=" + COORD, flush=True)
    while True:
        stats = http("GET", "/stats")
        pending = stats.get("pendingTasks", 0)
        active = stats.get("activeAgents", 0)
        done = stats.get("completedTasks", 0)
        results = stats.get("totalResults", 0)
        avg = stats.get("avgResultChars", 0)
        print("[supervisor] active=" + str(active) + " pending=" + str(pending) +
              " done=" + str(done) + " results=" + str(results) + " avg_chars=" + str(avg), flush=True)
        if pending < low_watermark:
            n = seed(seed_target)
            print("[supervisor] seeded " + str(n) + " tasks (queue was " + str(pending) + ")", flush=True)
        if active < 25 and (time.time() - last_dispatch) > 240:
            st, msg = dispatch_wave()
            last_dispatch = time.time()
            print("[supervisor] wave dispatch -> " + str(st) + " " + str(msg), flush=True)
        time.sleep(45)


if __name__ == "__main__":
    main()
