"""ASI Swarm task generator: keeps a deep, diverse task queue so no agent idles.

Composes thousands of unique, meaningful engineering/research tasks from a
combinatorial bank (thing x domain x aspect), each with a structured context.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, threading, time, urllib.request, urllib.error, itertools

COORD = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
UA = "ASI-Swarm-Agent/1.0"
TARGET_PENDING = int(os.getenv("TARGET_PENDING", "6000"))
BATCH = int(os.getenv("SEED_BATCH", "900"))
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

THINGS = [
    "consensus protocol", "LoRA adapter merge pipeline", "distributed task scheduler",
    "capability negotiation layer", "result verification quorum", "agent memory subsystem",
    "semantic task deduplicator", "failure recovery supervisor", "trust scoring model",
    "result provenance ledger", "rate-limited inference gateway", "agent auction mechanism",
    "collective error taxonomy", "emergent role discovery pass", "speculative task prefilter",
    "cross-agent teaching protocol", "adaptive workload balancer", "byzantine fault detector",
    "reproducibility log writer", "agent sleep-wake scheduler", "clustering router",
    "reward shaping module", "self-play environment generator", "held-out eval harness",
    "model serving cache", "prompt template registry", "cost accounting ledger",
    "anomaly detector for agent outputs", "checkpoint rollforward logic",
    "dependency graph scheduler", "claim verification service", "sparse attention router",
    "batch inference scheduler", "agent identity rotation", "quorum size controller",
    "emergent protocol linter", "agent sandbox policy", "hot-swap adapter protocol",
    "multi-agent debate arbiter", "provenance chain exporter", "resource fairness scheduler",
    "dead-letter queue processor", "capability graph builder", "drift detector",
    "task difficulty estimator", "worker fingerprinting service", "agent liveness prober",
    "schema migration runner", "dependency resolver for tasks", "result deduplicator",
    "collective curiosity driver", "novelty-weighted task sampler", "swarm health dashboard",
    "load shedding controller", "backpressure signal router", "task lease renewal service",
    "consensus-weighted adapter merger", "gradient aggregation service",
    "agent-to-agent credential broker", "cooldown scheduler", "retry policy engine",
]

DOMAINS = [
    "heterogeneous agent fleets", "edge workers", "GPU clusters", "sparse mobile agents",
    "private air-gapped nodes", "multi-tenant deployments", "cross-region swarms",
    "bursty serverless pools", "single-board compute", "mixed-vendor hardware",
    "high-latency satellite links", "rate-limited free-tier APIs",
    "containers without GPUs", "elastic autoscaling groups", "agent meshes with churn",
    "vendors with divergent tooling", "batch inference queues", "streaming agent workers",
    "isolated compliance zones", "peer-to-peer agent networks",
]

ASPECTS = [
    "using quorum voting", "with Byzantine fault tolerance", "with adaptive quorum size",
    "under partial network partitions", "with bounded tail latency",
    "with priority-aware scheduling", "with deterministic seeding",
    "with crash consistency guarantees", "with backpressure propagation",
    "with idempotent retries", "with graceful degradation", "with fairness constraints",
    "with cost ceilings", "with audit logging", "with conflict resolution",
    "with trust-weighted routing", "with hot-path caching", "with admission control",
    "with rate-limit compliance", "with reproducible builds", "with zero-trust verification",
    "with adversarial input resistance", "with cross-region replication",
    "with automatic scale-out", "with precise attribution", "with hysteresis control",
]

EXTRA = [
    "Return concrete, runnable code or a precise formal specification. No preamble.",
    "Include failure-mode analysis and the exact interface it exposes.",
    "Include the verification method that proves it works. No preamble.",
    "Include complexity analysis and the parameter values that matter. No preamble.",
    "Include a worked example and the edge cases it must survive. No preamble.",
    "Include the invariants it maintains and how they are checked. No preamble.",
]


def http(url, method="GET", payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _o.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except Exception:
        return 0, {}


def gen_tasks(start, count):
    out = []
    combos = itertools.cycle(itertools.product(THINGS, DOMAINS, ASPECTS))
    for i in range(count):
        thing, domain, aspect = next(combos)
        extra = EXTRA[(start + i) % len(EXTRA)]
        out.append({
            "id": "gen-%08d" % (start + i),
            "description": ("Design and implement %s for %s %s. %s"
                            % (thing, domain, aspect, extra)),
            "requiredCapabilities": ["reasoning", "coding"],
            "context": {"thing": thing, "domain": domain, "aspect": aspect,
                        "seed": 137, "source": "generator"},
        })
    return out


def main():
    print("[gen] up. target_pending=" + str(TARGET_PENDING), flush=True)
    seq = 0
    while True:
        st, stats = http(COORD + "/stats")
        pending = stats.get("pendingTasks", 0) if isinstance(stats, dict) else 0
        if pending < TARGET_PENDING:
            tasks = gen_tasks(seq, BATCH)
            seq += BATCH
            made = 0
            for t in tasks:
                s, r = http(COORD + "/submit_task", "POST", t)
                if r.get("success"):
                    made += 1
            print("[gen] seeded " + str(made) + " tasks (pending=" + str(pending) + ")", flush=True)
        else:
            print("[gen] queue healthy pending=" + str(pending), flush=True)
        time.sleep(20)


if __name__ == "__main__":
    main()
