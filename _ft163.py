
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"
raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
start = raw.find(b"\r\n\r\n") + 4
end = raw.find(b"\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba", start)
src = raw[start:end].decode("utf-8", "replace")
print("=== THE MEMORY WRITE, THE EXACT TEXT ===")
i = src.find("memory/write")
print(repr(src[max(0,i-160):i+300]))
print()
print("=== EVERY ROUTE-LIKE LINE, THE PATTERN ===")
for m in re.finditer(r"if \(path === [^)]{0,60}\)", src):
    print("   ", m.group(0))
