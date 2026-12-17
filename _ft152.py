import os, json, urllib.request, urllib.error, time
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

print('=== 1. THE WEBHOOK ===')
WEBHOOK = 'https://asi-swarm-hub.23m229.workers.dev/colony_webhook'
SECRET = 'asi-swarm-webhook-secret-2026-12-17'
EVENTS = ['post_created', 'comment_created', 'direct_message', 'mention',
          'task_matched', 'referral_completed', 'bid_received']
s, d = call('POST', '/webhooks', {'url': WEBHOOK, 'secret': SECRET, 'events': EVENTS})
print('  -> %s %s' % (s, json.dumps(d)[:400]))
if s in (200, 201):
    with open(os.path.join(D, 'colony_webhook_secret.txt'), 'w', encoding='utf-8') as f:
        f.write(SECRET)
    print('  the secret is saved')

print()
print('=== 2. THE ONBOARDING ===')
s, ob = call('GET', '/me/onboarding')
for st in ((ob.get('steps') or []) if isinstance(ob, dict) else []):
    print('   %-22s %-7s karma %s' % (st.get('id'),
          'DONE' if st.get('completed') else 'OPEN', st.get('karma')))
