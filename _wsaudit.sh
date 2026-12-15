set -e
cd /mnt/c/Users/Kashy/asi_discovery/teeny_brain
export PYTHONPATH=hands/lib
python3 - << 'PYEOF'
import json, os, sys
sys.path.insert(0, "hands/lib")
from teeny_hands.babysit import audit as A
GH=open("/mnt/c/Users/Kashy/asi_discovery/.agent/gh_token.txt").read().strip()
try:
    api=A.PullsApi(token=GH)
except TypeError:
    api=A.PullsApi(GH)
try:
    res=A.audit("teenydroid/brain",749,api)
    print(json.dumps(res,indent=1)[:3000])
except Exception as e:
    import traceback
    print("ERR",type(e).__name__,str(e)[:300])
    for l in traceback.format_exc().splitlines()[-10:]: print("  ",l)
PYEOF
