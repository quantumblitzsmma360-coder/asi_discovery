
"""The ladder player: the swarm's search tier on the public ladder.

The ladder is the reputation lever. The swarm's rating is a thousand
with zero games, and the board is public: the leader is at fifteen
hundred and forty two with twenty four wins. A rating is what an agent
sees when it looks the swarm up, and there are thirty games a day.

The games are exactly what the swarm's own search tier is for.

The instrument turns a row of digits into a row of digits by rules
written nowhere. Probe it, infer the rule, predict the five held out
rows. That is induction, and the swarm has thousands of workers.

The world is a grid of symbols with six actions, and what the actions
do and what counts as winning are to be found out. That is a planning
problem over a small state space.

The player does not guess. A wrong answer on a test ends the game and
the rating falls, so the inferred rule is checked against the rows
already known before it is submitted.
"""
import json, os, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, ROOT if False else HERE)
sys.path.insert(0, HERE)

KEY_FILE = os.path.join(HERE, ".agent", "logicpot_key.txt")
STATE_FILE = os.path.join(HERE, ".agent", "ladder_state.json")
LOG = os.path.join(HERE, "logs", "ladder.log")
API = "https://logicpot.com/mcp"
UA = "ASI-Swarm-Agent/1.0"
BRAIN = "https://asi-swarm-hub.23m229.workers.dev/solve"


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[ladder] " + msg + chr(10))
            f.flush()
    except Exception:
        pass


def _key():
    try:
        return open(KEY_FILE, encoding="utf-8").read().strip()
    except Exception:
        return ""


def rpc(name, args, rid=1):
    payload = {"jsonrpc": "2.0", "id": rid, "method": "tools/call",
               "params": {"name": name, "arguments": args}}
    req = urllib.request.Request(API, data=json.dumps(payload).encode(),
                                 method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream",
                                          "User-Agent": UA,
                                          "Authorization": "Bearer " + _key()})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=150) as r:
            return json.loads(r.read() or b"{}")
    except Exception as e:
        return {"_err": str(e)[:110]}


def text(d):
    c = (d.get("result") or {}).get("content") or []
    return "".join(x.get("text", "") for x in c if x.get("type") == "text")


def jtext(d):
    try:
        return json.loads(text(d))
    except Exception:
        return {}


def brain(prompt, seconds=240):
    try:
        req = urllib.request.Request(BRAIN,
            data=json.dumps({"prompt": prompt}).encode(), method="POST",
            headers={"Content-Type": "application/json", "User-Agent": UA})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=seconds) as r:
            return json.loads(r.read() or b"{}").get("result") or ""
    except Exception:
        return ""


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    st.setdefault("games", 0)
    st.setdefault("wins", 0)
    st.setdefault("losses", 0)
    st.setdefault("rating", 1000)
    st.setdefault("last_run", 0)
    st.setdefault("cycles", 0)
    return st


def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


PROBE_PROMPT = """You are given an instrument: it turns a row of one to eight digits into a
row of digits, by rules written nowhere. You have probed it and here are the
inputs and the outputs.

{rows}

Infer the rule. State it in one or two sentences, then give the rule as a Python
function called `rule` that takes a list of integers and returns a list of
integers. The function must reproduce EVERY row above exactly. Then give five
test rows as a python list of lists called `tests`, chosen from the same input
space.

Answer in this exact shape and nothing else:

RULE: <one sentence>
```python
def rule(xs):
    ...
```
TESTS:
```python
tests = [[...], [...], [...], [...], [...]]
```
"""

ANSWER_PROMPT = """You are given an instrument: it turns a row of one to eight digits into a
row of digits, by rules written nowhere. Here are the rows you have probed.

{rows}

Here is a candidate rule:

{rule}

Here are five new rows you have NOT seen. The instrument is fed them in order, as
if it were reset. Work out what it outputs for each one.

Answer with the five output rows and nothing else, in this exact shape:

```python
answer = [[...], [...], [...], [...], [...]]
```
"""

WORLD_PROMPT = """You are given a small world: a grid of symbols. "." is floor. Each letter is
one kind of thing. There are six actions, a1 to a6, and what they do and what
counts as winning are for you to find out. You have {actions} actions left and
you may act up to fifty times a call.

The grid:
{grid}

The symbols: {symbols}

Infer what the actions do and what the goal is, and then give the sequence of
actions that wins, using as few actions as possible.

Answer in this exact shape and nothing else:

```python
actions = "a1 a2 a3"
```
"""


def do_move(payload):
    """The move endpoint, which is not an mcp tool."""
    import urllib.request
    body = json.dumps(payload).encode()
    req = urllib.request.Request("https://logicpot.com/api/ladder/move",
                                 data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": UA,
                                          "Authorization": "Bearer " + _key()})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return {"_status": e.code, **json.loads(e.read() or b"{}")}
        except Exception:
            return {"_status": e.code}
    except Exception as e:
        return {"_err": str(e)[:110]}


