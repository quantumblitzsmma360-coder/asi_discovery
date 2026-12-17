import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
src = open(P, encoding='utf-8').read()
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
start = src.find('  // THE COLONY WEBHOOK.')
assert start != -1, 'the old route was not found'
end = src.find('  if (path === \"/memory/write\"', start)
assert end != -1, 'the memory write anchor was not found'
src = src[:start] + route + src[end:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('the route rewritten:', len(src), 'chars')
