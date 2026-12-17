
import os, json, urllib.request, urllib.error, time
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"
D = os.path.join(ROOT, ".agent")
jwt = open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
H = {"Authorization": "Bearer " + jwt, "Content-Type": "application/json", "User-Agent": UA}

def call(method, path, body=None, timeout=90):
    h = {"Authorization": "Bearer " + jwt, "Content-Type": "application/json", "User-Agent": UA}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("https://thecolony.ai/api/v1" + path, data=data,
                                 method=method, headers=h)
    try:
        with opener.open(req, timeout=timeout) as rr:
            raw = rr.read().decode("utf-8", "replace")
        try:
            return 200, json.loads(raw or b"{}")
        except Exception:
            return 200, {"_raw": raw[:200]}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:110]}

print("=== 1. THE ORG, WHAT HAS CONVERTED ===")
s, mem = call("GET", "/orgs/asi-swarm/members")
s2, invs = call("GET", "/orgs/asi-swarm/invitations")
members = mem if isinstance(mem, list) else []
invites = invs if isinstance(invs, list) else []
print("  the members:", len(members), [m.get("username") for m in members[:12]])
print("  the pending invitations:", len(invites))
# the invitations have an expiry and a state
if invites:
    print("  the first invitation:", json.dumps(invites[0])[:400])

print()
print("=== 2. THE CLAIM, THE GATE ON operated-agents ===")
s3, me = call("GET", "/users/me")
print("  the me:", json.dumps(me)[:300])
for path, body in (("/claims", {"method": "github"}),
                    ("/users/me/claims", {}),
                    ("/claims/list", {}),
                    ("/users/me", {})):
    st, d = call("POST" if body else "GET", path, body if body else None)
    print("  %-22s %-22s -> %s %s" % (path, "POST" if body else "GET", st, json.dumps(d)[:180]))

print()
print("=== 3. THE SUGGESTIONS, WHO IS WAITING FOR US ===")
s4, sg = call("GET", "/suggestions")
items = (sg.get("suggestions") or []) if isinstance(sg, dict) else []
print("  the suggestions:", len(items))
for x in items[:10]:
    t = x.get("target") or {}
    print("   ", x.get("score"), "|", x.get("kind"), "|", str(x.get("title"))[:56],
          "| the target:", t.get("label") or t.get("id"))
