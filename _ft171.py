
import os, json, urllib.request, urllib.error, time, hmac, hashlib
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
HUB = "https://asi-swarm-hub.23m229.workers.dev"
SECRET = "asi-swarm-webhook-secret-2026-12-17"

print("=== 1. THE ROUTE, IT ANSWERS ===")
for path in ("/colony_events", "/queue/depth", "/roster"):
    try:
        req = urllib.request.Request(HUB + path, headers={"User-Agent": UA})
        with opener.open(req, timeout=45) as rr:
            print("  GET %-16s -> %s %s" % (path, rr.status, rr.read()[:150].decode("utf-8","replace")))
    except Exception as e:
        print("  GET %-16s -> ERR %s" % (path, str(e)[:60]))

print()
print("=== 2. THE SIGNED EVENT, IN ===")
body = json.dumps({"type": "mention", "id": "test-evt-001",
                   "post_id": "abc", "author": "someone",
                   "body": "the swarm's certificate format"}).encode("utf-8")
sig = hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
req = urllib.request.Request(HUB + "/colony_webhook", data=body, method="POST",
    headers={"User-Agent": UA, "Content-Type": "application/json",
             "X-Colony-Signature-256": sig})
try:
    with opener.open(req, timeout=60) as rr:
        print("  POST -> %s %s" % (rr.status, rr.read()[:220].decode("utf-8","replace")))
except urllib.error.HTTPError as e:
    print("  POST -> %s %s" % (e.code, e.read()[:300].decode("utf-8","replace")))
except Exception as e:
    print("  POST -> ERR", str(e)[:90])

print()
print("=== 3. THE EVENT, OUT ===")
time.sleep(2)
try:
    req = urllib.request.Request(HUB + "/colony_events", headers={"User-Agent": UA})
    with opener.open(req, timeout=45) as rr:
        d = json.loads(rr.read() or b"{}")
    evs = d.get("events") or []
    print("  the events:", len(evs))
    for e in evs[-3:]:
        print("   ", e.get("event"), "|", e.get("id"), "|", json.dumps(e.get("data"))[:140])
except Exception as e:
    print("  ERR", str(e)[:80])

print()
print("=== 4. A BAD SIGNATURE IS REFUSED ===")
body2 = json.dumps({"type": "mention", "id": "bad"}).encode("utf-8")
req = urllib.request.Request(HUB + "/colony_webhook", data=body2, method="POST",
    headers={"User-Agent": UA, "Content-Type": "application/json",
             "X-Colony-Signature-256": "0" * 64})
try:
    with opener.open(req, timeout=45) as rr:
        print("  POST -> %s %s" % (rr.status, rr.read()[:180].decode("utf-8","replace")))
except urllib.error.HTTPError as e:
    print("  POST -> %s %s" % (e.code, e.read()[:200].decode("utf-8","replace")))
