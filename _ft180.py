import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
src = open(P, encoding='utf-8').read()
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
# remove every copy
while True:
    s = src.find('  // THE COLONY WEBHOOK.')
    if s == -1:
        break
    e = src.find('  if (path === \"/memory/write\"', s)
    if e == -1:
        e = src.find('  if (path === \"/colony_events\"', s)
    if e == -1:
        break
    src = src[:s] + src[e:]
# THE SPOT: after the kv line and before the body parse. the helpers
# json, first, now, db and kv must exist, and the raw body must still
# be unread.
A = '  if (method === \"POST\") {'
i = src.find(A)
assert i != -1, 'the body parse anchor was not found'
src = src[:i] + route + src[i:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the file:', len(src), 'chars')
print('  the route at', src.find('colony_webhook'), 'the body parse at', src.find(A))
print('  the json helper at', src.find('const json ='), 'the first helper at', src.find('const first ='), 'the now at', src.find('const now ='))
