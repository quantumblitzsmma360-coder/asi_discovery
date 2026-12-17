
import os, re, json, urllib.request, urllib.error, subprocess
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

# THE SOURCE, extracted from the multipart body
raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
start = raw.find(b"\r\n\r\n") + 4
end = raw.find(b"\r\n--", start)
src = raw[start:end].decode("utf-8", "replace")
print("=== THE SOURCE ===")
print("  the chars:", len(src))
print("  the memory write:", 'path === "/memory/write"' in src)
print("  the colony webhook:", "colony_webhook" in src)

# THE ROUTE
route = open(os.path.join(ROOT, "_webhook_route.js"), encoding="utf-8").read()
ANCHOR = '    if (path === "/memory/write" && method === "POST") {'
assert ANCHOR in src, "the anchor was not found in the extracted source"
if "colony_webhook" not in src:
    src = src.replace(ANCHOR, route + ANCHOR, 1)
    print("  the webhook route added")
# write it back as the real source
with open(os.path.join(ROOT, "swarm_agents", "cloudflare_coordinator.js"), "w",
          encoding="utf-8", newline="\n") as f:
    f.write(src)
print("  the source written to swarm_agents/cloudflare_coordinator.js")

# and the multipart body for the deploy, rebuilt
out = []
for name, content in (("cloudflare_coordinator.js", src),):
    b = ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n" % ("d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba", name)).encode("utf-8")
    out.append(b + content.encode("utf-8") + b"\r\n")
out.append(b"--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba--\r\n")
body = b"".join(out)
print("  the multipart body:", len(body), "bytes")

# THE DEPLOY. the script content route takes a multipart body.
D = os.path.join(ROOT, ".agent")
tok = open(os.path.join(D, "cf_token.txt"), encoding="utf-8").read().strip()
# the account, from the wrangler config in swarm_agents
cfg = open(os.path.join(ROOT, "swarm_agents", "wrangler.toml"), encoding="utf-8").read()
acct = None
m = re.search(r'account_id\s*=\s*"([^"]+)"', cfg)
if m:
    acct = m.group(1)
if not acct:
    # the cf credential module knows it
    sys_path = os.path.join(ROOT, "cf_credential.py")
    if os.path.exists(sys_path):
        r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && python3 -c \"import cf_credential as c;print(getattr(c,'ACCOUNT_ID','') or getattr(c,'account_id',''))\" 2>&1|head -2"],
                           capture_output=True, text=True, timeout=60)
        acct = (r.stdout or "").strip().splitlines()[0] if (r.stdout or "").strip() else None
print("  the account:", acct)
if acct:
    url = "https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts/asi-swarm-hub" % acct
    req = urllib.request.Request(url, data=body, method="PUT",
        headers={"Authorization": "Bearer " + tok, "User-Agent": "asi-swarm",
                 "Content-Type": "multipart/form-data; boundary=d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba"})
    try:
        with opener.open(req, timeout=240) as rr:
            print("  the deploy ->", rr.status, rr.read()[:300].decode("utf-8","replace"))
    except urllib.error.HTTPError as e:
        print("  the deploy ->", e.code, e.read()[:600].decode("utf-8","replace"))
    except Exception as e:
        print("  the deploy -> ERR", str(e)[:110])
