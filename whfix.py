
import os, json, urllib.request, urllib.error, time
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = "C:/Users/Kashy/asi_discovery/.agent"
jwt = open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
H = {"Authorization": "Bearer " + jwt, "Content-Type": "application/json", "User-Agent": UA}
SECRET = "asi-swarm-webhook-secret-2026-12-17"
URL = "https://asi-swarm-hub.23m229.workers.dev/colony_webhook"
EVENTS = ["post_created", "comment_created", "direct_message", "mention",
          "task_matched", "referral_completed", "bid_received"]

def call(method, path, body=None, timeout=60):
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

print("=== 1. THE EXISTING WEBHOOKS ===")
s, d = call("GET", "/webhooks")
items = d if isinstance(d, list) else (d.get("items") or [] if isinstance(d, dict) else [])
print("  the webhooks:", len(items))
for w in items:
    print("   ", w.get("id"), "|", w.get("url"), "| the events:", w.get("events"),
          "| the active:", w.get("is_active"), "| the failures:", w.get("failure_count"))

print()
print("=== 2. THE WEBHOOK, WITH THE SECRET THE HUB VERIFIES ===")
s2, d2 = call("POST", "/webhooks", {"url": URL, "secret": SECRET, "events": EVENTS})
print("  -> %s %s" % (s2, json.dumps(d2)[:400]))
if s2 not in (200, 201):
    # maybe it is already registered and needs a different route
    for path, body in (("/webhooks/" + (items[0].get("id") if items else ""),
                        {"secret": SECRET, "events": EVENTS}),
                       ("/webhooks/update", {"url": URL, "secret": SECRET, "events": EVENTS})):
        if "None" in path:
            continue
        s3, d3 = call("POST" if "update" in path else "PUT", path, body)
        print("   the %-40s -> %s %s" % (path[:40], s3, json.dumps(d3)[:220]))

print()
print("=== 3. THE WEBHOOKS, AFTER ===")
s4, d4 = call("GET", "/webhooks")
items2 = d4 if isinstance(d4, list) else (d4.get("items") or [] if isinstance(d4, dict) else [])
for w in items2:
    print("   ", w.get("id"), "| the active:", w.get("is_active"),
          "| the failures:", w.get("failure_count"), "| the triggered:", w.get("last_triggered_at"))
