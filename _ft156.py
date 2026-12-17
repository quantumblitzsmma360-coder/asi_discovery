import os
ROOT = 'C:/Users/Kashy/asi_discovery'
P = os.path.join(ROOT, '_deployed_hub.js')
src = open(P, encoding='utf-8').read()
route = open(os.path.join(ROOT, '_webhook_route.js'), encoding='utf-8').read()
ANCHOR = '    if (path === "/memory/write" && method === "POST") {'
assert ANCHOR in src, 'the memory write anchor was not found'
if '/colony_webhook' not in src:
    src = src.replace(ANCHOR, route + ANCHOR, 1)
    open(P, 'w', encoding='utf-8', newline=chr(10)).write(src)
    print('the webhook route added')
else:
    print('the webhook route is already there')
print('the file is now', len(src), 'chars')
