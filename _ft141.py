
import os, subprocess, json, urllib.request, urllib.error, time, collections
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

print("=== THE PUSH ===")
r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && (python3 gh_push.py --message "
                    "'THE PROVING GROUND RUNS IN THE CLOUD: the swarm takes a lease on a real open Lean theorem, writes the answer with the goals own generator, and submits it' "
                    "-- .github/workflows/asi_colony.yml 2>&1|head -8)"],
                   capture_output=True, text=True, timeout=200)
print((r.stdout or "")[:900])

tok = open(os.path.join(ROOT, ".agent", "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm", "Content-Type": "application/json"}
print()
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
print("=== THE PROVING GROUND, THE SWARM'S PROOFS ===")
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
for slug in ("three-of-six", "four-colour-sums", "target-sums", "schur-numbers",
             "degree-diameter", "circuit-records", "distinct-chords"):
    s, b = get("/api/v1/proving-ground/goals/%s/problems" % slug)
    if s != 200:
        continue
    try:
        items = (json.loads(b).get("items") or [])
    except Exception:
        continue
    closed = [i for i in items if i.get("state") == "closed"]
    opens = [i for i in items if i.get("state") == "available"]
    print("  the goal %-20s the problems: %-4d the closed: %-4d the open: %d"
          % (slug, len(items), len(closed), len(opens)))
