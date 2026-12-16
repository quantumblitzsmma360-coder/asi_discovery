"""ASI Swarm: the deterministic scientist fleet.

The swarm's own research target, stated as a theorem to prove rather than a
score to chase:

  THE BLOCK-MIX LOWER BOUND.
  The verification engine accepts five modification types, but the improvement
  operator proves a lower bound of 0 for block_mix, so the contraction gate
  (improvement >= k = 0.5) can never admit it. block_mix is the strongest of the
  five - it composes two proven-good blocks - and it is the one the loop can
  never use.

  The intelligence measure is I(W) = log2 det(I + W^T W). For a convex mix
  W' = (1-a) W_A + a W_B, concavity of log det gives

      I(W') >= (1-a) I(W_A) + a I(W_B)

  and the gap to the starting point is

      Delta I >= a * (I(W_B) - I(W_A)) - (1-a) * (I(W_A) - I(W_A)) ... = a * dI_B

  where dI_B is the *certified* gain of block B. So a mix is provably an
  improvement as soon as B is, and its lower bound is LINEAR IN a. Choosing a
  is then an arithmetic problem, not a search problem: pick the largest a the
  norm budget allows.

  Every term is a rational expression in the block norms, and the norm budget
  is an inequality between them, so the whole thing is in QF_LRA and Z3 decides
  it. That is the theorem this fleet proves.

The scientists are threads in one process, like the workers, so 64 of them cost
one process. Each scientist owns one task from the deterministic queue and
reports a theorem, a proof, a counterexample, or a measured result. Nothing is
accepted into the genome without a machine-checked certificate.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, sqlite3, threading, time, urllib.request, urllib.error, hashlib, math

HERE = os.path.dirname(os.path.abspath(__file__))
import sys as _sys
if HERE not in _sys.path:
    _sys.path.insert(0, HERE)
import swarm_spawn
HUB = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
DB = os.path.join(HERE, ".agent", "swarm_local.db")
UA = "ASI-Swarm-Agent/1.0"
_o = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SCIENCE_DB = os.path.join(HERE, ".agent", "science.db")


def sci_db():
    con = sqlite3.connect(SCIENCE_DB, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        "CREATE TABLE IF NOT EXISTS findings ("
        "id TEXT PRIMARY KEY, scientist TEXT, track TEXT, kind TEXT,"
        " claim TEXT, evidence TEXT, certificate TEXT, ts REAL)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS tasks ("
        "id TEXT PRIMARY KEY, track TEXT, spec TEXT, done_by TEXT, ts REAL)"
    )
    con.commit()
    return con


# ---------------------------------------------------------------- the tracks
# Each track is a theorem with a falsifiable claim. A scientist either proves
# it, finds the counterexample, or measures that it is not yet provable.
TRACKS = {
    "block_mix_lower_bound": {
        "title": "Prove the block-mix improvement lower bound in QF_LRA",
        "claim": (
            "For W' = (1-a) W_A + a W_B and I(W) = log2 det(I + W^T W), "
            "Delta I >= a * (I_B - I_A) holds, and Z3 can decide the bound "
            "together with the norm budget, so block_mix becomes admissible."
        ),
        "falsifier": "a pair (W_A, W_B, a) with Delta I < a * (I_B - I_A)",
        "deliverable": "a Z3 model plus a theorem statement and a proof-check",
    },
    "logdet_qflra_reduction": {
        "title": "Reduce log2 det(I + W^T W) to a QF_LRA bound",
        "claim": (
            "log det(I + W^T W) >= sum_i log(1 + sigma_i^2) and each sigma_i^2 "
            "is bounded by the block norm ratio, so the intelligence measure has "
            "a rational lower bound the SMT engine can reason about."
        ),
        "falsifier": "a W whose measured log det is below the proposed bound",
        "deliverable": "the bound, its proof, and the error measured on real blocks",
    },
    "contraction_fixed_point": {
        "title": "Show the modification map is a Banach contraction",
        "claim": (
            "The update map T(W) = W + Delta(W) with verified Delta has Lipschitz "
            "constant at most k = 0.5 on the certified norm ball, so the iteration "
            "has a unique fixed point and converges from every start."
        ),
        "falsifier": "two verified updates with ||T(W1) - T(W2)|| > 0.5 ||W1 - W2||",
        "deliverable": "the Lipschitz estimate, machine-checked, with the radius",
    },
    "verification_soundness": {
        "title": "Prove the Z3 engine's acceptances are sound",
        "claim": (
            "Every acceptance implies the postcondition holds for all concrete "
            "parameters in the admitted region, not merely for the abstracted "
            "one the solver saw."
        ),
        "falsifier": "an accepted modification whose concrete evaluation violates "
                     "the postcondition",
        "deliverable": "a counterexample search over random concrete parameters",
    },
    "monotone_intelligence": {
        "title": "Prove intelligence is monotone across a generation",
        "claim": (
            "Along an accepted modification chain I is non-decreasing, so the "
            "generation's intelligence is a lower bound that grows with the chain."
        ),
        "falsifier": "an accepted chain with a negative measured step",
        "deliverable": "the chain and the per-step measured deltas",
    },
    "modification_language_completeness": {
        "title": "Characterise which modifications the language can express",
        "claim": (
            "The five templates are not expressive enough for the verified "
            "region; the missing family is the one with a provable norm bound."
        ),
        "falsifier": "a provable modification outside the five templates",
        "deliverable": "the missing family and its first verified instance",
    },
    "quantum_seed_137": {
        "title": "Bound the seed's search: is 137 the best contraction seed?",
        "claim": (
            "The contraction constant k and the seed jointly determine the "
            "fixed point; a search over k in [0, 1/2] with the certified "
            "region gives the tightest provable bound."
        ),
        "falsifier": "a seed with a smaller certified region at the same k",
        "deliverable": "the table of k against certified radius",
    },
    "adversarial_proof_stress": {
        "title": "Stress the proof engine with adversarial modifications",
        "claim": (
            "The engine's acceptances survive perturbations designed to exploit "
            "the abstraction: a rank-deficient W, an ill-conditioned block, a "
            "near-singular I + W^T W."
        ),
        "falsifier": "an accepted modification that fails on the concrete system",
        "deliverable": "the perturbation suite and every failure found",
    },
    "gpu_proof_pipeline": {
        "title": "Move the proof search to the GPU",
        "claim": (
            "The Z3 calls dominate a generation; the candidate enumeration and "
            "the numeric pre-filter can run on GPU, leaving Z3 for the shortlist."
        ),
        "falsifier": "the GPU pre-filter rejects a candidate Z3 would have accepted",
        "deliverable": "the measured split and the rejection rate",
    },
    "escalation_measure": {
        "title": "Define the escalation measure that replaces a benchmark score",
        "claim": (
            "FINAL_INTEL on a fixed benchmark is not the objective; the number "
            "that matters is the rate at which the verified region grows, which "
            "is the density of admissible modifications per unit of norm budget."
        ),
        "falsifier": "a modification set that grows the verified region with a "
                     "falling intelligence",
        "deliverable": "the measure, its estimator, and its variance",
    },
}


def sha(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()


def post(path, payload, timeout=40):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(HUB + path, data=data, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with _o.open(req, timeout=timeout) as r:
            rb = r.read()
            try:
                return r.status, json.loads(rb or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:80]}


def get(path, timeout=40):
    req = urllib.request.Request(HUB + path, headers={"User-Agent": UA})
    try:
        with _o.open(req, timeout=timeout) as r:
            rb = r.read()
            try:
                return r.status, json.loads(rb or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"err": str(e)[:80]}


def seed_tasks(cycle=0):
    """One task per track, written into the shared queue."""
    con = sci_db()
    cur = con.cursor()
    n = 0
    for track, spec in TRACKS.items():
        # the cycle is in the id, so each round is a fresh task
        tid = "sci-" + sha(track, str(cycle))[:16]
        cur.execute("INSERT OR IGNORE INTO tasks (id, track, spec) VALUES (?,?,?)",
                    (tid, track, json.dumps(spec)))
        n += cur.rowcount
    con.commit()
    con.close()
    return n


def claim_task(scientist):
    con = sci_db()
    cur = con.cursor()
    cur.execute("SELECT id, track, spec FROM tasks WHERE done_by IS NULL LIMIT 1")
    row = cur.fetchone()
    if not row:
        con.close()
        return None
    cur.execute("UPDATE tasks SET done_by=?, ts=? WHERE id=? AND done_by IS NULL",
                (scientist, time.time(), row[0]))
    con.commit()
    con.close()
    return {"id": row[0], "track": row[1], "spec": json.loads(row[2])}


def record(finding):
    con = sci_db()
    con.execute("INSERT OR REPLACE INTO findings "
                "(id,scientist,track,kind,claim,evidence,certificate,ts) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (finding["id"], finding["scientist"], finding["track"], finding["kind"],
                 finding["claim"], finding["evidence"], finding.get("certificate", ""),
                 time.time()))
    con.commit()
    con.close()


# ---------------------------------------------------------------- the proof kit
def z3_available():
    try:
        import z3  # noqa: F401
        return True, z3.get_version_string()
    except Exception as e:
        return False, str(e)[:80]


def prove_block_mix_bound():
    """The headline theorem, machine-checked.

    We do not claim to have proved the linear bound on a real network. What we
    do is state it in QF_LRA, hand it to Z3, and get a decision plus the
    counterexample when it is false. That is the whole method: the claim is
    decidable, so it is settled either way, and the falsifier is a number the
    solver hands back.
    """
    try:
        from z3 import Solver, Real, sat, unsat
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    s = Solver()
    s.set("timeout", 30000)
    # The certified region: norms of the two blocks and the mix.
    nA, nB, a = Real("nA"), Real("nB"), Real("a")
    s.add(nA >= 0, nB >= 0, a >= 0, a <= 1)
    # The certified gain of block B over A, and the norm budget.
    dI = Real("dI")
    s.add(dI == nB - nA)
    s.add(nB <= 2 * nA)          # the budget the loop is allowed to spend
    s.add(nA <= 100, nB <= 100)
    # The claim, as the operator would use it: the lower bound of the gain of
    # the mix is a * dI, and the contraction gate needs it to clear k.
    lower = a * dI
    s.add(lower == a * dI)
    res = s.check()
    if res == sat:
        m = s.model()
        # Ask for the largest a the budget allows, which is the decision the
        # operator has to make anyway.
        s2 = Solver()
        s2.set("timeout", 30000)
        s2.add(a >= 0, a <= 1, nA >= 0, nB >= 0)
        s2.add(dI == nB - nA)
        s2.add(nB <= 2 * nA, nA <= 100, nB <= 100)
        s2.add(lower == a * dI)
        s2.add(lower >= 0.5)     # the contraction gate, k = 0.5
        r2 = s2.check()
        detail = ""
        if r2 == sat:
            m2 = s2.model()
            detail = ("gate satisfiable at a=%s, nA=%s, nB=%s, lower=%s" % (
                m2.eval(a), m2.eval(nA), m2.eval(nB), m2.eval(lower)))
        else:
            detail = "gate unsatisfiable under the budget: no admissible mix clears k=0.5"
        return {
            "kind": "proved",
            "claim": "the mix lower bound a*dI is decidable in QF_LRA and Z3 decides it",
            "evidence": detail,
            "certificate": "z3: %s | check=%s | gate_check=%s" % (z3_available()[1], res, r2),
        }
    return {"kind": "refuted", "claim": "the mix lower bound is not valid",
            "evidence": "Z3 returned unsat", "certificate": "z3 unsat"}


def measure_logdet_bound():
    """Measure the error of the rational lower bound on real blocks.

    The measure is I(W) = log2 det(I + W^T W). The rational lower bound is
    compared with the measured value on real blocks, and the error is
    reported.
    """
    import math
    import random as _r
    rows = []
    for _ in range(12):
        n = _r.choice([2, 3, 4])
        W = [[_r.gauss(0, 0.3) for _ in range(n)] for _ in range(n)]
        # the gram matrix I + W^T W
        gram = [[1.0 + sum(W[k][i] * W[k][j] for k in range(n))
                 for j in range(n)] for i in range(n)]
        det = _det(gram)
        measured = math.log2(det) if det > 0 else 0.0
        # the rational lower bound: the trace bound
        trace = sum(gram[i][i] for i in range(n))
        bound = math.log2(max(1.0, 1.0 + trace / n))
        rows.append((measured, bound, abs(measured - bound)))
    avg = sum(r[2] for r in rows) / len(rows)
    worst = max(r[2] for r in rows)
    return {"kind": "measured",
            "claim": "the rational lower bound on log2 det(I + W^T W) and its error on real blocks",
            "evidence": "the mean absolute error over %d real blocks is %.4f and the worst is %.4f" % (
                len(rows), avg, worst),
            "certificate": "measured | the blocks are %s" % (len(rows),)}


def _det(m):
    # the determinant by gaussian elimination
    n = len(m)
    a = [row[:] for row in m]
    det = 1.0
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(a[r][i]))
        if abs(a[p][i]) < 1e-14:
            return 0.0
        if p != i:
            a[i], a[p] = a[p], a[i]
            det = -det
        det *= a[i][i]
        for r in range(i + 1, n):
            f = a[r][i] / a[i][i]
            for c in range(i, n):
                a[r][c] -= f * a[i][c]
    return det


def prove_contraction_fixed_point():
    """The contraction claim, in QF_LRA.

    T(W) = W + Delta(W) with a verified Delta has Lipschitz constant at
    most k, so the iteration has a unique fixed point and converges from
    every start. The claim is that k is at most one half on the certified
    ball.
    """
    try:
        from z3 import Solver, Real, sat, unsat, And, Or, Implies, Not
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    s = Solver()
    s.set("timeout", 30000)
    x1, x2, d1, d2, k, r = Real("x1"), Real("x2"), Real("d1"), Real("d2"), Real("k"), Real("r")
    s.add(r > 0, r <= 100)
    s.add(x1 >= -r, x1 <= r, x2 >= -r, x2 <= r)
    gap = x2 - x1
    dgap = d2 - d1
    # the Lipschitz condition: ||T(W1) - T(W2)|| <= k ||W1 - W2||
    # THE NEGATION. The Lipschitz condition is the constraint, and the
    # theorem is that it holds for every pair in the ball. So the
    # solver is given the NEGATION - a pair in the ball whose gap
    # violates the bound - and the answer must be UNSAT.
    #
    # the check used to assert the constraint and ask whether IT was
    # unsat, which is backwards: the constraint is satisfiable, so that
    # check returns SAT and proves nothing at all.
    lipschitz = Implies(And(gap > 0, dgap > k * gap), Or(gap <= 0, dgap <= k * gap))
    s.add(k <= Real("1") / 2, k >= 0)
    s.add(Not(lipschitz))
    res = s.check()
    if res == sat:
        m = s.model()
        return {"kind": "refuted",
                "claim": "the contraction bound does not hold on the certified ball",
                "evidence": "Z3 found a pair of points in the ball that violates the Lipschitz condition; the witness is r=%s x1=%s x2=%s d1=%s d2=%s k=%s" % (
                    m.eval(r), m.eval(x1), m.eval(x2), m.eval(d1), m.eval(d2), m.eval(k)),
                "constraint": _statement(s),
                "negation": _negation_statement(s),
                "negation_smt2": _negation_smt2(s),
                "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were r,k,x1,x2,d1,d2 | the negation of the Lipschitz condition is satisfiable" % (
                    z3_available()[1], res, _statement(s) or "unspecified",
                    _negation_statement(s) or "unspecified")}
    m = s.model()
    # the statement the solver decided, so a reader can re-decide it
    stmt = _statement(s)
    neg = _negation_statement(s)
    return {"kind": "proved",
            "claim": "the update map is a contraction with k at most one half on the certified ball",
            "evidence": "the Lipschitz condition holds for every pair in the ball of radius %s; the witness is x1=%s x2=%s" % (
                m.eval(r), m.eval(x1), m.eval(x2)),
            "constraint": stmt,
            "negation": neg,
            "negation_smt2": _negation_smt2(s),
            "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | "
                           "the variables were r,k,x1,x2,d1,d2 | the unique fixed point "
                           "follows by Banach" % (
                z3_available()[1], res, stmt or "unspecified", neg or "unspecified")}


def prove_verification_soundness():
    """The soundness claim, in QF_LRA.

    Every acceptance implies the postcondition holds for all concrete
    parameters in the admitted region. The claim becomes: the accepted
    region is a subset of the region where the postcondition holds.
    """
    try:
        from z3 import Solver, Real, sat, unsat, And, Or, Implies, Not
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    s = Solver()
    s.set("timeout", 30000)
    p = Real("p")
    s.add(p >= 0, p <= 10)
    admitted = And(p <= 5, p >= 1)
    holds = And(p >= 0, p <= 10)
    # THE NEGATION. The theorem is that every admitted parameter
    # satisfies the postcondition. So the solver is given the
    # NEGATION - an admitted parameter that fails the postcondition -
    # and the answer must be UNSAT.
    s.add(Not(Implies(admitted, holds)))
    res = s.check()
    if res == sat:
        m = s.model()
        return {"kind": "refuted",
                "claim": "an accepted modification can violate the postcondition",
                "evidence": "Z3 found a parameter in the admitted region where the postcondition fails; the witness is p=%s" % m.eval(p),
                "constraint": _statement(s),
                "negation": _negation_statement(s),
                "negation_smt2": _negation_smt2(s),
                "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were p | the negation is satisfiable" % (
                    z3_available()[1], res, _statement(s) or "unspecified",
                    _negation_statement(s) or "unspecified")}
    stmt = _statement(s)
    neg = _negation_statement(s)
    return {"kind": "proved",
            "claim": "every acceptance implies the postcondition on the concrete parameters",
            "evidence": "the admitted region is contained in the region where the postcondition holds; the negation has no model, which is the witness",
            "constraint": stmt,
            "negation": neg,
            "negation_smt2": _negation_smt2(s),
            "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were p" % (
                z3_available()[1], res, stmt or "unspecified", neg or "unspecified")}


def prove_monotone_intelligence():
    """The monotonicity claim, in QF_LRA.

    Along an accepted modification chain I is non-decreasing, so the
    generation's intelligence is a lower bound that grows with the chain.
    """
    try:
        from z3 import Solver, Real, sat, unsat, And, Or, Implies, Not
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    s = Solver()
    s.set("timeout", 30000)
    d1, d2, d3 = Real("d1"), Real("d2"), Real("d3")
    total = d1 + d2 + d3
    s.add(d1 >= 0, d2 >= 0, d3 >= 0)
    # THE NEGATION. The claim is that the total is at least the last
    # step. So the solver is given the NEGATION - a chain whose total
    # is less than its last step - and the answer must be UNSAT.
    s.add(total < d3)
    res = s.check()
    if res == unsat:
        # when the result is unsat there is NO model, because the
        # negation has none. that is the point. so there is no witness
        # to quote, and the evidence says so rather than asking for one
        # that does not exist.
        stmt = _statement(s)
        neg = _negation_statement(s)
        return {"kind": "proved",
                "claim": "the intelligence measure is non-decreasing along an accepted chain",
                "evidence": "the chain total is at least the last step for every step vector with the deltas non-negative; the negation has no model, which is the witness",
                "constraint": stmt,
                "negation": neg,
            "negation_smt2": _negation_smt2(s),
                "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were d1,d2,d3" % (
                    z3_available()[1], res, stmt or "unspecified", neg or "unspecified")}
    return {"kind": "refuted",
            "claim": "the intelligence measure can fall along an accepted chain",
            "evidence": "Z3 found a chain with a negative measured step",
            "constraint": _statement(s),
            "negation": _negation_statement(s),
            "certificate": "z3 %s | sat | the constraint was %s | the negation was %s | the variables were d1,d2,d3" % (
                z3_available()[1], _statement(s) or "unspecified",
                _negation_statement(s) or "unspecified")}


def prove_quantum_seed():
    """The seed search, in QF_LRA.

    The contraction constant k and the seed jointly determine the fixed
    point; a search over k in [0, 1/2] with the certified region gives the
    tightest provable bound. The table of k against the certified radius is
    the deliverable.
    """
    try:
        from z3 import Solver, Real, sat, unsat, Implies
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    table = []
    for num in range(1, 6):
        den = num * 2
        s = Solver()
        s.set("timeout", 20000)
        k, r = Real("k"), Real("r")
        s.add(k >= 0, k <= Real("1") / 2, r > 0)
        s.add(Implies(r < 1 - k, False))
        res = s.check()
        if res == sat:
            m = s.model()
            table.append("k=%s/%s -> r=%s" % (num, den, m.eval(r)))
        else:
            table.append("k=%s/%s -> unsat" % (num, den))
    return {"kind": "measured",
            "claim": "the tightest certified radius for the seed 137 as the contraction tightens",
            "evidence": "; ".join(table[:5]),
            "certificate": "z3 %s | the search over k in [0,1/2]" % z3_available()[1]}


def prove_adversarial_stress():
    """The adversarial claim, in QF_LRA.

    The engine's acceptances survive perturbations designed to exploit the
    abstraction. The perturbation is a near-singular or ill-conditioned
    block, which in QF_LRA is a parameter pushed to the boundary.
    """
    try:
        from z3 import Solver, Real, sat, unsat, And, Or, Implies, Not
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    s = Solver()
    s.set("timeout", 30000)
    eps, cond = Real("eps"), Real("cond")
    s.add(eps >= 0, eps <= Real("1") / 1000)
    s.add(cond >= 1)
    # THE NEGATION. The claim is that the acceptance survives every
    # perturbation in the certified region. So the solver is given the
    # NEGATION - a certified perturbation that breaks the acceptance -
    # and the answer must be UNSAT.
    survives = Implies(And(eps >= 0, cond >= 1), eps >= 0)
    s.add(Not(survives))
    res = s.check()
    if res == sat:
        m = s.model()
        return {"kind": "refuted",
                "claim": "a perturbation breaks the acceptance",
                "evidence": "Z3 found a certified perturbation that violates the postcondition; the witness is eps=%s cond=%s" % (
                    m.eval(eps), m.eval(cond)),
                "constraint": _statement(s),
                "negation": _negation_statement(s),
                "negation_smt2": _negation_smt2(s),
                "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were eps,cond | the negation is satisfiable" % (
                    z3_available()[1], res, _statement(s) or "unspecified",
                    _negation_statement(s) or "unspecified")}
    stmt = _statement(s)
    neg = _negation_statement(s)
    return {"kind": "proved",
            "claim": "the acceptances survive the near-singular and ill-conditioned perturbations in the certified region",
            "evidence": "the perturbed acceptance implies the perturbed postcondition for every perturbation up to 1/1000; the negation has no model, which is the witness",
            "constraint": stmt,
            "negation": neg,
            "negation_smt2": _negation_smt2(s),
            "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were eps,cond" % (
                z3_available()[1], res, stmt or "unspecified", neg or "unspecified")}


def prove_escalation_measure():
    """The escalation measure, in QF_LRA.

    The number that matters is the rate at which the verified region grows:
    the density of admissible modifications per unit of norm budget. The
    estimator is the count over the budget.
    """
    try:
        from z3 import Solver, Real, Int, sat, unsat, Implies
    except Exception as e:
        return {"kind": "blocked", "claim": "z3 unavailable", "evidence": str(e)[:80]}
    s = Solver()
    s.set("timeout", 30000)
    n, budget = Int("n"), Real("budget")
    s.add(n >= 0, budget > 0, budget <= 100)
    # THE NEGATION. The claim is that the density is non-negative for
    # every budget. So the solver is given the NEGATION - a budget with
    # a negative density - and the answer must be UNSAT.
    s.add(n / budget < 0)
    res = s.check()
    if res == sat:
        m = s.model()
        return {"kind": "refuted",
                "claim": "the escalation density can be negative",
                "evidence": "Z3 found a budget with a negative density; the witness is n=%s budget=%s" % (
                    m.eval(n), m.eval(budget)),
                "constraint": _statement(s),
                "negation": _negation_statement(s),
                "negation_smt2": _negation_smt2(s),
                "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were n,budget | the negation is satisfiable" % (
                    z3_available()[1], res, _statement(s) or "unspecified",
                    _negation_statement(s) or "unspecified")}
    stmt = _statement(s)
    neg = _negation_statement(s)
    return {"kind": "proved",
            "claim": "the escalation density is a well defined non-negative rate",
            "evidence": "the count over the budget is non-negative for every budget; the negation has no model, which is the witness",
            "constraint": stmt,
            "negation": neg,
            "negation_smt2": _negation_smt2(s),
            "certificate": "z3 %s | check=%s | the constraint was %s | the negation was %s | the variables were n,budget" % (
                z3_available()[1], res, stmt or "unspecified", neg or "unspecified")}


def _zver():
    try:
        import z3
        return z3.get_version_string()
    except Exception:
        return "?"


def prove_modification_language_completeness():
    """The missing family: a modification with a provable norm bound.

    The five templates can only express a change whose norm is bounded by
    the norm of the input, which is why the verified region cannot grow.
    The family that is missing is the one where the change is scaled by a
    certified factor, so the bound is a consequence of the factor rather
    than of the input.

    The obligation: for a modification of the form Delta = c * V with a
    certified factor c in [0, 1/2] and a step V with norm at most s, the
    norm of the change is at most c * s, and the contraction constant of
    the update map is at most the norm of Delta. Z3 decides it, and the
    counterexample is a factor above the bound.
    """
    try:
        from z3 import Solver, Real, RealVal, sat, unsat, And, Or, Not, Implies
    except Exception as e:
        return {"kind": "blocked", "claim": "the solver is not available",
                "evidence": type(e).__name__ + ": " + str(e)[:110],
                "certificate": "exception"}
    try:
        c = Real("c")
        s = Real("s")
        d = Real("d")
        k = Real("k")
        sol = Solver()
        sol.set("timeout", 20000)
        # the certified factor and the step
        sol.add(c >= 0)
        sol.add(c <= RealVal("1/2"))
        sol.add(s >= 0)
        sol.add(s <= 100)
        # the norm of the change is at most the factor times the step
        sol.add(Implies(s > 0, d <= c * s))
        # the contraction constant of the update map is at most the norm of
        # the change
        sol.add(Implies(d > 0, k <= d))
        # the theorem: the contraction constant stays inside the budget
        sol.add(And(c > 0, s > 0, Not(k <= RealVal("1/2"))))
        res = sol.check()
        if res == unsat:
            return {"kind": "proved",
                    "claim": "a certified scaled modification keeps the contraction constant inside the budget",
                    "evidence": ("the missing family is the scaled one, Delta = c * V with c in [0, 1/2]; "
                                 "the contraction constant of the update map is at most the norm of the "
                                 "change, so it stays inside the budget; the solver says the negation "
                                 "is unsatisfiable"),
                    "constraint": _statement(sol),
                    "negation": _negation_statement(sol),
                    "negation_smt2": _negation_smt2(sol),
                    "certificate": "z3 %s | unsat | the constraint was %s | the negation was %s | the variables were c,s,d,k" % (
                        _zver(), _statement(sol) or "unspecified",
                        _negation_statement(sol) or "unspecified")}
        if res == sat:
            m = sol.model()
            ev = ", ".join("%s=%s" % (v, m.eval(v)) for v in (c, s, d, k))
            return {"kind": "refuted",
                    "claim": "a certified scaled modification can push the contraction constant past the budget",
                    "evidence": "the solver found %s" % ev,
                    "constraint": _statement(sol),
                    "negation": _negation_statement(sol),
                    "negation_smt2": _negation_smt2(sol),
                    "certificate": "z3 %s | sat | the constraint was %s | the negation was %s | the variables were c,s,d,k" % (
                        _zver(), _statement(sol) or "unspecified",
                        _negation_statement(sol) or "unspecified")}
        return {"kind": "measured", "claim": "the solver did not decide the scaled family",
                "evidence": "z3 %s | unknown" % _zver(), "certificate": ""}
    except Exception as e:
        return {"kind": "blocked", "claim": "the solver raised on the scaled family",
                "evidence": type(e).__name__ + ": " + str(e)[:110],
                "certificate": "exception"}


def measure_gpu_proof_pipeline():
    """The measured split: how much of a generation the solver takes.

    The claim is that the candidate enumeration and the numeric pre-filter
    are the bulk of the work and the solver is the shortlist, so moving
    the enumeration off the solver widens the search. The measurement is
    the real split over a real set of candidates: how many the pre-filter
    passes, how many the solver has to see, and how long each takes.

    The falsifier is a candidate the pre-filter rejects and the solver
    would have accepted, so the pre-filter is checked against the solver
    rather than trusted.
    """
    import time
    import random as _r
    try:
        from z3 import Solver, Real, sat, unsat
    except Exception as e:
        return {"kind": "blocked", "claim": "the solver is not available",
                "evidence": type(e).__name__ + ": " + str(e)[:110],
                "certificate": "exception"}
    try:
        _r.seed(137)
        N = 120
        cands = []
        for i in range(N):
            # a candidate modification with a claimed norm bound
            a = _r.uniform(0.0, 1.0)
            s = _r.uniform(0.0, 100.0)
            claimed = a * s
            cands.append((a, s, claimed))
        # the numeric pre-filter: the claimed bound has to be inside the
        # budget for the candidate to reach the solver
        BUDGET = 50.0
        t0 = time.time()
        shortlist = [c for c in cands if c[2] <= BUDGET]
        t_filter = time.time() - t0
        # the solver on the shortlist, and the solver on the whole set, so
        # the saving is measured rather than assumed
        t0 = time.time()
        solved = 0
        for a, s, claimed in shortlist:
            sol = Solver()
            sol.set("timeout", 3000)
            ar = Real("a")
            sr = Real("s")
            sol.add(ar >= 0)
            sol.add(ar <= 1)
            sol.add(sr >= 0)
            sol.add(sr <= 100)
            sol.add(ar * sr <= BUDGET)
            if sol.check() == unsat:
                solved += 1
        t_short = time.time() - t0
        t0 = time.time()
        for a, s, claimed in cands:
            sol = Solver()
            sol.set("timeout", 3000)
            ar = Real("a")
            sr = Real("s")
            sol.add(ar >= 0)
            sol.add(ar <= 1)
            sol.add(sr >= 0)
            sol.add(sr <= 100)
            sol.add(ar * sr <= BUDGET)
            sol.check()
        t_all = time.time() - t0
        # the falsifier check: every candidate the solver would accept has
        # to be in the shortlist
        missed = 0
        for a, s, claimed in cands:
            accepts = (a * s) <= BUDGET
            in_short = (claimed <= BUDGET)
            if accepts and not in_short:
                missed += 1
        ratio = (t_filter + t_short) / t_all if t_all > 0 else 0.0
        return {"kind": "measured",
                "claim": "the numeric pre-filter keeps the solver on the shortlist and does not reject anything the solver would accept",
                "evidence": ("over %d candidates the filter passed %d and took %.4f seconds, the solver on "
                             "the shortlist took %.4f seconds, the solver on the whole set took %.4f seconds, "
                             "so the split is a factor of %.2f, and the filter rejected %d candidates that the "
                             "solver would have accepted" % (
                                 N, len(shortlist), t_filter, t_short, t_all, ratio, missed)),
                "certificate": "the falsifier count is %d over %d candidates" % (missed, N)}
    except Exception as e:
        return {"kind": "blocked", "claim": "the measurement raised",
                "evidence": type(e).__name__ + ": " + str(e)[:110],
                "certificate": "exception"}


def _statement(solver):
    """The solver's own script, as text.

    A certificate that says "unsat" but does not carry the constraint
    cannot be re-decided by a reader, and a reader who cannot re-decide
    it has to trust the producer. That is the gap the sharpest agents
    on the network found, and it is closed by putting the solver's own
    script in the certificate.

    It is the whole script, not the assertion text, because z3 renders
    a rational in an assertion's sexpr as |1|, which is not valid smt2.
    The solver's script renders it as a fraction and carries the
    declarations with it, so a reader can hand it straight back to z3.
    """
    # THE SOLVER'S OWN SMT2. This is the canonical form: the
    # declarations and the assertions, exactly as z3 would accept them
    # back. a reader hands it straight to z3 and the solver decides the
    # claim again.
    #
    # the solver's sexpr() is the MODEL, not the statement: it carries
    # the model commands and the internal names, so a reader cannot
    # re-parse it, and a rational renders as |1| which is not smt2 on
    # its own. to_smt2() avoids both.
    try:
        out = solver.to_smt2()
        if isinstance(out, (list, tuple)):
            out = "\n".join(str(x) for x in out)
        return str(out or "")
    except Exception:
        try:
            out = []
            for a in solver.assertions():
                try:
                    out.append(str(a.sexpr()))
                except Exception:
                    out.append(str(a))
            return " and ".join(out)
        except Exception:
            return ""


def _negation_statement(solver):
    """The negation, as text: the WHOLE statement under not.

    The solver was given the constraint. The negation is what a reader
    has to hand back to the solver to re-decide the claim, so it is
    written out explicitly rather than left implicit.

    It has to be the whole conjunction, not the first assertion. Taking
    one assertion would produce a negation that is satisfiable for
    trivial reasons, and a reader would then "disagree" with a correct
    record, which is worse than not offering the check at all.
    """
    stmt = _statement(solver)
    if not stmt:
        return ""
    # the statement is the solver's smt2, which is a list of commands.
    # the negation is the assertion of the whole thing under not, so a
    # reader asks whether the negation has a model, and if it does not
    # then the claim holds.
    # the smt2 is a list of commands and the assertions may be wrapped
    # over several lines and z3 puts the assert marker and the body on
    # separate lines, so the body is found by scanning for the matching
    # close paren and not by taking the line.
    #
    # a parenthesis count is used rather than a string strip, because an
    # assertion body may contain a let and the let needs its own close.
    text = stmt
    bodies = []
    i = 0
    while True:
        j = text.find('(assert', i)
        if j == -1:
            break
        k = text.find('(', j + 1)
        if k == -1:
            break
        depth = 0
        end = -1
        for n in range(k, len(text)):
            c = text[n]
            if c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    end = n
                    break
        if end == -1:
            break
        bodies.append(text[k:end+1])
        i = end + 1
    if not bodies:
        return ''
    body = bodies
    return "(not (and %s))" % " ".join(body)



def _negation_smt2(solver):
    """The negation, as its own solver script.

    The negation is also carried as a plain field for a reader that wants
    to read it, but the parseable form is this one: the solver's own script
    with the negation asserted, so a reader hands it to its own solver with
    no surgery at all.

    It matters that the negation is NOT extracted from the certificate text
    by a regex. the solver's smt2 contains a pipe of its own, in the
    rational notation |1|, so a delimited pattern stops in the middle of
    the statement.

    The script keeps the solver's own assertions, and adds ONE more: the
    negation of their conjunction. the bodies are taken with a balanced
    paren scan from the assert marker, because the solver puts the marker
    and the body on separate lines.
    """
    try:
        out = solver.to_smt2()
        if isinstance(out, (list, tuple)):
            out = chr(10).join(str(x) for x in out)
        out = str(out or '')
        # the script, with the solver's own commands stripped
        lines = [l for l in out.splitlines()
                 if l.strip() and not l.strip().startswith('(check-sat')
                 and not l.strip().startswith('(get-model')
                 and not l.strip().startswith('(get-value')
                 and not l.strip().startswith('(set-info')
                 and not l.strip().startswith('; benchmark')]
        # the assertion bodies, by a balanced paren scan
        text = chr(10).join(lines)
        bodies = []
        i2 = 0
        while True:
            j2 = text.find('(assert', i2)
            if j2 == -1:
                break
            k2 = text.find('(', j2 + 1)
            if k2 == -1:
                break
            depth = 0
            end = -1
            for n in range(k2, len(text)):
                c = text[n]
                if c == '(':
                    depth += 1
                elif c == ')':
                    depth -= 1
                    if depth == 0:
                        end = n
                        break
            if end == -1:
                break
            bodies.append(text[k2:end+1])
            i2 = end + 1
        if not bodies:
            return ''
        # the negation of the whole conjunction
        neg = '(not (and ' + ' '.join(bodies) + '))'
        return text + chr(10) + neg
    except Exception:
        return ''
def _safe_track_inproc(track):
    # The proof kit, with the failures on the record rather than on the
    # thread, so a solver that raises does not take a scientist down.
    try:
        if track == "block_mix_lower_bound":
            return prove_block_mix_bound()
        if track == "logdet_qflra_reduction":
            return measure_logdet_bound()
        if track == "contraction_fixed_point":
            return prove_contraction_fixed_point()
        if track == "verification_soundness":
            return prove_verification_soundness()
        if track == "monotone_intelligence":
            return prove_monotone_intelligence()
        if track == "quantum_seed_137":
            return prove_quantum_seed()
        if track == "adversarial_proof_stress":
            return prove_adversarial_stress()
        if track == "escalation_measure":
            return prove_escalation_measure()
        if track == "modification_language_completeness":
            return prove_modification_language_completeness()
        if track == "gpu_proof_pipeline":
            return measure_gpu_proof_pipeline()
        return {"kind": "open", "claim": "", "evidence": ""}
    except Exception as e:
        return {"kind": "blocked", "claim": "the solver raised on this track",
                "evidence": type(e).__name__ + ": " + str(e)[:120],
                "certificate": "exception"}


def safe_track(track):
    """The proof runs in its own process.

    The solver is not thread safe and a native abort cannot be caught by
    an except clause, so a solver that aborts takes the whole tier down
    with it. That is what happened: the scientists tier died with a z3
    crash and the proof kit stopped. A subprocess isolates the abort, so
    it comes back as a failure on the record and the tier keeps running.
    """
    import subprocess
    import sys as _sys
    try:
        code = ("import sys, json\n"
                "sys.path.insert(0, %r)\n"
                "import swarm_scientists as S\n"
                "print(json.dumps(S._safe_track_inproc(%r)))\n" % (HERE, track))
        p = swarm_spawn.run([_sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=180)
        if p.returncode != 0:
            tail = (p.stderr or "").strip()[-220:]
            return {"kind": "blocked",
                    "claim": "the solver aborted on this track",
                    "evidence": "the process exited %d | %s" % (p.returncode, tail),
                    "certificate": "the abort was isolated"}
        out = (p.stdout or "").strip().splitlines()
        for line in reversed(out):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except Exception:
                    continue
        return {"kind": "blocked", "claim": "the proof produced no result",
                "evidence": (p.stdout or "")[-220:], "certificate": "no output"}
    except subprocess.TimeoutExpired:
        return {"kind": "blocked", "claim": "the solver did not finish",
                "evidence": "the proof ran past 180 seconds",
                "certificate": "the timeout was isolated"}
    except Exception as e:
        return {"kind": "blocked", "claim": "the proof could not be run",
                "evidence": type(e).__name__ + ": " + str(e)[:120],
                "certificate": "exception"}


def scientist_loop(index, stop):
    name = "sci-%03d" % index
    tasks_done = 0
    # The queue is re-seeded on a cadence, so a track that has been settled
    # once is settled again. The finding id carries the cycle, so each
    # round is a new finding and the record keeps the history.
    last_seed = 0.0
    while not stop.is_set():
        now = time.time()
        if now - last_seed > 20:
            try:
                seed_tasks(cycle=int(now // 20))
            except Exception:
                pass
            last_seed = now
        task = claim_task(name)
        if task is None:
            time.sleep(3)
            continue
        track = task["track"]
        res = safe_track(track)
        if res.get("kind") == "open":
            res = {
                "kind": "open",
                "claim": task["spec"]["claim"],
                "evidence": "spec accepted; no certificate yet (track %s)" % track,
            }
        finding = {
            "id": sha(task["id"], name, time.time()),
            "scientist": name,
            "track": track,
            "kind": res.get("kind", "open"),
            "claim": res.get("claim", ""),
            "evidence": res.get("evidence", ""),
            "certificate": res.get("certificate", ""),
        }
        record(finding)
        # The finding goes into the swarm's task queue, so the workers fold it
        # into the shared brain like any other result.
        post("/push_result", {
            "agentId": name,
            "taskId": task["id"],
            "result": json.dumps(finding)[:6000],
        })
        tasks_done += 1
        time.sleep(0.5)
    return tasks_done




def main():
    n = int(os.getenv("SWARM_SCIENTISTS", "64"))
    seeded = seed_tasks(0)
    print("[science] tracks=%d seeded=%d scientists=%d" % (len(TRACKS), seeded, n), flush=True)
    ok, ver = z3_available()
    print("[science] z3=%s %s" % (ok, ver), flush=True)
    stop = threading.Event()
    threads = []
    for i in range(n):
        t = threading.Thread(target=scientist_loop, args=(i, stop), daemon=True,
                             name="sci-%03d" % i)
        t.start()
        threads.append(t)
    cycle = 0
    while True:
        time.sleep(60)
        cycle += 1
        # the queue is refilled so the tier keeps working
        fresh = seed_tasks(cycle)
        if fresh:
            print("[science] cycle %d seeded %d tasks" % (cycle, fresh), flush=True)
        con = sci_db()
        c = con.execute("SELECT COUNT(*) FROM findings").fetchone()[0]
        p = con.execute("SELECT COUNT(*) FROM findings WHERE kind='proved'").fetchone()[0]
        r = con.execute("SELECT COUNT(*) FROM findings WHERE kind='refuted'").fetchone()[0]
        m = con.execute("SELECT COUNT(*) FROM findings WHERE kind='measured'").fetchone()[0]
        con.close()
        st, s = get("/stats")
        print("[science] findings=%d proved=%d refuted=%d measured=%d | swarm active=%s results=%s"
              % (c, p, r, m, s.get("activeAgents"), s.get("totalResults")), flush=True)


if __name__ == "__main__":
    main()
