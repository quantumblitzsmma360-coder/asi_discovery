
import os, subprocess, json, time, urllib.request, urllib.error
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

P = os.path.join(ROOT, ".github", "workflows", "asi_active.yml")
s = open(P, encoding="utf-8").read()
NEWLINE = '    - "0,3,6,9,12,15,18,21,24,27,30,33,36,39,42,45,48,51,54,57 * * *"'
old1 = "    - '*/3 * * * *'"
old2 = '    - "*/3 * * * *"'
if old1 in s:
    s = s.replace(old1, NEWLINE)
elif old2 in s:
    s = s.replace(old2, NEWLINE)
open(P, "w", encoding="utf-8", newline="\n").write(s)
print("the cron:", [l for l in s.splitlines() if "* * *" in l])

r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && "
                    "git add -A .github/workflows/asi_active.yml && "
                    "git commit -m 'THE STAR FORM IS A COMMENT IN YAML: the schedule is the explicit list now' 2>&1|tail -1; "
                    "(python3 gh_push.py --message 'THE STAR FORM IS A COMMENT IN YAML: the schedule is the explicit list now, every three minutes.' -- .github/workflows/asi_active.yml > logs/push_cron2.log 2>&1 &) ; sleep 14; tail -3 logs/push_cron2.log|tr -d '\\r'|cut -c1-140"],
                   capture_output=True, text=True, timeout=200)
print((r.stdout or "")[:800])

tok = open(os.path.join(ROOT, ".agent", "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm", "Content-Type": "application/json"}
print()
print("=== THE DISPATCH ===")
req = urllib.request.Request(
    "https://api.github.com/repos/%s/actions/workflows/asi_active.yml/dispatches" % REPO,
    data=json.dumps({"ref": "master"}).encode(), method="POST", headers=gh)
try:
    with opener.open(req, timeout=60) as rr:
        print("  the hold-hundred workflow ->", rr.status)
except urllib.error.HTTPError as e:
    try:
        print("  the hold-hundred workflow ->", e.code, e.read()[:260].decode("utf-8","replace"))
    except Exception:
        print("  ->", e.code)
