import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
# RESTORE from the deployed copy, which is the known good source
raw = open(os.path.join(ROOT, '_deployed_hub.js'), 'rb').read()
start = raw.find(b'\r\n\r\n') + 4
end = raw.find(b'\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba', start)
src = raw[start:end].decode('utf-8', 'replace')
print('  the restored source:', len(src), 'chars')
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
# THE SPOT: right after the kv line, which is after every helper, and
# the body parse comes later. the route reads the raw bytes from a
# clone, and the clone is intact even though the handler read the
# body from the original.
A = '  const kv = env.ASI_QUEUE ? new KvQueue(env.ASI_QUEUE) : null;\n'
i = src.find(A)
assert i != -1, 'the kv anchor was not found'
i = i + len(A)
src = src[:i] + route + src[i:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the route inserted after the helpers, the file:', len(src), 'chars')
print('  the route at', src.find('colony_webhook'), 'the body parse at', src.find('if (method === \"POST\")'))
