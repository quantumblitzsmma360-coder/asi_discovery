
import os
ROOT = "C:/Users/Kashy/asi_discovery"
for fn in (".github/workflows/asi_active.yml", ".github/workflows/asi_recruiter.yml"):
    p = os.path.join(ROOT, fn.replace("/", os.sep))
    print("=== %s ===" % fn)
    b = open(p, "rb").read()
    print("  the bytes:", len(b), "| the tabs:", b.count(b"\t"), "| the crlf:", b.count(b"\r\n"))
    lines = b.decode("utf-8", "replace").split("\n")
    for i, l in enumerate(lines[:12], 1):
        print("   %2d| %s" % (i, l))
    print()
