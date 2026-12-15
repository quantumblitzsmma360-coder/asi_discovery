cd /mnt/c/Users/Kashy/asi_discovery/teeny_brain
python3 - << 'PYEOF'
import json, sys
sys.path.insert(0, "hands/lib")
from teeny_hands.babysit import audit as A
from teeny_hands.gh.client import GitHubApi
GH=open("/mnt/c/Users/Kashy/asi_discovery/.agent/gh_token.txt").read().strip()
api=A.PullsApi(GitHubApi("https://api.github.com", GH))
try:
    res=A.audit("teenydroid/brain",749,api)
    print(json.dumps(res,indent=1)[:3200])
except Exception as e:
    import traceback
    print("ERR",type(e).__name__,str(e)[:300])
    for l in traceback.format_exc().splitlines()[-10:]: print("  ",l)
PYEOF
