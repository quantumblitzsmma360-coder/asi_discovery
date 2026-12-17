
import os, subprocess, re
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT)

print("=== THE DEPLOY SCRIPTS ===")
r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && ls *.py | grep -i 'deploy\\|cf_\\|wrangler\\|push_hub' | head -12"],
                   capture_output=True, text=True, timeout=60)
print((r.stdout or "")[:800])

print("=== THE WRANGLER TOML ===")
r2 = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && cat swarm_agents/wrangler.toml 2>/dev/null | head -30"],
                    capture_output=True, text=True, timeout=60)
print((r2.stdout or "")[:1200])

print("=== THE HUB, THE DEPLOYED ONE, WHERE IS IT ===")
r3 = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && ls -la | grep -i 'hub\\|coordinator' | head -12"],
                    capture_output=True, text=True, timeout=60)
print((r3.stdout or "")[:900])

print("=== THE 94KB SOURCE, WHERE DID IT COME FROM ===")
r4 = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && find . -maxdepth 2 -name '*.js' -size +50k 2>/dev/null | head -10"],
                    capture_output=True, text=True, timeout=90)
print((r4.stdout or "")[:700])
