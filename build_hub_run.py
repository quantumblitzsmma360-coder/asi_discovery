import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
raw = open(os.path.join(ROOT, '_deployed_hub.js'), 'rb').read()
start = raw.find(b'\r\n\r\n') + 4
end = raw.find(b'\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba', start)
src = raw[start:end].decode('utf-8', 'replace')
route = open(os.path.join(ROOT, '_webhook_fetch.js'), encoding='utf-8').read()
ledger = open(os.path.join(ROOT, '_agent_ledger.js'), encoding='utf-8').read()
routes = open(os.path.join(ROOT, '_agent_routes.js'), encoding='utf-8').read()
refresh = open(os.path.join(ROOT, '_agent_refresh.js'), encoding='utf-8').read()
A = '  async fetch(request, env) {\n    try {\n      return await handle(request, env);'
assert A in src, 'the fetch anchor was not found'
src = src.replace(A, route, 1)
HELP = '  const first = '
h = src.find('async function handle(')
i = src.find(HELP, h)
assert i != -1, 'the handle first helper was not found'
j = src.find('\n', i) + 1
src = src[:j] + ledger + routes + refresh + src[j:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the file:', len(src), 'chars')
