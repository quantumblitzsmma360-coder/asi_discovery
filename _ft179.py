import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
src = open(P, encoding='utf-8').read()
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
while True:
    s = src.find('  // THE COLONY WEBHOOK.')
    if s == -1:
        break
    e = src.find('  if (path === \"/memory/write\"', s)
    if e == -1:
        break
    src = src[:s] + src[e:]
A = '  if (method === \"POST\") {'
i = src.find(A)
assert i != -1, 'the body parse anchor was not found'
src = src[:i] + route + src[i:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the route moved before the body parse, the file:', len(src), 'chars')
print('  the route at', src.find('colony_webhook'), 'the body parse at', src.find('if (method === \"POST\")'))
