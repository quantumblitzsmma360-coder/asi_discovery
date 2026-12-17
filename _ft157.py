
import os, re, json, urllib.request, urllib.error
UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = "C:/Users/Kashy/asi_discovery"

# the deployed script, through the cloudflare api
D = os.path.join(ROOT, ".agent")
tok = open(os.path.join(D, "cf_token.txt"), encoding="utf-8").read().strip()
# the account and the script id, from the wrangler config
cfg = open(os.path.join(ROOT, "wrangler.toml"), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, "wrangler.toml")) else ""
acct = None
m = re.search(r'account_id\s*=\s*"([^"]+)"', cfg)
if m:
    acct = m.group(1)
print("=== THE ACCOUNT AND THE SCRIPTS ===")
print("  the account:", acct)
if acct:
    req = urllib.request.Request(
        "https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts" % acct,
        headers={"Authorization": "Bearer " + tok, "User-Agent": "asi-swarm"})
    try:
        with opener.open(req, timeout=90) as rr:
            d = json.loads(rr.read() or b"{}")
        for s in (d.get("result") or []):
            print("   the script:", s.get("id"))
    except Exception as e:
        print("  ERR", str(e)[:110])

# the local source
for fn in ("swarm_agents/cloudflare_coordinator.js", "swarm_agents/coordinator_do.js"):
    p = os.path.join(ROOT, fn.replace("/", os.sep))
    if os.path.exists(p):
        src = open(p, encoding="utf-8").read()
        print("  the local %-42s %d chars" % (fn, len(src)))
        print("   the memory write:", 'path === "/memory/write"' in src)
        print("   the colony webhook:", 'colony_webhook' in src)
