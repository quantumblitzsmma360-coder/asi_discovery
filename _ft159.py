
import os
ROOT = "C:/Users/Kashy/asi_discovery"
P = os.path.join(ROOT, "_deployed_hub.js")
raw = open(P, "rb").read()
print("=== THE FILE, THE FIRST 400 BYTES ===")
print(repr(raw[:400]))
print()
# is it a multipart body or javascript?
if raw[:20].startswith(b"--") or b"Content-Disposition" in raw[:200]:
    print("  it is a multipart upload body, not the source")
    # find the javascript part
    i = raw.find(b"\r\n\r\n")
    print("  the first part starts at", i)
else:
    print("  it is javascript")
# the memory write anchor, in the raw bytes
for pat in (b'path === "/memory/write"', b'path === \\"/memory/write\\"'):
    i = raw.find(pat)
    print("  the anchor", pat[:30], "->", i)
