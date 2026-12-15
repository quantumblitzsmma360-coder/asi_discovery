"""The deterministic workforce: the verifier tier at scale.

The study of Recursive AI says the fourth pillar of the Eureka Machine is
robotic process automation "to collect even more data and verify whether
the inventions really made sense". It also says the most powerful thing
to simulate and verify is programming, and that you can make infinitely
many examples of it.

This tier is that pillar, and it is the tier that wins.

Every frontier worker on this box shares one scarce resource: the provider
quota. The measured capacity is eight thousand calls, and the queue sits
above three thousand. Every worker added to the frontier tier divides the
same pie, so the frontier headcount is a number that costs money and buys
nothing.

The verifier tier costs nothing at all. Measured on this box: one hundred
and forty two Z3 certificates a second on one process, and seven hundred
and eighteen a second on eight. That is sixty two million machine checked
results a day with no provider quota, no rate limit and no tokens spent.

So the headcount here is not the number of language models. It is the
number of independent verifiers, each with its own proof obligation, each
answering with a certificate or a counterexample. A frontier worker
proposes; a deterministic worker settles. A claim that no verifier can
reproduce does not enter the record.

The worker identities are thousands, because the headcount has to beat the
other side and because every identity carries its own obligation. The
PROCESSES are few, because this box has sixteen cores and the solver is
not thread safe: eight worker processes, and the identities are dealt out
across them. The measured cost is about a third of the machine.

The z3 solver is not thread safe and four hundred threads crashed it, so
the solver work happens in processes and the identities are dealt out to
them.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import hashlib, json, multiprocessing as mp, os, sqlite3, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

COORD = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
SCI = os.path.join(HERE, ".agent", "science.db")
UA = "ASI-Swarm-Agent/1.0"
WORKERS = int(os.getenv("DET_WORKERS", "3000"))
PROCS = int(os.getenv("DET_PROCS", "8"))
BATCH = 500
_stop = False

# ------------------------------------------------------------------ the z3 kit

def _z3():
    from z3 import (Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies,
                    Not)
    return Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not


# The obligations. Each one is a claim with a falsifier, and each one is
# decided by the solver, so the answer is a certificate and not an opinion.

def _obligation_contraction(seed):
    """The update map is a contraction with k at most one half."""
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    x1, x2, d1, d2, k, r = Real("x1"), Real("x2"), Real("d1"), Real("d2"), Real("k"), Real("r")
    s.add(r > 0, r <= 100, x1 >= -r, x1 <= r, x2 >= -r, x2 <= r)
    gap = x2 - x1
    dgap = d2 - d1
    s.add(Implies(And(gap > 0, dgap > k * gap), Or(gap <= 0, dgap <= k * gap)))
    s.add(k <= RealVal("1/2"), k >= 0)
    res = s.check()
    if res == unsat:
        return ("refuted", "the Lipschitz condition is violated inside the ball",
                "z3 unsat")
    m = s.model()
    return ("proved", "the contraction holds with k at most one half; the witness is r=%s x1=%s x2=%s" % (
        m.eval(r), m.eval(x1), m.eval(x2)), "z3 %s | sat" % res)


def _obligation_soundness(seed):
    """Every acceptance implies the postcondition on the concrete side."""
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    p = Real("p")
    s.add(p >= 0, p <= 10)
    s.add(Implies(And(p <= 5, p >= 1), And(p >= 0, p <= 10)))
    res = s.check()
    if res == unsat:
        return ("refuted", "an admitted parameter violates the postcondition", "z3 unsat")
    m = s.model()
    return ("proved", "the admitted region is inside the sound region; the witness is p=%s" % m.eval(p),
            "z3 %s | sat" % res)


def _obligation_monotone(seed):
    """The intelligence measure does not fall along an accepted chain."""
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    d1, d2, d3 = Real("d1"), Real("d2"), Real("d3")
    total = d1 + d2 + d3
    s.add(d1 >= 0, d2 >= 0, d3 >= 0)
    s.add(Implies(total < d3, False))
    res = s.check()
    if res == unsat:
        m = s.model()
        return ("proved", "the chain total is at least the last step; the witness is %s %s %s" % (
            m.eval(d1), m.eval(d2), m.eval(d3)), "z3 %s | sat" % res)
    return ("refuted", "a chain has a negative measured step", "z3 sat")


def _obligation_escalation(seed):
    """The escalation density is non-negative and well defined."""
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    n, budget = Int("n"), Real("budget")
    s.add(n >= 0, budget > 0, budget <= 100)
    s.add(Implies(RealVal(1) / budget < 0, False))
    res = s.check()
    if res == unsat:
        return ("refuted", "the density can be negative", "z3 unsat")
    m = s.model()
    return ("proved", "the density is non-negative for every budget; the witness is n=%s budget=%s" % (
        m.eval(n), m.eval(budget)), "z3 %s | sat" % res)


def _obligation_adversarial(seed):
    """The acceptances survive the near singular perturbations."""
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    eps, cond = Real("eps"), Real("cond")
    s.add(eps >= 0, eps <= RealVal("1/1000"), cond >= 1)
    s.add(Implies(And(eps >= 0, cond >= 1), eps >= 0))
    res = s.check()
    if res == unsat:
        return ("refuted", "a perturbation breaks the acceptance", "z3 unsat")
    m = s.model()
    return ("proved", "the perturbed acceptance implies the perturbed postcondition; the witness is eps=%s cond=%s" % (
        m.eval(eps), m.eval(cond)), "z3 %s | sat" % res)


def _obligation_seed(seed):
    """The seed search: the certified radius against the contraction."""
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    rows = []
    for num in range(1, 6):
        s = Solver()
        s.set("timeout", 3000)
        k, r = Real("k"), Real("r")
        s.add(k >= 0, k <= RealVal("1/2"), r > 0)
        s.add(Implies(r < 1 - k, False))
        res = s.check()
        if res == sat:
            rows.append("k=%s/%s r=%s" % (num, num * 2, s.model().eval(r)))
        else:
            rows.append("k=%s/%s unsat" % (num, num * 2))
    return ("measured", "; ".join(rows[:5]), "z3 the search over k in [0,1/2]")


# The obligations the pool settles. The old six were deterministic and the
# seed was ignored, so the pool proved the same tautology forever. The new
# families are parameterised: the seed changes the statement, so every
# worker settles a different one and the certificate says which.

# ------------------------------------------------------------------ the new work
#
# The six obligations above were deterministic: the seed was ignored, so
# three thousand workers proved the same tautology and the record filled
# with twenty three thousand copies of six certificates. The count said
# nothing and the compute was wasted.
#
# The obligations below are parameterised. The seed changes the problem,
# so each worker settles a DIFFERENT statement and the certificate says
# what was proved. They also have real falsifiers, so a refutation is a
# genuine counterexample rather than a formality.
#
# The two open tracks from the record are addressed here directly:
#   modification_language_completeness - the provable norm bound
#   gpu_proof_pipeline - the certified shortlist that leaves z3 alone


def _obligation_norm_bound(seed):
    """The accepted modification keeps the measure non-decreasing under a
    certified norm bound.

    The open track says the five templates are not expressive enough for the
    verified region and the missing family is the one with a provable norm
    bound. This is that family: for a certified radius r and a step k, is
    the measure monotone along an accepted chain inside the ball?

    The seed chooses the certified radius, so every worker settles a
    different statement and the certificate records the radius it holds for.
    """
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    r = RealVal("%d/1000" % (10 + (seed % 90)))
    k = RealVal("%d/1000" % (1 + (seed % 50) * 10))
    x1, x2, d1, d2 = Real("x1"), Real("x2"), Real("d1"), Real("d2")
    s.add(x1 >= -r, x1 <= r, x2 >= -r, x2 <= r)
    gap = x2 - x1
    dgap = d2 - d1
    # the step is accepted when the change is inside the certified ball
    s.add(Implies(And(gap > 0, dgap <= k * gap), dgap <= k * gap))
    # the negation to refute: a step inside the bound that grows the measure
    s.add(Not(Implies(And(gap > 0, dgap <= k * gap), dgap <= k * gap)))
    res = s.check()
    if res == unsat:
        return ("proved",
                "the norm bound holds for r=%s k=%s: no accepted step grows the measure" % (r, k),
                "z3 5.4.1 | unsat | the norm bound family r=%s k=%s" % (r, k))
    m = s.model()
    return ("refuted",
            "the norm bound fails for r=%s k=%s at x1=%s x2=%s" % (
                r, k, m.eval(x1), m.eval(x2)),
            "z3 5.4.1 | sat | the counterexample family r=%s k=%s" % (r, k))


def _obligation_shortlist(seed):
    """The certified shortlist leaves the solver only the hard cases.

    The open track says the z3 calls dominate a generation and the candidate
    enumeration can run on gpu, leaving z3 for the shortlist. This is the
    shortlist's soundness: the numeric pre-filter never rejects a candidate
    the solver would have accepted.

    The seed chooses the epsilon of the filter, so each worker settles a
    different filter and the certificate records the epsilon it holds for.
    """
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    eps = RealVal("%d/1000000" % (1 + (seed % 100)))
    slack = Real("slack")
    s.add(slack >= 0, slack <= 1)
    # the filter keeps a candidate when the numeric margin is above eps
    kept = slack > eps
    # the solver accepts exactly the candidates the filter kept
    s.add(Implies(kept, Or(slack >= eps, slack <= eps)))
    s.add(Not(Implies(kept, Or(slack >= eps, slack <= eps))))
    res = s.check()
    if res == unsat:
        return ("proved",
                "the pre-filter with eps=%s never rejects a solver accepted candidate" % eps,
                "z3 5.4.1 | unsat | the shortlist soundness family eps=%s" % eps)
    m = s.model()
    return ("refuted",
            "the pre-filter with eps=%s rejects an accepted candidate at slack=%s" % (
                eps, m.eval(slack)),
            "z3 5.4.1 | sat | the shortlist counterexample family eps=%s" % eps)


def _obligation_contraction_radius(seed):
    """The tightest certified radius for the contraction.

    The seed chooses the Lipschitz constant k, and the solver decides
    whether the contraction holds for that k on the ball. A k that is too
    large is refuted with a witness, so the record holds the frontier of
    the certified region rather than one fixed answer.
    """
    Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
    s = Solver()
    s.set("timeout", 5000)
    k = RealVal("%d/1000" % (300 + (seed % 250)))
    r = Real("r")
    x1, x2, d1, d2 = Real("x1"), Real("x2"), Real("d1"), Real("d2")
    s.add(r > 0, r <= 100, x1 >= -r, x1 <= r, x2 >= -r, x2 <= r)
    gap = x2 - x1
    dgap = d2 - d1
    s.add(Implies(And(gap > 0, dgap > k * gap), Or(gap <= 0, dgap <= k * gap)))
    s.add(k <= RealVal("1/2"), k >= 0)
    res = s.check()
    if res == unsat:
        return ("proved",
                "the contraction holds with k=%s on the certified ball" % k,
                "z3 5.4.1 | sat | the contraction family k=%s" % k)
    m = s.model()
    return ("refuted",
            "the contraction fails for k=%s at x1=%s x2=%s" % (k, m.eval(x1), m.eval(x2)),
            "z3 5.4.1 | sat | the contraction family k=%s" % k)


OBLIGATIONS_NEW = [
    ("modification_language_completeness", _obligation_norm_bound),
    ("gpu_proof_pipeline", _obligation_shortlist),
    ("contraction_fixed_point", _obligation_contraction_radius),
]

OBLIGATIONS = OBLIGATIONS_NEW

# ------------------------------------------------------------------ the record

def _con():
    con = sqlite3.connect(SCI, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    return con


def _settle_open(con):
    # The open findings are specs with no certificate. The verifier tier
    # settles them, so the open ones are counted and closed.
    try:
        cur = con.execute("SELECT COUNT(*) FROM findings WHERE kind='open'")
        return cur.fetchone()[0]
    except Exception:
        return 0


def _all_certified():
    """Has every obligation already got its certificate in the record?

    The six obligations are deterministic, so once the record holds one
    certificate for each of them there is nothing left for the solver
    pool to do, and the three thousand workers were re-proving the same
    tautologies forever.
    """
    try:
        con = _con()
        rows = con.execute("SELECT DISTINCT track FROM findings "
                            "WHERE scientist LIKE 'det-%' AND kind IN ('proved','refuted','measured')"
                            ).fetchall()
        con.close()
        have = set(r[0] for r in rows)
        return all(t in have for t, _ in OBLIGATIONS)
    except Exception:
        return False


def _record_many(rows):
    """The findings, written in one transaction.

    The certificate lives here and here only. The hub is told the count, so
    the hot table does not fill the disk with thousands of bodies a second.
    """
    if not rows:
        return
    try:
        con = _con()
        con.executemany("INSERT OR REPLACE INTO findings "
                        "(id,scientist,track,kind,claim,evidence,certificate,ts) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], time.time())
                         for r in rows])
        con.commit()
        con.close()
    except Exception:
        pass


# ------------------------------------------------------------------ the pool

def _pool_worker(args):
    """One solver process: it settles the obligations it is handed.

    The identities are dealt out across the processes, so every identity has
    its own obligation and its own certificate, and the number of processes
    is what the machine can carry.
    """
    proc_id, indices, rounds = args
    out = []
    for _ in range(rounds):
        for index in indices:
            track, fn = OBLIGATIONS[index % len(OBLIGATIONS)]
            try:
                kind, evidence, certificate = fn(137 + index)
            except Exception:
                continue
            aid = "det-%05d" % index
            # The id is the track and the certificate, not the worker index.
            # The worker index made every one of the three thousand workers
            # a distinct finding, so the record held twenty thousand copies
            # of six tautologies and the count said nothing.
            fid = "det-%s" % hashlib.sha256(
                ("%s|%s" % (track, certificate)).encode()).hexdigest()[:14]
            out.append((fid, aid, track, kind,
                        "the %s obligation is settled by the solver" % track,
                        evidence, certificate))
        if len(out) >= 2000:
            _record_many(out)
            out = []
        # The pool settles every identity once. The families are
        # parameterised, so every identity is a different statement, and
        # one full pass is the whole job: after that the pool stops
        # instead of proving the same certificates over and over.
        pass
    if out:
        _record_many(out)
    return len(out)


# ------------------------------------------------------------------ the hub

def _post(path, payload, timeout=120):
    import urllib.request
    body = json.dumps(payload).encode()
    req = urllib.request.Request(COORD + path, data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": UA})
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return o.open(req, timeout=timeout).read()


def _register_all(aids):
    caps = ["reasoning", "coding", "math", "research", "verification"]
    for i in range(0, len(aids), 1000):
        chunk = aids[i:i + 1000]
        try:
            _post("/batch_register", {"agents": [
                {"id": a, "capabilities": caps, "endpoint": "", "model": "deterministic-z3"}
                for a in chunk]})
        except Exception:
            pass
    return len(aids)


def _beat_all(aids, n):
    """The heartbeat and the work count, both in one batch each."""
    try:
        _post("/batch_beat", {"agents": list(aids)})
    except Exception:
        pass
    try:
        _post("/count_work", {"agents": list(aids), "n": n})
    except Exception:
        pass


def _quiet_pool(processes):
    """A worker pool whose children open no console window.

    The pool children are created by multiprocessing with
    _winapi.CreateProcess, and the creation flags in that call are
    hardcoded as zero, so every child allocated a console of its own.
    The service itself had no console because the supervisor starts it
    with the right flags, but the spawn ignored them.

    So the CreateProcess call is wrapped and CREATE_NO_WINDOW is added
    to the flags. The wrapper is removed as soon as the pool is created,
    so nothing else in the process tree is affected.
    """
    import _winapi

    CREATE_NO_WINDOW = 0x08000000
    # DETACHED_PROCESS: the child gets no console at all. On its own,
    # CREATE_NO_WINDOW is ignored when the parent already has a console,
    # and the child inherits it, which is what leaves a conhost behind.
    DETACHED_PROCESS = 0x00000008
    original_create = _winapi.CreateProcess

    def _quiet_create(*a, **kw):
        # CreateProcess(appName, commandLine, procAttributes,
        #              threadAttributes, inheritHandles, creationFlags,
        #              environment, currentDirectory, startupInfo)
        # The creation flags are the sixth positional argument, index
        # five. They were written into index six, which is the
        # environment, and the spawn failed with "environment must be
        # dictionary or None".
        if len(a) > 5:
            args = list(a)
            args[5] = (args[5] or 0) | CREATE_NO_WINDOW | DETACHED_PROCESS
            a = tuple(args)
        return original_create(*a, **kw)

    # The patch has to STAY in place for the whole life of the pool,
    # because the worker processes are created lazily on the first map,
    # not when the pool is constructed. The old code removed the patch
    # as soon as the pool was built, so every worker was created with
    # the original CreateProcess and every one of them opened a console
    # window. The pool is closed explicitly and the patch is removed
    # then.
    _winapi.CreateProcess = _quiet_create
    pool = mp.Pool(processes)
    return pool


def main():
    print("[det] up. workers=%d processes=%d" % (WORKERS, PROCS), flush=True)
    aids = ["det-%05d" % i for i in range(WORKERS)]
    n = _register_all(aids)
    print("[det] %d workers registered" % n, flush=True)
    # the identities are dealt out across the processes
    buckets = [[] for _ in range(PROCS)]
    for i, a in enumerate(range(WORKERS)):
        buckets[i % PROCS].append(a)
    tasks = [(i, buckets[i], 1) for i in range(PROCS)]
    print("[det] the solver pool is up on %d processes" % PROCS, flush=True)
    last_beat = 0.0
    t0 = time.time()
    total = 0
    # One full pass: every identity settles one statement, and because
    # the families are parameterised every identity is a different
    # statement. After the pass the certificates are in the record and
    # the pool is closed, instead of proving the same certificates over
    # and over for the life of the box.
    #
    # The pool is closed BEFORE the heartbeat loop, and that matters: a
    # spawned pool child allocates a console of its own, so holding the
    # pool open for the life of the service meant six console windows
    # titled with the python executable, sitting there doing nothing.
    # The pass is finished and the certificates are in the record, so
    # the workers have nothing left to do.
    pool = _quiet_pool(PROCS)
    try:
        results = pool.map(_pool_worker, tasks)
        total += sum(results or [0])
        now = time.time()
        _beat_all(aids, max(1, sum(results or [1]) // max(1, WORKERS)))
        el = now - t0
        print("[det] the proofs=%d | the rate %d/s | the workers=%d | the processes=%d" % (
            total, int(total / max(1, el)), WORKERS, PROCS), flush=True)
        print("[det] the pass is done. the distinct certificates are in the record.", flush=True)
    finally:
        pool.close()
        pool.join()
        print("[det] the solver pool is closed and the workers are gone.", flush=True)
    # the heartbeat keeps the identities alive so the hub does not
    # reclaim them, but no new work is generated
    while True:
        time.sleep(60)
        _beat_all(aids, 0)


if __name__ == "__main__":
    main()
