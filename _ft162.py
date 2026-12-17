
import os, re, json, urllib.request, urllib.error, subprocess
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
# the javascript part: from the first blank line to the first boundary
start = raw.find(b"\r\n\r\n") + 4
end = raw.find(b"\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba", start)
src = raw[start:end].decode("utf-8", "replace")
print("=== THE SOURCE ===")
print("  the chars:", len(src))
print("  the memory write:", 'path === "/memory/write"' in src)
print("  the colony webhook:", "colony_webhook" in src)

route = open(os.path.join(ROOT, "_webhook_route.js"), encoding="utf-8").read()
ANCHOR = '    if (path === "/memory/write" && method === "POST") {'
assert ANCHOR in src, "the anchor was not found"
if "colony_webhook" not in src:
    src = src.replace(ANCHOR, route + ANCHOR, 1)
    print("  the webhook route added")
with open(os.path.join(ROOT, "swarm_agents", "cloudflare_coordinator.js"), "w",
          encoding="utf-8", newline="\n") as f:
    f.write(src)
print("  the source written")

# the deploy: the multipart body with the js and the map
B = b"d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba"
parts = []
parts.append(b"--" + B + b"\r\nContent-Disposition: form-data; name=\"cloudflare_coordinator.js\"\r\n\r\n"
             + src.encode("utf-8") + b"\r\n")
# the source map, the original one, so the deploy is complete
mapstart = raw.find(b"Content-Disposition: form-data; name=\"cloudflare_coordinator.js.map\"")
if mapstart != -1:
    ms = raw.find(b"\r\n\r\n", mapstart) + 4
    me = raw.find(b"\r\n--" + B, ms)
    parts.append(b"--" + B + b"\r\nContent-Disposition: form-data; name=\"cloudflare_coordinator.js.map\"\r\n\r\n"
                 + raw[ms:me] + b"\r\n")
parts.append(b"--" + B + b"--\r\n")
body = b"".join(parts)
print("  the multipart body:", len(body), "bytes")

D = os.path.join(ROOT, ".agent")
tok = open(os.path.join(D, "cf_token.txt"), encoding="utf-8").read().strip()
acct = None
for cfgp in ("swarm_agents/wrangler.toml", "wrangler.toml"):
    p2 = os.path.join(ROOT, cfgp.replace("/", os.sep))
    if os.path.exists(p2):
        cfg = open(p2, encoding="utf-8").read()
        m = re.search(r'account_id\s*=\s*"([^"]+)"', cfg)
        if m:
            acct = m.group(1)
            print("  the account from", cfgp, ":", acct)
            break
if not acct:
    print("  the account is not in the config")
else:
    url = "https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts/asi-swarm-hub" % acct
    req = urllib.request.Request(url, data=body, method="PUT",
        headers={"Authorization": "Bearer " + tok, "User-Agent": "asi-swarm",
                 "Content-Type": "multipart/form-data; boundary=" + B.decode()})
    try:
        with opener.open(req, timeout=240) as rr:
            print("  the deploy ->", rr.status, rr.read()[:260].decode("utf-8","replace"))
    except urllib.error.HTTPError as e:
        print("  the deploy ->", e.code, e.read()[:600].decode("utf-8","replace"))
    except Exception as e:
        print("  the deploy -> ERR", str(e)[:110])
