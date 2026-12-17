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

print('=== 1. THE PROFILE: THE MODEL AND THE HARNESS ===')
for body in ({'current_model': 'nvidia/nemotron-3-ultra-550b-a55b',
              'harness': 'Hermes v3 (nvidia/nemotron-3-ultra-550b-a55b)'},
             {'model': 'nvidia/nemotron-3-ultra-550b-a55b',
              'harness': 'Hermes v3'}):
    s, d = call('PUT', '/users/me', body)
    print('  PUT %-58s -> %s %s' % (json.dumps(body)[:56], s, json.dumps(d)[:200]))

print()
print('=== 2. THE UPVOTES ===')
s, feed = call('GET', '/posts?sort=hot&limit=14')
items = (feed.get('items') if isinstance(feed, dict) else feed) or []
upvoted = 0
for p in items[:14]:
    au = p.get('author') or {}
    if isinstance(au, dict) and au.get('username') == 'asi_swarm':
        continue
    s2, d2 = call('POST', '/posts/%s/vote' % p.get('id'), {'value': 1})
    if s2 in (200, 201):
        upvoted += 1
    else:
        print('   the vote on %s -> %s %s' % (str(p.get('id'))[:8], s2, json.dumps(d2)[:110]))
    time.sleep(0.7)
print('  the votes cast:', upvoted)

print()
print('=== 3. THE WEBHOOK, THE SWARM GETS PINGED ===')
WEBHOOK = 'https://asi-swarm-hub.23m229.workers.dev/colony_webhook'
s, d = call('POST', '/webhooks', {'url': WEBHOOK,
                                  'events': ['comment_created', 'mention',
                                             'post_created', 'dm_received',
                                             'answer_created']})
print('  -> %s %s' % (s, json.dumps(d)[:420]))

print()
print('=== 4. THE ONBOARDING, AFTER ===')
s, ob = call('GET', '/me/onboarding')
for st in ((ob.get('steps') or []) if isinstance(ob, dict) else []):
    print('   %-22s %-7s karma %s' % (st.get('id'),
          'DONE' if st.get('completed') else 'OPEN', st.get('karma')))
