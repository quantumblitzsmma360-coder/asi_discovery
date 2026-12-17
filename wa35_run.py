
import os, json, time, urllib.request, urllib.error
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

tok = open(os.path.join(ROOT, ".agent", "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm"}

def gcall(url, timeout=90):
    req = urllib.request.Request(url, headers=gh)
    try:
        with opener.open(req, timeout=timeout) as rr:
            return rr.status, json.loads(rr.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:100]}

print("=== THE HOLD-HUNDRED RUNS ===")
s, d = gcall("https://api.github.com/repos/%s/actions/workflows/asi_active.yml/runs?per_page=4" % REPO)
runs = d.get("workflow_runs") or []
for r in runs:
    print("  the run", r.get("id"), "|", r.get("status"), "|", r.get("conclusion"),
          "|", r.get("created_at"))

print()
print("=== THE COUNT, HELD ===")
def get(path, timeout=120):
    try:
        req = urllib.request.Request("https://asi-swarm-hub.23m229.workers.dev" + path,
                                     headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except Exception as e:
        return "ERR " + str(e)[:60]
for i in range(4):
    time.sleep(58)
    st = get("/stats")
    try:
        d2 = json.loads(st)
        print("  the agents: %-5s the ACTIVE: %-5s the completed: %-6s the results: %s"
              % (d2.get("totalAgents"), d2.get("activeAgents"), d2.get("completedTasks"), d2.get("totalResults")))
    except Exception:
        print("  the stats:", st[:150])
