
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"

for fn in ("_deployed_hub.js", "swarm_agents/cloudflare_coordinator.js"):
    p = os.path.join(ROOT, fn)
    if not os.path.exists(p):
        continue
    src = open(p, encoding="utf-8").read()
    print("=== %s (%d chars) ===" % (fn, len(src)))
    # the memory write handler, as the model
    i = src.find('path === "/memory/write"')
    if i == -1:
        print("  the memory write route was not found")
        continue
    seg = src[i-200:i+1800]
    print("  the memory write, in context:")
    print("  " + seg[:1600].replace("\n", chr(10) + "  "))
    break
