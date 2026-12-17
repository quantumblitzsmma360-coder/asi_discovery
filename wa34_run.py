
import os, subprocess, json, time, urllib.request, urllib.error
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

P = os.path.join(ROOT, ".github", "workflows", "asi_active.yml")
s = open(P, encoding="utf-8").read()
# THE cron: KEY FORM. a bare string in the list is refused by github's
# parser, and the star form needs the key to be a string.
import re
s = re.sub(r'    - "[^"]*\* \* \*"', '    - cron: "*/3 * * * *"', s)
s = re.sub(r"    - '[^']*\* \* \*'", '    - cron: "*/3 * * * *"', s)
open(P, "w", encoding="utf-8", newline="\n").write(s)
print("the cron:", [l for l in s.splitlines() if "* * *" in l])

r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && "
                    "git add -A .github/workflows/asi_active.yml && "
                    "git commit -m 'THE SCHEDULE NEEDS THE cron KEY: a bare string in the list is refused by githubs parser' 2>&1|tail -1; "
                    "(python3 gh_push.py --message 'THE SCHEDULE NEEDS THE cron KEY: a bare string in the list is refused by githubs parser, so the hold-hundred workflow never dispatched.' -- .github/workflows/asi_active.yml > logs/push_cron3.log 2>&1 &) ; sleep 14; tail -3 logs/push_cron3.log|tr -d '\\r'|cut -c1-140"],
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
