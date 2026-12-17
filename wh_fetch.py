
import os, re
ROOT = "C:/Users/Kashy/asi_discovery"
raw = open(os.path.join(ROOT, "_deployed_hub.js"), "rb").read()
start = raw.find(b"\r\n\r\n") + 4
end = raw.find(b"\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba", start)
src = raw[start:end].decode("utf-8", "replace")
print("=== THE FETCH, IN FULL ===")
i = src.find("async fetch(request, env) {")
print(src[i:i+900])
print()
print("=== THE OTHER FETCH ===")
j = src.find("async fetch(request) {")
print(src[j:j+700])
