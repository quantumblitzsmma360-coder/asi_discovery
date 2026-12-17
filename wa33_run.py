
import os
ROOT = "C:/Users/Kashy/asi_discovery"
for fn in (".github/workflows/asi_active.yml", ".github/workflows/asi_colony.yml"):
    p = os.path.join(ROOT, fn.replace("/", os.sep))
    print("=== %s ===" % fn)
    print(open(p, encoding="utf-8").read()[:1200])
    print()
