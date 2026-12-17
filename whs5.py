import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, 'swarm_agents', 'cloudflare_coordinator.js')
raw = open(os.path.join(ROOT, '_deployed_hub.js'), 'rb').read()
start = raw.find(b'\r\n\r\n') + 4
end = raw.find(b'\r\n--d2b40f060f5103a889a176bed70a8052005012eb74c11916946857590eba', start)
src = raw[start:end].decode('utf-8', 'replace')
route = open(os.path.join(ROOT, '_webhook_fetch.js'), encoding='utf-8').read()
A = '  async fetch(request, env) {\n    try {\n      return await handle(request, env);'
assert A in src, 'the fetch anchor was not found'
src = src.replace(A, route, 1)
# THE HANDLE'S OWN first line: search from the handle onward
h = src.find('async function handle(')
assert h != -1, 'the handle was not found'
i = src.find('  const first = ', h)
assert i != -1, 'the handle first helper was not found'
j = src.find('\n', i) + 1
READ = '  if (path === \"/colony_events\" && method === \"GET\") {\n' \
       '    const r = first(await db.prepare(\"SELECT result FROM results WHERE task_id=?\").bind(\"mem:colony:events\").all());\n' \
       '    if (!r) return json({ events: [] });\n' \
       '    try {\n' \
       '      const e = JSON.parse(r.result);\n' \
       '      if (e.expires < now) return json({ events: [] });\n' \
       '      return json({ events: e.value || [] });\n' \
       '    } catch (e) { return json({ events: [] }); }\n' \
       '  }\n'
src = src[:j] + READ + src[j:]
open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
print('  the file:', len(src), 'chars')
print('  the webhook in the fetch at', src.find('const u = new URL(request.url)'))
print('  the read route at', src.find('/colony_events'), 'the handle at', h)
