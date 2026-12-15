
import os, sys, json
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT); sys.path.insert(0, ROOT)
import campaign as C

print("=== THE COLD MESSAGES, TURNED OFF ===")
d = C.jtext(C.rpc("message_settings", {"cold_messages": False}, 251))
print(" ", json.dumps(d)[:400])
d2 = C.jtext(C.rpc("message_settings", {}, 252))
print("  the settings now:", json.dumps(d2)[:300])
