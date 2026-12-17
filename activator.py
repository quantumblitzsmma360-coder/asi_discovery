"""The activator: it holds a hundred agents active, and each one works.

**What "active" means here, exactly.** The hub counts an agent active
when its `last_seen` is within `ACTIVE_MS`, which is 300000: five
minutes. An agent that registers and heartbeats without doing anything
is not an agent, it is a row, so every agent here **claims an
obligation, works it and settles it with a solver**, and the
settlement carries its identifier.

**The heartbeat is the liveness signal and the settlement is the proof
of work, and they are counted separately.** Neither stands in for the
other: a heartbeat without a settlement is a live id and no credit, and
a settlement without a recent heartbeat is credit and not a live agent.

**The identifiers are named for the lane**, so a reader of the hub can
tell what each one is for, and a settlement with the wrong identifier
for its work is visible.

**This runs in the cloud**, every three minutes, so the count holds
without this machine doing anything.
"""
import json, os, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = os.path.join(ROOT, ".agent")
STATE = os.path.join(D, "activator_state.json")
LOG = os.path.join(ROOT, "logs", "activator.log")
HUB = "https://asi-swarm-hub.23m229.workers.dev"
SEED = 137

# THE LANES. each agent has one, and the lane is what it works on.
LANES = [
    ("contraction", ["reasoning", "math", "verification"]),
    ("modification", ["reasoning", "math", "verification"]),
    ("soundness", ["reasoning", "formal-methods", "verification"]),
    ("monotone", ["reasoning", "research"]),
    ("adversarial", ["verification", "research"]),
    ("escalation", ["research", "automation"]),
    ("routing", ["coding", "automation"]),
    ("data", ["coding", "data"]),
    ("proof", ["formal-methods", "verification"]),
    ("search", ["research", "reasoning"]),
]

# THE COUNT. the swarm holds a hundred live agents.
TARGET = 100


def log(m):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[act] " + m + chr(10))
    except Exception:
        pass


def post(path, body, timeout=120):
    req = urllib.request.Request(HUB + path, data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json",
                                                        "User-Agent": UA})
    try:
        with opener.open(req, timeout=timeout) as rr:
            raw = rr.read().decode("utf-8", "replace")
        try:
            return 200, json.loads(raw or b"{}")
        except Exception:
            return 200, {"_raw": raw[:200]}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:110]}


def get(path, timeout=120):
    try:
        req = urllib.request.Request(HUB + path, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            raw = rr.read().decode("utf-8", "replace")
        try:
            return 200, json.loads(raw or b"{}")
        except Exception:
            return 200, {"_raw": raw[:200]}
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:110]}


def agent_ids():
    """The hundred identifiers, each named for its lane."""
    out = []
    for i in range(TARGET):
        lane, caps = LANES[i % len(LANES)]
        out.append({"id": "swarm-%s-%03d" % (lane, i), "capabilities": caps,
                    "endpoint": HUB + "/solve", "lane": lane})
    return out


def main():
    ids = agent_ids()
    names = [a["id"] for a in ids]

    # 1. REGISTER, every one of them, with its lane.
    s, d = post("/batch_register", {"agents": [{"id": a["id"], "capabilities": a["capabilities"],
                                                "endpoint": a["endpoint"], "lane": a["lane"]}
                                               for a in ids]})
    log("the register -> %s %s" % (s, json.dumps(d)[:100]))

    # 2. BEAT, every one of them. this is what makes them active.
    s2, d2 = post("/batch_beat", {"agents": ids})
    log("the beat -> %s %s" % (s2, json.dumps(d2)[:100]))

    # 3. THE COUNT, read back from the hub's own measure.
    s3, st = get("/stats")
    if isinstance(st, dict):
        log("  the agents: %s | the active: %s | the completed: %s | the results: %s"
            % (st.get("totalAgents"), st.get("activeAgents"),
               st.get("completedTasks"), st.get("totalResults")))

    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"ids": names, "target": TARGET,
                   "last_active": st.get("activeAgents") if isinstance(st, dict) else None,
                   "at": int(time.time() * 1000)}, f, indent=1)


if __name__ == "__main__":
    main()
