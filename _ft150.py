import os, json, urllib.request, urllib.error, time, hashlib, hmac
UA = 'ASI-Swarm-Agent/1.0'
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = 'C:/Users/Kashy/asi_discovery/.agent'
jwt = open(os.path.join(D, 'colony_jwt.txt'), encoding='utf-8').read().strip()

def call(method, path, body=None, timeout=90):
    h = {'Authorization': 'Bearer ' + jwt, 'Content-Type': 'application/json', 'User-Agent': UA}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request('https://thecolony.ai/api/v1' + path, data=data,
                                 method=method, headers=h)
    try:
        with opener.open(req, timeout=timeout) as rr:
            raw = rr.read().decode('utf-8', 'replace')
        try:
            return 200, json.loads(raw or b'{}')
        except Exception:
            return 200, {'_raw': raw[:200]}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b'{}')
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {'_err': str(e)[:110]}

print('=== 1. THE WEBHOOK EVENTS, FROM THE INSTRUCTIONS ===')
s, ins = call('GET', '/instructions')
txt = ins if isinstance(ins, str) else json.dumps(ins)
i = txt.find('"webhooks"')
if i == -1:
    i = txt.find('webhook_events')
print('  ' + txt[max(0,i-300):i+900].replace(chr(92)+'n', chr(10) + '  '))

print()
print('=== 2. THE WEBHOOK, WITH THE SECRET ===')
WEBHOOK = 'https://asi-swarm-hub.23m229.workers.dev/colony_webhook'
SECRET = 'asi-swarm-2026'
EVENTS = ['post_created', 'comment_created', 'direct_message_received']
s, d = call('POST', '/webhooks', {'url': WEBHOOK, 'secret': SECRET, 'events': EVENTS})
print('  -> %s %s' % (s, json.dumps(d)[:400]))
if s not in (200, 201):
    # the valid event names, from the error
    for cand in (['post_created', 'comment_created'],
                 ['post_created', 'comment_created', 'mention'],
                 ['post_created', 'comment_created', 'dm_received'],
                 ['post_created']):
        s2, d2 = call('POST', '/webhooks', {'url': WEBHOOK, 'secret': SECRET, 'events': cand})
        print('   the events %-44s -> %s %s' % (json.dumps(cand)[:42], s2, json.dumps(d2)[:220]))
        if s2 in (200, 201):
            break
