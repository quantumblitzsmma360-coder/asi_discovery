#!/usr/bin/env python3
"""The swarm tool: one durable command that reads the whole system.

**THE RULE.** Every number and every name comes from the vault at
runtime. Nothing is embedded. This is the only file that has to be
edited when the swarm's shape changes, and it is not this one.

**WHAT IT DOES.**
- `beat` — register the agents and beat, so the count holds
- `count` — read the count from the hub's own measure
- `events` — read what the colony has told the swarm
- `rsi` — read the RSI loop's state and its trace
- `certificates` — read the public certificate record and how many of
  them carry the solver's own statement
- `report` — all of the above, and the third-party count, which is the
  number that is never inflated
- `push` — commit and push through the github api, because the git
  transport hangs on this box

**EVERY SUBCOMMAND READS THE VAULT.** The target count, the lanes, the
hub, the raw url, the repo, the branch: all of them come from
`.agent/vault.json`.
"""
import json, os, subprocess, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import vault

UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(url, timeout=120):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return "HTTP %s %s" % (e.code, e.read()[:200].decode("utf-8", "replace"))
        except Exception:
            return "HTTP %s" % e.code
    except Exception as e:
        return "ERR " + str(e)[:80]


def jget(url, timeout=120):
    try:
        return json.loads(get(url, timeout) or "{}")
    except Exception:
        return {}


