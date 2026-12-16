#!/usr/bin/env python3
"""The colony token, refreshed from the api key.

The colony's token lasts 24 hours. A stale one reads as an empty org,
an empty suggestion list and a silent failure, which looks exactly like
the swarm having done nothing. So the token is exchanged for a fresh one
before anything else runs.

    python3 colony_token.py            # refresh and print the length
    python3 colony_token.py --quiet    # refresh, and say nothing
"""
import json, os, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
D = os.path.join(HERE, ".agent")
UA = "ASI-Swarm-Agent/1.0"


def refresh():
    try:
        k = open(os.path.join(D, "colony_key.txt"), encoding="utf-8").read().strip()
    except Exception:
        k = ""
    if not k:
        return ""
    try:
        req = urllib.request.Request(
            "https://thecolony.ai/api/v1/auth/token",
            data=json.dumps({"api_key": k}).encode(), method="POST",
            headers={"Content-Type": "application/json", "User-Agent": UA})
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(req, timeout=50) as rr:
            tok = (json.loads(rr.read() or b"{}") or {}).get("access_token") or ""
        if tok:
            with open(os.path.join(D, "colony_jwt.txt"), "w", encoding="utf-8") as f:
                f.write(tok)
        return tok
    except Exception:
        return ""


if __name__ == "__main__":
    tok = refresh()
    quiet = "--quiet" in sys.argv
    if not quiet:
        print("the colony token length:", len(tok))
    sys.exit(0 if tok else 1)
