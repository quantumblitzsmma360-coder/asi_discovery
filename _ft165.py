
import os, re, json, subprocess
ROOT = "C:/Users/Kashy/asi_discovery"

print("=== THE ACCOUNT, FROM EVERYWHERE ===")
cands = []
for base in (ROOT, os.path.expanduser("~"), os.path.join(os.path.expanduser("~"), ".wrangler")):
    for dirpath, dirnames, filenames in os.walk(base):
        # do not walk the huge trees
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", "__pycache__", ".venv", "venv", "AppData", "site-packages", "tor", ".cache")]
        for fn in filenames:
            if fn.endswith(".toml") and ("wrangler" in fn or fn == "config.toml"):
                p = os.path.join(dirpath, fn)
                try:
                    s = open(p, encoding="utf-8").read()
                except Exception:
                    continue
                m = re.search(r'account_id\s*=\s*"([^"]+)"', s)
                if m:
                    cands.append((p, m.group(1)))
        if len(cands):
            break
    if len(cands):
        break
for p, a in cands[:6]:
    print("   ", p, "->", a)

print()
print("=== THE CF CREDENTIAL MODULE ===")
r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && grep -n 'ACCOUNT\\|account_id' cf_credential.py 2>/dev/null|head -8"],
                   capture_output=True, text=True, timeout=60)
print((r.stdout or "")[:900])

print()
print("=== THE WRANGLER CLI, IS IT THERE ===")
r2 = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && (wrangler --version 2>&1 || npx wrangler --version 2>&1)|head -3"],
                    capture_output=True, text=True, timeout=120)
print((r2.stdout or "")[:400])
