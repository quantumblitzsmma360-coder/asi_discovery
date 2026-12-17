import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
raw = open(os.path.join(ROOT, '_deployed_hub.js'), 'rb').read()
start = raw.find(b'\r\n\r\n') + 4
end = raw.find(b'\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba', start)
src = raw[start:end].decode('utf-8', 'replace')
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
A = '  const first = '
i = src.find(A)
assert i != -1, 'the first helper was not found'
j = src.find('\n', i) + 1
src = src[:j] + route + src[j:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the file:', len(src), 'chars')
print('  the route at', src.find('colony_webhook'), 'the body parse at', src.find('if (method === \"POST\")'))
