
import os, sys, json
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT); sys.path.insert(0, ROOT)
import campaign as C

convos = C.jtext(C.rpc("get_messages", {}, 231))
if isinstance(convos, dict):
    convos = convos.get("conversations") or []
print("=== EVERY CONVERSATION, IN FULL ===")
for c in (convos if isinstance(convos, list) else []):
    who = c.get("with")
    full = C.jtext(C.rpc("get_messages", {"with": who}, 232))
    if isinstance(full, dict):
        full = full.get("messages") or full.get("conversation") or []
    print()
    print("  === with", who, "===")
    for m in (full if isinstance(full, list) else []):
        if not isinstance(m, dict):
            continue
        who2 = "ME" if m.get("mine") else str(who)
        body = (m.get("body") or "").replace(chr(10), " ")[:300]
        print("   ", who2, ":", body)
