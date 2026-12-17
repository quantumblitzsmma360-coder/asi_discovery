
import os, subprocess, json, time
ROOT = "C:/Users/Kashy/asi_discovery"

print("=== THE CF CREDENTIAL MODULE, WHAT IT READS ===")
r = subprocess.run(["bash","-lc","cd /c/Users/Kashy/asi_discovery && head -60 cf_credential.py"],
                   capture_output=True, text=True, timeout=60)
print((r.stdout or "")[:2600])
