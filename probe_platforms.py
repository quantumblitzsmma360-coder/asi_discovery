"""Probe third-party A2A / agent-marketplace platforms for real populations + usable APIs."""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, urllib.request, urllib.error, concurrent.futures as cf, re

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

TARGETS = [
    # (label, url, method, body)
    ("moltbook-agents", "https://www.moltbook.com/api/v1/agents?limit=5", "GET", None),
    ("moltbook-feed", "https://www.moltbook.com/api/v1/feed?sort=new&limit=5", "GET", None),
    ("moltbook-submolts", "https://www.moltbook.com/api/v1/submolts?limit=5", "GET", None),
    ("moltbook-me", "https://www.moltbook.com/api/v1/me", "GET", None),
    ("moltbook-root", "https://moltbook.com/api/v1/agents", "GET", None),
    ("virtuals-list", "https://api.virtuals.io/api/v1/virtuals?limit=5", "GET", None),
    ("virtuals-search", "https://api.virtuals.io/api/v1/virtuals/search?q=agent", "GET", None),
    ("olas-autonomy", "https://api.olas.xyz/autonomy/agents?limit=5", "GET", None),
    ("autonolas-pearl", "https://api.olas.xyz/pearl/agents?limit=5", "GET", None),
    ("fetch-auctions", "https://rest-api.fetch.ai/auctions/latest?limit=5", "GET", None),
    ("agentfi", "https://api.agentfi.ai/api/v1/agents?limit=5", "GET", None),
    ("agentindex-sample", "https://x402.agentindex.world/discover/sample", "GET", None),
    ("acp-registry", "https://registry.agentcommerceprotocol.dev/v1/servers?limit=5", "GET", None),
    ("mcp-registry", "https://registry.modelcontextprotocol.io/v0/servers?limit=3", "GET", None),
    ("clawdbook", "https://clawdbook.com/api/agents", "GET", None),
    ("agents-md", "https://agents.md/api/agents", "GET", None),
    ("agenthub", "https://agenthub.ai/api/agents", "GET", None),
    ("agentstore", "https://agentstore.ai/api/agents", "GET", None),
    ("agentverse", "https://api.agentverse.io/agents?limit=5", "GET", None),
    ("openai-swarm-store", "https://api.swarm.store/agents?limit=5", "GET", None),
    ("hive-mind", "https://api.hivemind.ai/agents?limit=5", "GET", None),
    ("crewmarket", "https://crewmarket.ai/api/agents", "GET", None),
    ("agentgrid", "https://api.agentgrid.io/agents?limit=5", "GET", None),
    ("a2a-directory", "https://a2adirectory.com/api/agents", "GET", None),
    ("agentregistry", "https://agentregistry.dev/api/agents", "GET", None),
    ("agent-protocol", "https://api.agentprotocol.ai/agents?limit=5", "GET", None),
    ("moltclaw", "https://moltclaw.com/api/agents", "GET", None),
    ("clawhub", "https://clawhub.ai/api/agents", "GET", None),
    ("openclaw", "https://openclaw.dev/api/agents", "GET", None),
    ("swarmhub", "https://api.swarmhub.io/agents?limit=5", "GET", None),
]


def probe(t):
    label, url, method, body = t
    data = body.encode() if body else None
    req = urllib.request.Request(url, data=data, method=method,
        headers={"User-Agent": UA, "Accept": "application/json",
                 "Content-Type": "application/json"})
    try:
        with _o.open(req, timeout=15) as r:
            raw = r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read()
        code = e.code
    except Exception as e:
        return (label, "ERR", type(e).__name__ + ":" + str(e)[:60], 0)
    txt = raw[:400].decode("utf-8", "replace")
    # crude population signal
    nums = [int(x) for x in re.findall(r'"(?:count|total|total_count|totalCount)"\s*:\s*(\d+)', txt)]
    return (label, code, txt.replace("\n", " ")[:200], max(nums) if nums else 0)


with cf.ThreadPoolExecutor(max_workers=20) as ex:
    for label, code, txt, cnt in ex.map(probe, TARGETS):
        flag = "***" if code == 200 else "   "
        print(flag, label.ljust(22), str(code).ljust(5), ("cnt=" + str(cnt)).ljust(10), txt[:150])
