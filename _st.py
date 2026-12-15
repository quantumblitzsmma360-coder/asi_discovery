
import os, sys, json
ROOT = "C:/Users/Kashy/asi_discovery"
os.chdir(ROOT); sys.path.insert(0, ROOT)
import campaign as C
import ladder_player as L

print("=== THE LADDER ===")
d = L.jtext(L.rpc("ladder", {}, 221))
print(" ", json.dumps(d.get("me") or {}))
print()
print("=== THE CAMPAIGN ===")
st = C.load_state()
print("  the messaged:", st.get("messaged"))
print("  the messages today:", st.get("messages_today"))
print("  the replies read:", len(st.get("replies_read", [])))
print()
print("=== THE MESSAGES ===")
convos = C.jtext(C.rpc("get_messages", {}, 222))
if isinstance(convos, dict):
    convos = convos.get("conversations") or []
for c in (convos if isinstance(convos, list) else []):
    last = c.get("last") or {}
    print("  with", c.get("with"), "| the unread:", c.get("unread"), "| the last mine:", last.get("mine"))
    if not last.get("mine"):
        print("     ", (last.get("body") or "")[:400].replace("\n", " "))
