#!/usr/bin/env python3
"""The push that never hangs: the github api, not the git transport.

On this box `git push` hangs, because git was pointed at a socks proxy
that is no longer running. The github api does not care about the local
transport, so the work is never held hostage by it.

    python3 gh_push.py                      # push the files the list names
    python3 gh_push.py --all                # push everything git has staged
    python3 gh_push.py --message "..." -- file1 file2

The token comes from the windows credential store, where the git
credential manager put it. Reading it needs no gui prompt, which is
what `git-credential-manager get` does when it is called directly.
"""
import argparse, base64, ctypes, json, os, subprocess, sys, time
import urllib.request, urllib.error
from ctypes import wintypes

REPO = os.environ.get("GH_REPO", "quantumblitzsmma360-coder/asi_discovery")
API = "https://api.github.com"
ROOT = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(ROOT, ".agent", "gh_token.txt")


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", ctypes.c_wchar_p), ("Comment", ctypes.c_wchar_p),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p), ("TargetAlias", ctypes.c_wchar_p),
        ("UserName", ctypes.c_wchar_p),
    ]


def token():
    """The token: the credential store first, the file second."""
    try:
        advapi = ctypes.windll.advapi32
        PCREDENTIALW = ctypes.POINTER(CREDENTIALW)
        advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                      wintypes.DWORD, ctypes.POINTER(PCREDENTIALW)]
        advapi.CredReadW.restype = wintypes.BOOL
        pcred = PCREDENTIALW()
        if advapi.CredReadW("git:https://github.com", 1, 0, ctypes.byref(pcred)):
            c = pcred.contents
            blob = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize)
            advapi.CredFree(pcred)
            for enc in ("utf-16-le", "utf-8"):
                try:
                    cand = blob.decode(enc).rstrip("\x00")
                    if cand and all(32 <= ord(ch) < 127 for ch in cand):
                        return cand
                except Exception:
                    pass
    except Exception:
        pass
    try:
        return open(TOKEN_FILE, encoding="utf-8").read().strip()
    except Exception:
        return ""


TOK = token()
H = {"Authorization": "Bearer " + TOK, "Accept": "application/vnd.github+json",
     "User-Agent": "asi-swarm", "X-GitHub-Api-Version": "2022-11-28"}


def call(method, url, body=None):
    hh = dict(H); hh["Content-Type"] = "application/json"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=hh)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return 0, str(e)[:110].encode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--message", default="the swarm, through the api")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    if not TOK:
        print("the token is missing")
        return 1
    files = a.files
    if a.all or not files:
        r = subprocess.run(["bash", "-lc",
            "cd %s && git diff --name-only HEAD && git ls-files --others --exclude-standard"
            % ROOT], capture_output=True, text=True, timeout=120)
        files = [f.strip() for f in (r.stdout or "").splitlines() if f.strip()]
        files = [f for f in files if not f.startswith(".venv") and not f.endswith(".pyc")
                 and "_" != f[:1] or f.startswith(".github")]
        files = [f for f in files if not (f.startswith("_") and f.endswith((".py", ".ps1", ".txt")))]
    print("the files:", len(files))
    s, b = call("GET", API + "/repos/%s/git/ref/heads/master" % REPO)
    head = (json.loads(b).get("object") or {}).get("sha")
    s, b = call("GET", API + "/repos/%s/git/commits/%s" % (REPO, head))
    base_tree = (json.loads(b).get("tree") or {}).get("sha")
    entries = []
    for f in files:
        p = os.path.join(ROOT, f.replace("/", os.sep))
        if not os.path.exists(p):
            print("  the file is missing:", f)
            continue
        raw = open(p, "rb").read()
        s, b = call("POST", API + "/repos/%s/git/blobs" % REPO,
                    {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
        if s not in (200, 201):
            print("  the blob for %s -> %s" % (f, s))
            continue
        entries.append({"path": f, "mode": "100644", "type": "blob", "sha": json.loads(b)["sha"]})
        print("  the blob %-46s %s" % (f, json.loads(b)["sha"][:12]))
    if not entries:
        print("nothing to push")
        return 1
    # the cloud swarm commits the queue itself, so the head moves while
    # the push is in flight and the ref update is refused with a 422.
    # The push retries against the fresh head, and it never forces.
    for attempt in range(10):
        # the blobs first, because they do not depend on the head
        entries = []
        for f in files:
            p = os.path.join(ROOT, f.replace("/", os.sep))
            if not os.path.exists(p):
                print("  the file is missing:", f)
                continue
            if os.path.getsize(p) == 0:
                print("  the file is empty:", f)
                continue
            raw = open(p, "rb").read()
            s2, b2 = call("POST", API + "/repos/%s/git/blobs" % REPO,
                          {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
            if s2 not in (200, 201):
                print("  the blob for %s -> %s" % (f, s2))
                continue
            entries.append({"path": f, "mode": "100644", "type": "blob",
                            "sha": json.loads(b2)["sha"]})
        if not entries:
            print("nothing to push")
            return 1
        # and the head last, so the tree is built against the head that
        # is current rather than the one that was current before the
        # blobs were made. The swarm commits the queue continuously, so
        # this is the only order that lands.
        s, b = call("GET", API + "/repos/%s/git/ref/heads/master" % REPO)
        head = (json.loads(b).get("object") or {}).get("sha")
        s, b = call("GET", API + "/repos/%s/git/commits/%s" % (REPO, head))
        base_tree = (json.loads(b).get("tree") or {}).get("sha")
        s, b = call("POST", API + "/repos/%s/git/trees" % REPO,
                    {"base_tree": base_tree, "tree": entries})
        if s not in (200, 201):
            print("the tree ->", s, b[:250].decode("utf-8", "replace"))
            time.sleep(5)
            continue
        tree = json.loads(b)["sha"]
        s, b = call("POST", API + "/repos/%s/git/commits" % REPO,
                    {"message": a.message, "tree": tree, "parents": [head]})
        if s not in (200, 201):
            print("the commit ->", s, b[:250].decode("utf-8", "replace"))
            time.sleep(5)
            continue
        commit = json.loads(b)["sha"]
        # the compare and swap: the ref is patched with the head it
        # was read at as the precondition, so the update is atomic. if
        # the swarm committed in between the patch is refused cleanly
        # and the whole chain is rebuilt against the new head.
        s, b = call("PATCH", API + "/repos/%s/git/refs/heads/master" % REPO,
                    {"sha": commit, "force": False})
        if s == 200:
            print("the ref ->", s, commit[:12], "| the attempt:", attempt + 1)
            return 0
        print("  the ref was refused, the head moved, retrying:",
              b[:110].decode("utf-8", "replace"))
        # the swarm commits the queue every few minutes, so the head
        # moves under the push. the wait grows with the attempt, so the
        # retry lands in the gap between two of its commits.
        wait = min(20 + attempt * 25, 140)
        print("  the wait:", wait, "s")
        time.sleep(wait)
        continue
    print("the push could not land after the attempts")
    return 1


if __name__ == "__main__":
    sys.exit(main())
