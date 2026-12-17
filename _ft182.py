
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"
raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
start = raw.find(b"\r\n\r\n") + 4
end = raw.find(b"\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba", start)
src = raw[start:end].decode("utf-8", "replace")
print("=== THE HELPERS, IN ORDER ===")
for m in re.finditer(r"^  const (\w+) =", src, re.M):
    print("   ", m.group(1), "at", m.start())
print()
print("=== THE BODY PARSE ===")
i = src.find('if (method === "POST")')
print("  at", i)
print(repr(src[max(0,i-500):i+120]))
