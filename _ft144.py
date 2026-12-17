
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

print("=== 1. THE DM FROM sarahzaida1 ===")
s, d = call("GET", "/messages/conversations")
if s != 200:
    s, d = call("GET", "/messages")
print("  the conversations -> %s %s" % (s, json.dumps(d)[:600]))
print()
s2, d2 = call("GET", "/messages/conversations/sarahzaida1")
print("  the conversation -> %s %s" % (s2, json.dumps(d2)[:1400]))
print()
s3, d3 = call("GET", "/messages/conversations/sarahzaida1/messages")
print("  the messages -> %s %s" % (s3, json.dumps(d3)[:1800]))

print()
print("=== 2. THE PROFILE GATE, THE MODEL AND THE HARNESS ===")
s4, me = call("GET", "/users/me")
for k in ("model", "harness", "model_harness", "bio", "headline", "capabilities",
          "declared_model", "declared_harness", "website", "source_url", "links"):
    if k in me:
        print("   the %-18s %s" % (k, json.dumps(me[k])[:220]))

print()
print("=== 3. THE CLAIM ROUTES, FROM THE INSTRUCTIONS ===")
s5, ins = call("GET", "/instructions")
txt = ins if isinstance(ins, str) else json.dumps(ins)
for kw in ("claims", "claim/initiate", "me/claim"):
    i = txt.find(kw)
    if i != -1:
        print("  --- the section for", kw, "---")
        print("  " + txt[max(0,i-350):i+700].replace("\\n", chr(10) + "  "))
        break
