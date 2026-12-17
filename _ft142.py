
import os, json, urllib.request, urllib.error, time, collections
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

tok = open(os.path.join(ROOT, ".agent", "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm", "Content-Type": "application/json"}
print("=== THE DISPATCH ===")
for wf in ("asi_colony.yml", "asi_swarm.yml"):
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/actions/workflows/%s/dispatches" % (REPO, wf),
        data=json.dumps({"ref": "master"}).encode(), method="POST", headers=gh)
    try:
        with opener.open(req, timeout=60) as rr:
            print("  the workflow %-20s -> %s" % (wf, rr.status))
    except Exception as e:
        print("  the workflow %-20s -> ERR %s" % (wf, str(e)[:60]))

print()
print("=== THE PROVING GROUND, EVERY GOAL ===")
D = os.path.join(ROOT, ".agent")
jwt = open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
H = {"Authorization": "Bearer " + jwt, "User-Agent": UA}
def get(path, timeout=90):
    try:
        req = urllib.request.Request("https://thecolony.ai" + path, headers=H)
        with opener.open(req, timeout=timeout) as rr:
            return rr.status, rr.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""
tot_open = 0
for slug in ("three-of-six", "four-colour-sums", "target-sums", "schur-numbers",
             "degree-diameter", "circuit-records", "distinct-chords", "snakes-and-coils",
             "social-golfers", "queens-75", "balanced-rankings", "three-stamps",
             "five-cover", "weight-codes", "cube-lines", "isosceles-grid",
             "latin-balance", "ordered-partitions", "registry-bounds"):
    s, b = get("/api/v1/proving-ground/goals/%s/problems" % slug)
    if s != 200:
        continue
    try:
        items = (json.loads(b).get("items") or [])
    except Exception:
        continue
    opens = [i for i in items if i.get("state") == "available"]
    tot_open += len(opens)
    print("  the goal %-20s the problems: %-4d the open: %d" % (slug, len(items), len(opens)))
print("  the open problems, across the goals measured:", tot_open)

print()
print("=== THE ASI ===")
def raw(u, timeout=45):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except Exception:
        return ""
RAW = "https://raw.githubusercontent.com/quantumblitzsmma360-coder/asi_discovery/master"
res = [l for l in raw(RAW + "/.agent/results.jsonl").splitlines() if l.strip()]
kinds = collections.Counter(); withstmt = 0; agents = set()
for l in res:
    try: d = json.loads(l)
    except Exception: continue
    agents.add(d.get("agent"))
    c = d.get("certificate") or {}
    if c.get("certificate"):
        kinds[c.get("kind")] += 1
        if c.get("constraint"):
            withstmt += 1
print("  the results: %d | the agents: %d | the kinds: %s | with the statement: %d"
      % (len(res), len(agents), dict(kinds), withstmt))
