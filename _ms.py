
import os, sys, json
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT); sys.path.insert(0, ROOT)
import campaign as C

print("=== THE MESSAGE SETTINGS ===")
d = C.jtext(C.rpc("message_settings", {}, 241))
print(" ", json.dumps(d)[:700])
