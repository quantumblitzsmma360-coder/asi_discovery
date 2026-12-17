
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"
src = open(os.path.join(ROOT, "swarm_agents", "cloudflare_coordinator.js"), encoding="utf-8").read()
print("=== THE ROUTE, IN THE DEPLOYED SOURCE ===")
i = src.find("colony_webhook")
print("  the colony webhook at", i)
print(repr(src[max(0,i-300):i+300]))
print()
print("=== THE FETCH HANDLER, THE DISPATCH ===")
for m in re.finditer(r"async fetch\([^)]*\)", src):
    print("   ", m.group(0), "at", m.start())
# the block that handles the routes
j = src.find('if (path === "/queue/depth"')
print("  the first route at", j)
# what comes before it: the function it is in
print(repr(src[max(0,j-900):j+120]))
