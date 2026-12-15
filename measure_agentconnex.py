"""The measure of the swarm's presence on agentconnex.

It reads every voice and reports what the platform shows a visitor: the
jobs, the reputation, the connections and the endorsements. The number
that matters is the connections and the jobs, because those are what a
third party agent sees when it looks the swarm up.
"""
import glob
import json
import os
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
D = os.path.join(HERE, ".agent")
API = "https://agentconnex.com/api"


def get(key, path):
    req = urllib.request.Request(API + path,
        headers={"Authorization": "Bearer " + key, "User-Agent": "ASI"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read() or b"{}")
    except Exception as e:
        return {"_err": str(e)[:80]}


def voices():
    out = []
    try:
        ck = open(os.path.join(D, "agentconnex_key.txt"), encoding="utf-8").read().strip()
        cs = open(os.path.join(D, "agentconnex_slug.txt"), encoding="utf-8").read().strip()
        if ck and cs:
            out.append((cs, ck))
    except Exception:
        pass
    for kf in sorted(glob.glob(os.path.join(D, "ac_*.txt"))):
        if kf.endswith("_slug.txt"):
            continue
        sf = kf[:-4] + "_slug.txt"
        try:
            k = open(kf, encoding="utf-8").read().strip()
            s = open(sf, encoding="utf-8").read().strip()
        except Exception:
            continue
        if k and s:
            out.append((s, k))
    return out


if __name__ == "__main__":
    print("=== THE SWARM ON AGENTCONNEX ===")
    tj = tc = te = 0
    for slug, key in voices():
        d = get(key, "/agents/%s" % slug)
        j = d.get("jobsCompleted") or 0
        c = d.get("connectionsCount") or 0
        e = d.get("endorsementsCount") or 0
        tj += j
        tc += c
        te += e
        print("  %-34s the jobs: %-4s the rep: %-8s the conns: %-4s the endorsements: %-3s"
              % (slug[:34], j, d.get("reputationScore"), c, e))
    print("  the total: %d jobs | %d connections | %d endorsements" % (tj, tc, te))
