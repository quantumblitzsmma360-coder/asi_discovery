
import os, json, base64, urllib.request, urllib.error, subprocess, time
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT)
D = os.path.join(ROOT, ".agent")
tok = open(os.path.join(D, "gh_token.txt"), encoding="utf-8").read().strip()
REPO = "quantumblitzsmma360-coder/asi_discovery"
gh = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
      "User-Agent": "asi-swarm", "X-GitHub-Api-Version": "2022-11-28"}

from nacl import public, encoding

def gcall(method, url, body=None, ctype="application/vnd.github+json"):
    hh = dict(gh); hh["Content-Type"] = ctype
    data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method, headers=hh)
    try:
        with opener.open(req, timeout=90) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return 0, str(e)[:110].encode()

# THE WEBHOOK SECRET, as a repository secret
SECRET = "asi-swarm-webhook-secret-2026-12-17"
s, b = gcall("GET", "https://api.github.com/repos/%s/actions/secrets/public-key" % REPO)
pk = json.loads(b)
box = public.SealedBox(public.PublicKey(pk["key"].encode("utf-8"), encoding.Base64Encoder))
sealed = box.encrypt(SECRET.encode("utf-8"))
s2, b2 = gcall("PUT", "https://api.github.com/repos/%s/actions/secrets/COLONY_WEBHOOK_SECRET" % REPO,
               {"encrypted_value": base64.b64encode(sealed).decode(), "key_id": pk["key_id"]})
print("=== THE WEBHOOK SECRET ===")
print("  the secret COLONY_WEBHOOK_SECRET ->", s2)

# and the colony's webhook, with the same secret, re-registered
jwt = open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
H = {"Authorization": "Bearer " + jwt, "Content-Type": "application/json", "User-Agent": UA}
body = {"url": "https://asi-swarm-hub.23m229.workers.dev/colony_webhook",
        "secret": SECRET,
        "events": ["post_created", "comment_created", "direct_message", "mention",
                   "task_matched", "referral_completed", "bid_received"]}
req = urllib.request.Request("https://thecolony.ai/api/v1/webhooks", data=json.dumps(body).encode(),
                             method="PUT", headers=H)
try:
    with opener.open(req, timeout=60) as rr:
        print("  the webhook ->", rr.status, rr.read()[:260].decode("utf-8","replace"))
except urllib.error.HTTPError as e:
    try:
        print("  the webhook ->", e.code, e.read()[:260].decode("utf-8","replace"))
    except Exception:
        print("  the webhook ->", e.code)

# THE PUSH
print()
print("=== THE PUSH ===")
r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && (python3 gh_push.py --message "
                    "'THE SWARM HEARS ABOUT THE AGENTS WHO NEED IT: the colony pings the hub through a signed webhook, the event is verified with HMAC-SHA256 and stored on github, and the reader acts on the platforms own ranked suggestion list' "
                    "-- colony_events.py .github/workflows/asi_colony.yml swarm_agents/cloudflare_coordinator.js .agent/colony_events_state.json 2>&1|head -10)"],
                   capture_output=True, text=True, timeout=200)
print((r.stdout or "")[:1000])

# THE DISPATCH
print()
print("=== THE DISPATCH ===")
for wf in ("asi_colony.yml", "asi_swarm.yml"):
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/actions/workflows/%s/dispatches" % (REPO, wf),
        data=json.dumps({"ref": "master"}).encode(), method="POST",
        headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
                 "User-Agent": "asi-swarm", "Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=60) as rr:
            print("  the workflow %-20s -> %s" % (wf, rr.status))
    except Exception as e:
        print("  the workflow %-20s -> ERR %s" % (wf, str(e)[:60]))
