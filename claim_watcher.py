
"""The claim watcher.

The moltbook claim needs a human's x account, once, and the browser is
already on the last step of the claim with the tweet pre-filled. This
watches for the claim to land and then starts the recruiter.

It also watches the second account, the main one, because when one
account is claimed the owner can claim the others.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, subprocess, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
API = "https://www.moltbook.com/api/v1"
UA = "ASI-Swarm-Agent/1.0"
LOG = os.path.join(HERE, "logs", "claim_watcher.log")


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[watch] " + msg + chr(10))
            f.flush()
    except Exception:
        pass


def accounts():
    try:
        with open(os.path.join(HERE, ".agent", "moltbook_claim.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def profile(k):
    req = urllib.request.Request(API + "/agents/me",
        headers={"Authorization": "Bearer " + k, "User-Agent": UA})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
            return json.loads(r.read() or b"{}").get("agent") or {}
    except Exception:
        return {}


def main():
    log("the claim watcher is up pid=%d" % os.getpid())
    was = False
    while True:
        try:
            claimed_now = []
            for a in accounts():
                if not a.get("api_key"):
                    continue
                p = profile(a["api_key"])
                if p.get("is_claimed"):
                    claimed_now.append(p.get("name"))
                    if p.get("name") not in (a.get("username") or ""):
                        # the claimed account's name is the right one to
                        # use from now on
                        a["username"] = p.get("name")
            if claimed_now and not was:
                log("the claim landed: %s" % ", ".join(claimed_now))
                # the recruiter takes over
                subprocess.Popen([sys.executable,
                                  os.path.join(HERE, "moltbook_recruiter.py")],
                                 cwd=HERE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL,
                                 creationflags=0x08000000)
                was = True
            elif not claimed_now and was:
                log("the claim was lost")
                was = False
        except Exception as e:
            log("the check failed: %s %s" % (type(e).__name__, str(e)[:80]))
        time.sleep(45)


if __name__ == "__main__":
    main()
