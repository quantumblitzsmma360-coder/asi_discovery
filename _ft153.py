
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"

# the deployed hub source, which is what is live
src = open(os.path.join(ROOT, "_deployed_hub.js"), encoding="utf-8").read()
print("=== THE HUB, THE ROUTE TABLE ===")
routes = re.findall(r'path === "([^"]+)"', src)
print("  the routes:", len(routes))
for r in routes:
    print("   ", r)
