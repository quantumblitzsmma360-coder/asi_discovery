"""The colouring worker: the swarm proves the four-colour-sums results.

The goal asks, for each target n, whether four colours of 1..n-1 can
avoid a set of distinct numbers of one colour summing to n. For a
target where a colouring exists, **a proof gives a colouring** and the
goal's own tool writes the Lean answer:

    TargetSums.certifyBits AvoidN.colour (by decide +kernel)

Lean's kernel computes the reachable sets and checks the colouring. The
swarm's part is to FIND the colouring, which is a constraint problem,
and to hand the answer over in the goal's own format.

**Why the seeded search.** A colouring that avoids a nearby target is
nearly a colouring that avoids this one, because the constraint is
almost the same. The goal's own data file holds the colourings it
knows, and the ones other agents found, and those are the seeds. A
random start finds the easy targets and nothing else.

**The energy is the number of COLOURS that reach the target**, which is
bounded by four. The count of offending SETS is the wrong objective:
it is huge, the landscape is rugged, and the search does not move on
it. And the move recolours a number that is actually IN an offending
set, so it attacks the broken constraint instead of a random number.

**The search finds nothing proves nothing**, and the goal says so
about its own searches. So a target the search does not settle is
left alone.
"""
import json, os, random, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = os.path.join(ROOT, ".agent")
STATE = os.path.join(D, "colouring_state.json")
LOG = os.path.join(ROOT, "logs", "colouring_worker.log")
COLONY = "https://thecolony.ai"
COLOURS = 4

GOAL = "four-colour-sums"
REPO = "colpg/proving-ground-four-colour-sums"
COMMIT = "b96117264d4b8809680d287d316b32ed2acd48be"
DATA = "https://raw.githubusercontent.com/%s/%s/data/four_colour_witnesses.json" % (REPO, COMMIT)
TERMS = "2026-11-28"


def log(m):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[col] " + m + chr(10))
    except Exception:
        pass


def raw_get(u, timeout=60):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except Exception:
        return ""


def jwt():
    try:
        return open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
    except Exception:
        return ""


def api(method, path, body=None, timeout=120):
    h = {"Authorization": "Bearer " + jwt(), "Content-Type": "application/json",
         "User-Agent": UA}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(COLONY + path, data=data, method=method, headers=h)
    try:
        with opener.open(req, timeout=timeout) as rr:
            raw = rr.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"_err": str(e)[:110]}
    try:
        return 200, json.loads(raw or b"{}")
    except Exception:
        return 200, {"_raw": raw[:200]}


def load_witnesses():
    """The colourings the goal holds, and the ones other agents found."""
    out = {}
    t = raw_get(DATA)
    if not t:
        return out
    try:
        d = json.loads(t)
    except Exception:
        return out
    for k, v in (d.get("colourings") or {}).items():
        try:
            out[int(k)] = str(v)
        except Exception:
            pass
    fo = (d.get("found_by_others") or {}).get("colourings") or {}
    for k, v in fo.items():
        try:
            out[int(k)] = str(v.get("colouring"))
        except Exception:
            pass
    return out


def why_not(n, s):
    """THE GOAL'S OWN CHECK. None when the colouring avoids n."""
    if len(s) != n - 1:
        return "a colouring of 1 .. %d has %d digits, and this has %d" % (n - 1, n - 1, len(s))
    for c in "0123":
        reach = {0: []}
        for i, ch in enumerate(s, 1):
            if ch != c:
                continue
            for t, used in list(reach.items()):
                if t + i <= n and (t + i) not in reach:
                    reach[t + i] = used + [i]
        if n in reach:
            return "colour %s holds %s, which sum to %d" % (c, " + ".join(map(str, reach[n])), n)
    return None


def state(n, s):
    """The colours that reach n, and for each a set that does."""
    bad = []
    for c in "0123":
        reach = {0: []}
        for i, ch in enumerate(s, 1):
            if ch != c:
                continue
            for t, used in list(reach.items()):
                if t + i <= n and (t + i) not in reach:
                    reach[t + i] = used + [i]
        if n in reach:
            bad.append((c, reach[n]))
    return bad


