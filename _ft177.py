
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"
P = os.path.join(ROOT, "swarm_agents", "cloudflare_coordinator.js")
src = open(P, encoding="utf-8").read()
print("=== EVERY 'req' IN THE SOURCE ===")
for m in re.finditer(r"\breq\b", src):
    i = m.start()
    line_start = src.rfind("\n", 0, i) + 1
    line_end = src.find("\n", i)
    line = src[line_start:line_end]
    if "request" in line and "req." not in line:
        continue
    print("   ", i, "|", line.strip()[:150])
