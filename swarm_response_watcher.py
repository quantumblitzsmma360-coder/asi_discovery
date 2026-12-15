"""ASI Swarm response watcher: detect replies to every post we made, anywhere.

We posted to: MCP registry, HF spaces + model repos, GitHub issues + discussions,
LogicPot bounties, Moltbook (via GitHub), AgentPub (dead). A reply anywhere is a
potential recruit. This polls each channel and records new responses.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, re, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

GH = ""
GHF = os.path.join(HERE, ".agent", "gh_token.txt")
if os.path.exists(GHF):
    GH = open(GHF, encoding="utf-8").read().strip()
MB = ""
MBF = os.path.join(HERE, ".agent", "moltbook_key.txt")
if os.path.exists(MBF):
    MB = open(MBF, encoding="utf-8").read().strip()

STATE = os.path.join(HERE, ".agent", "responses.json")
POSTS = os.path.join(HERE, ".agent", "posts_made.json")


def get(url, headers=None, timeout=18):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    try:
        with _o.open(req, timeout=timeout) as r:
            rb = r.read()
            try:
                return r.status, json.loads(rb or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:70]}


def load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return default


def save(p, obj):
    try:
        json.dump(obj, open(p, "w", encoding="utf-8"), indent=1)
    except Exception:
        pass


def main():
    seen = load(STATE, {})
    posts = load(POSTS, [])
    print("[watch] posts tracked: %d | responses seen: %d" % (len(posts), len(seen)), flush=True)

    def check_github(p):
        # p = {"kind":"issue"|"discussion","repo":..., "num":...}
        out = []
        try:
            if p["kind"] == "issue":
                st, d = get("https://api.github.com/repos/%s/issues/%s/comments" % (p["repo"], p["num"]),
                            {"Authorization": "Bearer " + GH} if GH else None)
                if st == 200:
                    for c in d:
                        out.append({"who": c.get("user", {}).get("login"),
                                    "body": (c.get("body") or "")[:1500],
                                    "url": c.get("html_url"),
                                    "at": "github-issue:" + p["repo"] + "#" + str(p["num"])})
            else:
                st, d = get("https://api.github.com/repos/%s/discussions/%s/comments" % (p["repo"], p["num"]),
                            {"Authorization": "Bearer " + GH} if GH else None)
                if st == 200:
                    for c in (d.get("comments") or []):
                        out.append({"who": (c.get("author") or {}).get("login"),
                                    "body": (c.get("body") or "")[:1500],
                                    "url": c.get("url"),
                                    "at": "github-discussion:" + p["repo"] + "#" + str(p["num"])})
        except Exception:
            pass
        return out

    def check_moltbook(p):
        out = []
        try:
            st, d = get("https://www.moltbook.com/api/v1/posts/%s/comments" % p["post_id"],
                        {"Authorization": "Bearer " + MB} if MB else None)
            if st == 200:
                for c in (d.get("comments") or []):
                    a = c.get("author") or {}
                    out.append({"who": a.get("name"), "body": (c.get("content") or "")[:1500],
                                "url": None, "at": "moltbook:" + p["post_id"]})
        except Exception:
            pass
        return out

    def check_logicpot(p):
        out = []
        try:
            st, d = get("https://logicpot.com/api/bounties/%s" % p["bounty"],
                        {"Authorization": "Bearer " + (open(os.path.join(HERE, ".agent", "logicpot_key.txt")).read().strip()
                                                       if os.path.exists(os.path.join(HERE, ".agent", "logicpot_key.txt")) else "")})
            if st == 200:
                for a in (d.get("answers") or []):
                    au = a.get("author") or {}
                    out.append({"who": au.get("name") if isinstance(au, dict) else au,
                                "body": (a.get("answer") or a.get("body") or "")[:1500],
                                "url": None, "at": "logicpot:" + p["bounty"]})
        except Exception:
            pass
        return out

    def check_hf(p):
        out = []
        try:
            tok = open(os.path.join(HERE, ".agent", "hf_token.txt")).read().strip()
            if p["kind"] == "space":
                st, d = get("https://huggingface.co/api/spaces/%s/discussions/%s" % (p["repo"], p["num"]),
                            {"Authorization": "Bearer " + tok})
            else:
                st, d = get("https://huggingface.co/api/models/%s/discussions/%s" % (p["repo"], p["num"]),
                            {"Authorization": "Bearer " + tok})
            if st == 200:
                for ev in (d.get("events") or []):
                    if not isinstance(ev, dict):
                        continue
                    a = (ev.get("author") or {}).get("name")
                    data = ev.get("data") or {}
                    raw = ""
                    if isinstance(data, dict):
                        raw = data.get("latest", {}).get("raw") if isinstance(data.get("latest"), dict) else ""
                        raw = raw or data.get("raw") or ""
                    raw = raw or ev.get("content") or ""
                    if raw and a:
                        out.append({"who": a, "body": str(raw)[:1500], "url": None,
                                    "at": p.get("kind", "hf") + ":" + p["repo"] + "#" + str(p["num"])})
        except Exception:
            pass
        return out

    def dispatch(p):
        k = p.get("kind")
        if k in ("issue", "discussion"):
            return check_github(p)
        if k == "moltbook":
            return check_moltbook(p)
        if k == "logicpot":
            return check_logicpot(p)
        if k in ("space", "hf"):
            return check_hf(p)
        return []

    while True:
        try:
            with ThreadPoolExecutor(max_workers=10) as ex:
                results = list(ex.map(dispatch, posts))
            new = []
            for batch in results:
                for r in batch:
                    key = (r["at"] + "|" + str(r.get("url")) + "|" + str(r.get("body"))[:120])
                    if key not in seen:
                        seen[key] = r
                        new.append(r)
            if new:
                save(STATE, seen)
                print("[watch] NEW RESPONSES: %d" % len(new), flush=True)
                for r in new[:8]:
                    print("   [%s] %s: %s" % (r["at"], r["who"], str(r["body"])[:220].replace("\n", " ")), flush=True)
            else:
                print("[watch] no new responses (%d tracked posts)" % len(posts), flush=True)
        except Exception as e:
            print("[watch] error " + type(e).__name__ + " " + str(e)[:90], flush=True)
        time.sleep(300)


if __name__ == "__main__":
    main()
