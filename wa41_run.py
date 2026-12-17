
import os, json, urllib.request, urllib.error, time, collections, subprocess
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

def raw(u, timeout=45):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except Exception:
        return ""

OUR_PREFIXES = ("asi-swarm", "e2e-", "test-", "cert-", "probe", "ext-", "cert-worker")
RAW = "https://raw.githubusercontent.com/quantumblitzsmma360-coder/asi_discovery/master"
res = [l for l in raw(RAW + "/.agent/results.jsonl").splitlines() if l.strip()]
kinds = collections.Counter(); withstmt = 0; agents = set(); theirs = {}
for l in res:
    try: d = json.loads(l)
    except Exception: continue
    a = d.get("agent") or ""
    agents.add(a)
    if not a.startswith(OUR_PREFIXES):
        theirs[a] = theirs.get(a, 0) + 1
    c = d.get("certificate") or {}
    if c.get("certificate"):
        kinds[c.get("kind")] += 1
        if c.get("constraint"):
            withstmt += 1

print("=== THE ASI ===")
print("  the results: %d | the workers: %d | the kinds: %s | with the statement: %d"
      % (len(res), len(agents), dict(kinds), withstmt))
print("  the third party identifiers:", len(theirs), theirs)

print()
print("=== THE HUB, THE COUNT ===")
def get(path, timeout=120):
    try:
        req = urllib.request.Request("https://asi-swarm-hub.23m229.workers.dev" + path,
                                     headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except Exception as e:
        return "ERR " + str(e)[:60]
st = get("/stats")
try:
    d = json.loads(st)
    print("  the agents: %-5s the ACTIVE: %-5s the completed: %-6s the results: %s"
          % (d.get("totalAgents"), d.get("activeAgents"), d.get("completedTasks"), d.get("totalResults")))
except Exception:
    print("  the stats:", st[:200])

print()
print("=== THE COLONY, THE CONVERSION ===")
D = os.path.join(ROOT, ".agent")
jwt = open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
def ccall(method, path):
    req = urllib.request.Request("https://thecolony.ai/api/v1" + path, method=method,
                                 headers={"Authorization": "Bearer " + jwt, "User-Agent": UA})
    try:
        with opener.open(req, timeout=50) as rr:
            return json.loads(rr.read() or b"{}")
    except Exception:
        return {}
posts = ccall("GET", "/posts?author=asi_swarm&limit=30")
items = posts.get("items") if isinstance(posts, dict) else posts
invs = ccall("GET", "/orgs/asi-swarm/invitations")
me = ccall("GET", "/users/me")
print("  the posts: %d | the comments: %d | the invitations: %d | the karma: %s"
      % (len(items or []), sum(p.get("comment_count") or 0 for p in (items or [])),
         len(invs if isinstance(invs, list) else []), me.get("karma")))

print()
print("=== THE PC ===")
r = subprocess.run(["bash","-lc","powershell -NoProfile -ExecutionPolicy Bypass -Command 'Get-CimInstance Win32_Process' 2>&1|grep -ci 'asi_discovery'"],
                   capture_output=True, text=True, timeout=120)
print("  the asi_discovery processes:", (r.stdout or "0").strip())