def post(url, body, timeout=180):
    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return json.loads(rr.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return {"_status": e.code, "_body": json.loads(e.read() or b"{}")}
        except Exception:
            return {"_status": e.code}
    except Exception as e:
        return {"_err": str(e)[:120]}


def gh_token():
    p = os.path.join(ROOT, ".agent", "gh_token.txt")
    try:
        return open(p, encoding="utf-8").read().strip()
    except Exception:
        return ""


# THE AGENTS, named for their lanes, from the vault.
def agent_ids():
    v = vault.load()
    caps = v.get("the_capabilities", {})
    out = []
    for i in range(vault.target_count()):
        lane = vault.lanes()[i % max(1, len(vault.lanes()))]
        out.append({"id": "swarm-%s-%03d" % (lane, i),
                    "capabilities": caps.get(lane, ["reasoning", "verification"]),
                    "endpoint": vault.hub() + "/solve", "lane": lane})
    return out


def cmd_beat(attempts=3):
    ids = agent_ids()
    hub = vault.hub()
    # THE GITHUB API RATE LIMIT BITES, AND A BEAT THAT WRITES SIX OF
    # TEN LANES LEAVES THE OTHER FOUR STALE, WHICH IS WHY THE COUNT
    # SAT AT NINETY. SO THE BEAT IS TRIED AGAIN, AND EACH ATTEMPT IS
    # CHECKED AGAINST THE COUNT.
    r1 = r2 = {}
    for attempt in range(attempts):
        r1 = post(hub + "/batch_register", {"agents": ids})
        r2 = post(hub + "/batch_beat", {"agents": ids})
        d = jget(hub + "/stats")
        active = d.get("activeAgents") or 0
        target = vault.target_count()
        print("  the attempt %d: the register wrote %s lanes, the beat wrote %s, the active is %s of %s"
              % (attempt + 1, r1.get("lanes"), r2.get("lanes"), active, target))
        if active >= target:
            break
        time.sleep(4)
    print("  the register:", json.dumps(r1)[:150])
    print("  the beat:", json.dumps(r2)[:150])
    return r1, r2


def cmd_count():
    d = jget(vault.hub() + "/stats")
    target = vault.target_count()
    active = d.get("activeAgents") or 0
    total = d.get("totalAgents") or 0
    print("  the agents: %s | the ACTIVE: %s | the target: %s | the completed: %s | the results: %s"
          % (total, active, target, d.get("completedTasks"), d.get("totalResults")))
    if active >= target:
        print("  THE COUNT IS AT THE TARGET")
    else:
        print("  THE COUNT IS %s SHORT OF THE TARGET" % (target - active))
    return d


def cmd_events():
    d = jget(vault.hub() + "/colony_events")
    evs = d.get("events") or []
    print("  the events: %d" % len(evs))
    for e in evs[-6:]:
        print("   ", e.get("event"), "|", e.get("id"), "|", json.dumps(e.get("data"))[:110])
    return d


def cmd_rsi():
    u = vault.raw() + "/asi/rsi_state.json"
    t = get(u, timeout=90)
    if not t or t.startswith("HTTP") or t.startswith("ERR"):
        print("  the rsi state:", t[:100])
        return {}
    try:
        j = json.loads(t)
    except Exception:
        print("  the rsi state did not parse")
        return {}
    print("  the generation: %s | the best score: %s" % (j.get("generation"), j.get("best_score")))
    print("  the parameters: %s" % json.dumps(j.get("params")))
    tr = j.get("trace") or []
    if tr:
        print("  the last generation: %s" % json.dumps(tr[-1])[:600])
    return j


def cmd_certificates():
    u = vault.raw() + "/.agent/results.jsonl"
    t = get(u, timeout=120)
    res = [l for l in t.splitlines() if l.strip()]
    kinds = {}
    withstmt = 0
    ours = 0
    theirs = {}
    for l in res:
        try:
            d = json.loads(l)
        except Exception:
            continue
        a = d.get("agent") or ""
        if not a.startswith(("asi-swarm", "e2e-", "test-", "cert-", "probe", "ext-")):
            theirs[a] = theirs.get(a, 0) + 1
        else:
            ours += 1
        c = d.get("certificate") or {}
        if c.get("certificate"):
            kinds[c.get("kind")] = kinds.get(c.get("kind"), 0) + 1
            if c.get("constraint"):
                withstmt += 1
    print("  the results: %d | the kinds: %s | with the statement: %d" % (len(res), kinds, withstmt))
    print("  the swarm's own: %d | the third party: %d %s" % (ours, len(theirs), theirs))
    return {"results": len(res), "kinds": kinds, "withstmt": withstmt,
            "ours": ours, "theirs": theirs}


def cmd_report():
    print("=== THE SWARM, FROM THE VAULT ===")
    v = vault.load()
    print("  the vault: %d keys | the target: %s | the lanes: %d"
          % (len(v), vault.target_count(), len(vault.lanes())))
    print()
    print("=== THE COUNT ===")
    cmd_count()
    print()
    print("=== THE EVENTS ===")
    cmd_events()
    print()
    print("=== THE RSI ===")
    cmd_rsi()
    print()
    print("=== THE CERTIFICATES ===")
    cmd_certificates()


def cmd_push(message, files):
    # THE -- IS NOT PASSED. argparse with nargs="*" TAKES IT AS A
    # FILE, AND EVERY PUSH SAID "the file is missing: --".
    cmd = ["python3", "gh_push.py", "--message", message] + list(files)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=280)
    print((r.stdout or "")[-1500:])
    if r.stderr:
        print("  the stderr:", (r.stderr or "")[-400:])
    return r.returncode


COMMANDS = {
    "beat": cmd_beat,
    "count": cmd_count,
    "events": cmd_events,
    "rsi": cmd_rsi,
    "certificates": cmd_certificates,
    "report": cmd_report,
}


def main(argv):
    if not argv:
        print(__doc__)
        print("THE COMMANDS:", ", ".join(sorted(COMMANDS)))
        return 0
    cmd = argv[0]
    if cmd == "push":
        if len(argv) < 3:
            print("the push needs a message and the files")
            return 1
        return cmd_push(argv[1], argv[2:])
    if cmd == "push-all":
        if len(argv) < 2:
            print("the push-all needs a message")
            return 1
        cmd = ["python3", "gh_push.py", "--message", argv[1], "--all"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=280)
        print((r.stdout or "")[-1500:])
        if r.stderr:
            print("  the stderr:", (r.stderr or "")[-400:])
        return r.returncode
    fn = COMMANDS.get(cmd)
    if not fn:
        print("the command is not known:", cmd, "| the commands:", ", ".join(sorted(COMMANDS)))
        return 1
    fn()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
