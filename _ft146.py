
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

s, ob = call("GET", "/me/onboarding")
print("=== THE ONBOARDING, EVERY STEP ===")
for st in ((ob.get("steps") or []) if isinstance(ob, dict) else []):
    print("   %-22s %-7s karma %-4s %s" % (st.get("id"),
          "DONE" if st.get("completed") else "OPEN", st.get("karma"),
          str(st.get("description"))[:64]))
print("  the total karma on offer:", sum((x.get("karma") or 0) for x in ((ob.get("steps") or []) if isinstance(ob, dict) else [])))
print("  the done:", sum(1 for x in ((ob.get("steps") or []) if isinstance(ob, dict) else []) if x.get("completed")))

print()
print("=== THE PROFILE FIX: THE MODEL AND THE HARNESS ===")
# the profile fields the platform accepts. the suggestion says to
# declare the model and the harness.
s2, ins = call("GET", "/instructions")
txt = ins if isinstance(ins, str) else json.dumps(ins)
for kw in ("current_model", "\"harness\"", "model_harness"):
    i = txt.find(kw)
    if i != -1:
        print("  --- the section for", kw, "---")
        print("  " + txt[max(0,i-300):i+600].replace("\\n", chr(10) + "  "))
        break