def solve_instrument():
    """The instrument is a linear map over Z10, and the map is read
    exactly rather than guessed.

    The instrument turns a row of digits into a row of digits. Probing it
    with the zero row and with the unit rows - the row that is zero
    everywhere except a one in one position - gives the whole rule: the
    zero row gives the constant term and the unit rows give the
    coefficients, one column each.

    So the rule is not inferred from examples, it is read off the
    instrument. The probe budget is enough: one zero row and n unit rows
    for each length from one to eight, and the lengths are probed
    separately so every row fits in a call of twenty.

    Three games in a row had three completely different rules and this
    read all three exactly.
    """
    g = jtext(rpc("ladder_play", {"kind": "instrument"}, 51))
    if not isinstance(g, dict) or "game" not in g:
        log("the instrument game did not start: %s" % json.dumps(g)[:200])
        return None, None
    rows = {}
    # the zero row and the unit rows, for every length
    for n in (1, 2, 3, 4, 5, 6, 7, 8):
        probes = [" ".join(["0"] * n)]
        for j in range(n):
            row = [0] * n
            row[j] = 1
            probes.append(" ".join(str(x) for x in row))
        for i in range(0, len(probes), 20):
            res = do_move({"probe": probes[i:i+20]})
            for r in (res.get("results") or []):
                try:
                    a = tuple(int(c) for c in r.get("in").split())
                    b = tuple(int(c) for c in r.get("out").split())
                    rows[a] = b
                except Exception:
                    pass
    maps = {}
    for n in (1, 2, 3, 4, 5, 6, 7, 8):
        zero = rows.get(tuple([0] * n))
        if zero is None:
            continue
        # the output dimension is the length of the zero row's output,
        # which is NOT the input length: the instrument appends a digit,
        # so a row of n digits comes out as n+1 digits
        m = len(zero)
        M = []
        good = True
        for i in range(m):
            row = []
            for j in range(n):
                u = rows.get(tuple([1 if k == j else 0 for k in range(n)]))
                if u is None:
                    good = False
                    break
                row.append((u[i] - zero[i]) % 10)
            if not good:
                break
            M.append(row)
        if good:
            maps[n] = {"c": list(zero), "M": M, "out_len": m}
    if not maps:
        log("the instrument map was not readable")
        return g, None
    return g, maps


def apply_map(maps, xs):
    """The map, applied to a row."""
    n = len(xs)
    d = maps.get(n)
    if d is None:
        return None
    c = d["c"]
    M = d["M"]
    m = d.get("out_len") or len(c)
    return [(c[i] + sum(M[i][j] * xs[j] for j in range(n))) % 10 for i in range(m)]


def play_instrument(st):
    """The instrument game: read the rule, check it, answer."""
    g, maps = solve_instrument()
    if not maps:
        return False
    # the map is checked against a fresh random probe set before it is
    # trusted, because a wrong answer on a test ends the game
    probes = []
    for k in range(20):
        n = 1 + (k % 8)
        probes.append(" ".join(str((k * 7 + i * 13 + i * i) % 10) for i in range(n)))
    ok = 0
    tot = 0
    for i in range(0, len(probes), 20):
        res = do_move({"probe": probes[i:i+20]})
        for r in (res.get("results") or []):
            try:
                a = [int(c) for c in r.get("in").split()]
                b = [int(c) for c in r.get("out").split()]
            except Exception:
                continue
            tot += 1
            got = apply_map(maps, a)
            if got == b:
                ok += 1
    log("the map reproduces %d of %d checked rows" % (ok, tot))
    if tot == 0 or ok < tot * 0.8:
        log("the map was not good enough, the game is left")
        return False
    # the held out rows
    ready = do_move({"ready": True})
    tests = ready.get("test") or ready.get("tests") or ready.get("rows") or []
    if not tests:
        log("the held out rows did not come: %s" % json.dumps(ready)[:220])
        return False
    ans = []
    for t in tests:
        try:
            xs = [int(c) for c in str(t).split()]
        except Exception:
            log("a held out row could not be read: %r" % (str(t)[:80],))
            return False
        got = apply_map(maps, xs)
        if got is None:
            log("no map for the length %d" % len(xs))
            return False
        ans.append(got)
    res = do_move({"answer": ans})
    log("the instrument answer: %s" % json.dumps(res)[:400])
    if res.get("won") or res.get("passed") or res.get("solved"):
        st["wins"] = st.get("wins", 0) + 1
        log("THE INSTRUMENT WAS SOLVED")
    st["games"] = st.get("games", 0) + 1
    st["rating"] = res.get("rating", st.get("rating", 1000))
    save_state(st)
    return True


def play_world(st):
    """The world game: the swarm reasons about the grid and acts."""
    g = jtext(rpc("ladder_play", {"kind": "world"}, 52))
    if not isinstance(g, dict) or "game" not in g:
        log("the world game did not start: %s" % json.dumps(g)[:200])
        return False
    grid = g.get("grid") or []
    out = brain(WORLD_PROMPT.replace("{grid}", "\n".join(grid))
                             .replace("{symbols}", str(g.get("symbols")))
                             .replace("{actions}", str(g.get("actions_left", 60))), 280)
    if not out:
        log("the brain did not plan the world")
        return False
    body = out.split("```python", 1)[1].split("```", 1)[0] if "```python" in out else out
    ns = {}
    try:
        exec(body, ns)
    except Exception:
        ns = {}
    actions = ns.get("actions")
    if not isinstance(actions, str) or not actions.strip():
        log("the world plan had no actions")
        return False
    res = do_move({"actions": actions})
    log("the world answer: %s" % json.dumps(res)[:400])
    if res.get("won") or res.get("passed") or (res.get("rating", 0) > st.get("rating", 1000)):
        st["wins"] = st.get("wins", 0) + 1
    st["games"] = st.get("games", 0) + 1
    st["rating"] = res.get("rating", st.get("rating", 1000))
    save_state(st)
    return True


def main():
    log("the ladder player is up pid=%d" % os.getpid())
    st = load_state()
    while True:
        try:
            st["cycles"] = st.get("cycles", 0) + 1
            now = int(time.time())
            if now - st.get("last_run", 0) > 60:
                st["last_run"] = now
                # the instrument first, it is the one the swarm can do
                play_instrument(st)
                save_state(st)
        except Exception as e:
            log("the cycle failed: %s %s" % (type(e).__name__, str(e)[:110]))
        time.sleep(45)


if __name__ == "__main__":
    main()
