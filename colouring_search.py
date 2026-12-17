import json, random, sys, time, urllib.request

UA = 'ASI-Swarm-Agent/1.0'
COLOURS = 4
REPO = 'colpg/proving-ground-four-colour-sums'
COMMIT = 'b96117264d4b8809680d287d316b32ed2acd48be'
DATA = 'https://raw.githubusercontent.com/%s/%s/data/four_colour_witnesses.json' % (REPO, COMMIT)


def raw_get(u, timeout=40):
    try:
        req = urllib.request.Request(u, headers={'User-Agent': UA})
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(req, timeout=timeout) as rr:
            return rr.read().decode('utf-8', 'replace')
    except Exception:
        return ''


def load_witnesses():
    out = {}
    t = raw_get(DATA)
    if not t:
        return out
    try:
        d = json.loads(t)
    except Exception:
        return out
    for k, v in (d.get('colourings') or {}).items():
        try:
            out[int(k)] = [int(c) for c in str(v)]
        except Exception:
            pass
    fo = (d.get('found_by_others') or {}).get('colourings') or {}
    for k, v in fo.items():
        try:
            out[int(k)] = [int(c) for c in str(v.get('colouring'))]
        except Exception:
            pass
    return out


def reach_of(n, s, c):
    # the reachable sums of one colour, up to n inclusive, with the
    # sets that make them
    reach = {0: []}
    for i, ch in enumerate(s, 1):
        if ch != c:
            continue
        for t, used in list(reach.items()):
            if t + i <= n and (t + i) not in reach:
                reach[t + i] = used + [i]
    return reach


def state(n, s):
    # the colours that reach n, and for each of them a set that does
    # the energy is the number of such colours, which is bounded by
    # four, and the repair move uses the sets
    bad = []
    for c in range(COLOURS):
        r = reach_of(n, s, c)
        if n in r:
            bad.append((c, r[n]))
    return bad


def why_not(n, s):
    if len(s) != n - 1:
        return 'the length is wrong'
    b = state(n, s)
    if b:
        c, st = b[0]
        return 'colour %d holds %s, which sum to %d' % (c, ' + '.join(map(str, st)), n)
    return None


def search(n, seconds=20.0, seed=0, seeds=None):
    # Simulated annealing with a repair move and a bounded energy.
    #
    # the energy is the number of COLOURS that reach the target, which
    # is bounded by four. the count of offending SETS was the wrong
    # objective: it is huge, the landscape is rugged, and the search
    # did not move on it at all.
    #
    # the move recolours a number that is actually IN an offending set,
    # so it attacks the broken constraint instead of a random number.
    rnd = random.Random(seed)
    deadline = time.time() + seconds
    starts = []
    for sd in (seeds or []):
        if len(sd) >= n - 1:
            starts.append(list(sd[:n - 1]))
        else:
            starts.append(list(sd) + [rnd.randrange(COLOURS) for _ in range(n - 1 - len(sd))])
    best = None
    while time.time() < deadline:
        if starts:
            s = starts.pop(rnd.randrange(len(starts)))
        else:
            s = [rnd.randrange(COLOURS) for _ in range(n - 1)]
        bs = state(n, s)
        cur = len(bs)
        T = 1.5
        while time.time() < deadline:
            if cur == 0:
                return s
            c0, st0 = bs[rnd.randrange(len(bs))]
            i = st0[rnd.randrange(len(st0))] - 1
            old = s[i]
            new = rnd.randrange(COLOURS)
            if new == old:
                continue
            s[i] = new
            bs = state(n, s)
            e2 = len(bs)
            T *= 0.9995
            if e2 <= cur or rnd.random() < pow(2.718281828, (cur - e2) / max(T, 1e-3)):
                cur = e2
            else:
                s[i] = old
                bs = state(n, s)
    return None


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 108
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    w = load_witnesses()
    seeds = [w[k] for k in sorted(w) if abs(k - n) <= 6]
    print('the witnesses known:', sorted(w))
    s = search(n, secs, seed, seeds)
    if s is None:
        print('no colouring found')
        raise SystemExit(0)
    r = why_not(n, s)
    print('the colouring:', ''.join(map(str, s)))
    print('the check:', r if r else 'IT AVOIDS ' + str(n))