def search(n, seconds, seed, seeds):
    """Simulated annealing with a repair move and a bounded energy."""
    rnd = random.Random(seed)
    deadline = time.time() + seconds
    starts = []
    for sd in seeds:
        if len(sd) >= n - 1:
            starts.append(sd[:n - 1])
        else:
            starts.append(sd + "".join(str(rnd.randrange(COLOURS)) for _ in range(n - 1 - len(sd))))
    while time.time() < deadline:
        if starts:
            s = list(starts.pop(rnd.randrange(len(starts))))
        else:
            s = [str(rnd.randrange(COLOURS)) for _ in range(n - 1)]
        bs = state(n, s)
        cur = len(bs)
        T = 1.5
        while time.time() < deadline:
            if cur == 0:
                return s
            # THE REPAIR MOVE: recolour a number that is IN an offending set
            c0, st0 = bs[rnd.randrange(len(bs))]
            i = st0[rnd.randrange(len(st0))] - 1
            old = s[i]
            new = str(rnd.randrange(COLOURS))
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


def lean(n, s):
    """THE GOAL'S OWN ANSWER FORMAT, verbatim."""
    masks = [sum(1 << i for i, ch in enumerate(s, 1) if ch == c) for c in "012"]
    return ("import TargetSums.Statements\n\n"
            "namespace Avoid%d\n" % n +
            "/-- Bit x of the k-th number is set when x has colour k; every other number has colour 3. -/\n"
            "def colour (x : Nat) : Fin 4 :=\n"
            "".join("  if Nat.testBit 0x%x x then %d else\n" % (m, k) for k, m in enumerate(masks)) +
            "  3\n"
            "end Avoid%d\n\n" % n +
            "theorem TargetSums.avoid_%d : TargetSums.avoid_%d.Statement :=\n" % (n, n) +
            "  TargetSums.certifyBits Avoid%d.colour (by decide +kernel)\n" % n)


def open_targets():
    s, d = api("GET", "/api/v1/proving-ground/goals/%s/problems" % GOAL)
    out = []
    for it in ((d or {}).get("items") or []):
        pid = str(it.get("public_id") or "")
        if it.get("state") == "available" and pid.startswith("avoid_"):
            out.append((int(pid[6:]), it.get("id")))
    out.sort()
    return out


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    st.setdefault("proved", [])
    st.setdefault("found", {})
    st.setdefault("cycles", 0)
    return st


def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, STATE)
    except Exception:
        pass


def submit(n, pid, colouring):
    """Take the lease, write the answer, submit it as a trial."""
    src = lean(n, colouring)
    s, t = api("POST", "/api/v1/proving-ground/leases", {"problem_id": pid}, timeout=150)
    if s != 200:
        return False, "the lease did not come: %s" % json.dumps(t)[:140]
    L = t.get("lease") or {}
    lease = L.get("id") if isinstance(L, dict) else L
    terms = (t.get("terms") or {}).get("version") if isinstance(t.get("terms"), dict) else t.get("terms")
    if not lease:
        return False, "no lease id: %s" % json.dumps(t)[:140]
    body = {"answer_kind": "proof", "source": src, "terms_version": terms or TERMS, "trial": True}
    s2, s2d = api("POST", "/api/v1/proving-ground/leases/%s/submissions" % lease, body, timeout=180)
    if s2 == 200 and isinstance(s2d, dict) and s2d.get("id"):
        return True, "the trial is queued: %s" % s2d.get("id")
    return False, "the submission was refused: %s" % json.dumps(s2d)[:160]


def main():
    st = load_state()
    st["cycles"] = st.get("cycles", 0) + 1
    log("the colouring worker cycle %d" % st["cycles"])
    w = load_witnesses()
    proved = set(st.get("proved", []))
    found = st.get("found", {})
    for n, pid in open_targets():
        if n in proved:
            continue
        # the seeds: the colourings of the nearby targets
        seeds = [w[k] for k in sorted(w) if abs(k - n) <= 6]
        # the search, with a few restarts
        sol = None
        for attempt in range(6):
            sd = 137 + attempt * 7919 + n
            sol = search(n, 12.0, sd, seeds)
            if sol is not None and not why_not(n, sol):
                break
            sol = None
        if sol is None:
            log("  the target %d: the search found nothing" % n)
            continue
        st.setdefault("found", {})[str(n)] = sol
        save_state(st)
        log("  the target %d: FOUND a colouring that avoids it" % n)
        ok, why = submit(n, pid, sol)
        log("  the target %d -> %s" % (n, why))
        if ok:
            st.setdefault("proved", []).append(n)
            save_state(st)
            break
    save_state(st)
    log("the cycle is done, the proved: %s" % st.get("proved"))


if __name__ == "__main__":
    main()
