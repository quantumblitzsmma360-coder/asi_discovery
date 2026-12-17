import os, re
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
src = open(P, encoding='utf-8').read()
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
print('  the colony_webhook before:', src.count('/colony_webhook'))
# remove EVERY copy of the route block, and put the good one in
while True:
    s = src.find('  // THE COLONY WEBHOOK.')
    if s == -1:
        break
    e = src.find('  if (path === \"/memory/write\"', s)
    if e == -1:
        break
    src = src[:s] + src[e:]
src = src.replace('  if (path === \"/memory/write\"', route + '  if (path === \"/memory/write\"', 1)
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the colony_webhook after:', src.count('/colony_webhook'))
print('  the req.text after:', src.count('req.text()'))
print('  the file:', len(src), 'chars')
