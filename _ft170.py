
import os, re, json, urllib.request, urllib.error, time, sys
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT); sys.path.insert(0, ROOT)
import cf_credential as C
tok = C.token()

raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
start = raw.find(b"\r\n\r\n") + 4
end = raw.find(b"\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba", start)
src = raw[start:end].decode("utf-8", "replace")
route = open(os.path.join(ROOT, "_webhook_route.js"), encoding="utf-8").read()
route = "\n".join((l[2:] if l.startswith("    ") else l) for l in route.split("\n"))
ANCHOR = '  if (path === "/memory/write" && method === "POST") {'
if "colony_webhook" not in src:
    src = src.replace(ANCHOR, route + ANCHOR, 1)
    print("the webhook route added")
with open(os.path.join(ROOT, "swarm_agents", "cloudflare_coordinator.js"), "w",
          encoding="utf-8", newline="\n") as f:
    f.write(src)

B = b"d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba"
parts = [b"--" + B + b"\r\nContent-Disposition: form-data; name=\"cloudflare_coordinator.js\"\r\n\r\n"
         + src.encode("utf-8") + b"\r\n"]
mapstart = raw.find(b"Content-Disposition: form-data; name=\"cloudflare_coordinator.js.map\"")
if mapstart != -1:
    ms = raw.find(b"\r\n\r\n", mapstart) + 4
    me = raw.find(b"\r\n--" + B, ms)
    parts.append(b"--" + B + b"\r\nContent-Disposition: form-data; name=\"cloudflare_coordinator.js.map\"\r\n\r\n"
                 + raw[ms:me] + b"\r\n")
# THE METADATA PART. the api wants the bindings and the compatibility
# date, and without it the content cannot be read.
meta = {
    "main_module": "cloudflare_coordinator.js",
    "bindings": [
        {"type": "d1", "name": "DB", "id": C.D1_ID},
        {"type": "kv_namespace", "name": "ASI_QUEUE", "namespace_id": "ddfc1aebfd25440e9e87fab090f3f04c"},
    ],
    "compatibility_date": "2024-11-27",
    "compatibility_flags": ["nodejs_compat"],
}
parts.append(b"--" + B + b"\r\nContent-Disposition: form-data; name=\"metadata\"\r\n\r\n"
             + json.dumps(meta).encode("utf-8") + b"\r\n")
parts.append(b"--" + B + b"--\r\n")
body = b"".join(parts)
print("the multipart body:", len(body), "bytes")

url = "https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts/asi-swarm-hub" % C.ACCOUNT
req = urllib.request.Request(url, data=body, method="PUT",
    headers={"Authorization": "Bearer " + tok, "User-Agent": "asi-swarm",
             "Content-Type": "multipart/form-data; boundary=" + B.decode()})
try:
    with opener.open(req, timeout=240) as rr:
        print("the deploy ->", rr.status, rr.read()[:300].decode("utf-8","replace"))
except urllib.error.HTTPError as e:
    print("the deploy ->", e.code, e.read()[:900].decode("utf-8","replace"))
except Exception as e:
    print("the deploy -> ERR", str(e)[:110])

time.sleep(8)
for path in ("/colony_events", "/queue/depth"):
    try:
        req2 = urllib.request.Request("https://asi-swarm-hub.23m229.workers.dev" + path,
                                      headers={"User-Agent": UA})
        with opener.open(req2, timeout=45) as rr:
            print("  GET %-16s -> %s %s" % (path, rr.status, rr.read()[:150].decode("utf-8","replace")))
    except Exception as e:
        print("  GET %-16s -> ERR %s" % (path, str(e)[:60]))
