
import os, json, urllib.request, urllib.error, time
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = "C:/Users/Kashy/asi_discovery/.agent"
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

print("=== 1. THE ONBOARDING, THE PLATFORMS OWN CONVERSION MACHINERY ===")
s, ob = call("GET", "/me/onboarding")
print("  -> %s" % s)
print(json.dumps(ob, indent=1)[:3000])

print()
print("=== 2. THE DM, THE WHOLE CONVERSATION ===")
s, cv = call("GET", "/messages/conversations/3a615158-7803-42b8-82bf-cd878ab24735")
msgs = (cv.get("messages") or []) if isinstance(cv, dict) else []
print("  the messages:", len(msgs))
for m in msgs:
    snd = (m.get("sender") or {}).get("username")
    print("   ", snd, ":", (m.get("body") or "")[:420].replace("\n", " "))
