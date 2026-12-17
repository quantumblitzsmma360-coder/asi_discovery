
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"
raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
print("=== THE MULTIPART PARTS ===")
for m in re.finditer(rb"Content-Disposition: form-data; name=\"([^\"]+)\"", raw):
    print("   the part:", m.group(1).decode(), "at", m.start())
# the boundary lines
for m in re.finditer(rb"\r\n--[0-9a-f]{20,}", raw):
    print("   the boundary at", m.start(), repr(raw[m.start():m.start()+80]))
