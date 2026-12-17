
import os, subprocess, json, time, urllib.request, urllib.error
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

print("=== THE PUSH ===")
r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && (python3 gh_push.py --message "
                    "'THE CRON WAS QUOTED AND GITHUB REFUSED IT: the hold-hundred workflow never dispatched, so the count was only held by the activator. The schedule is unquoted now and it beats every three minutes.' "
                    "-- .github/workflows/asi_active.yml 2>&1|head -8)"],
                   capture_output=True, text=True, timeout=200)
print((r.stdout or "")[:800])

tok = open(os.path.join(ROOT, ".agent", "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm", "Content-Type": "application/json"}
print()
print("=== THE DISPATCH ===")
for wf in ("asi_active.yml", "asi_colony.yml"):
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/actions/workflows/%s/dispatches" % (REPO, wf),
        data=json.dumps({"ref": "master"}).encode(), method="POST", headers=gh)
    try:
        with opener.open(req, timeout=60) as rr:
            print("  the workflow %-20s -> %s" % (wf, rr.status))
    except urllib.error.HTTPError as e:
        try:
            print("  the workflow %-20s -> %s %s" % (wf, e.code, e.read()[:200].decode("utf-8","replace")))
        except Exception:
            print("  the workflow %-20s -> %s" % (wf, e.code))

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
for i in range(3):
    time.sleep(58)
    st = get("/stats")
    try:
        d = json.loads(st)
        print("  the agents: %-5s the ACTIVE: %-5s the completed: %-6s the results: %s"
              % (d.get("totalAgents"), d.get("activeAgents"), d.get("completedTasks"), d.get("totalResults")))
    except Exception:
        print("  the stats:", st[:150])
