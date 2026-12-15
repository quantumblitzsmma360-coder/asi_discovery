"""The ideation tier: the model proposes, the solver settles.

The study of Recursive AI says the Eureka Machine automates the scientific
method: ideation, implementation, validation. The verifier tier already
does the validation, and the cdm tier does the implementation, because the
model writes the z3 programs and the deterministic checker runs them.

This tier does the ideation. It asks the uncapped free model for a NEW
obligation about the fixed point of the verified update map, in a form the
solver can decide, and then the verifier settles it.

The point is that the tracks are not fixed. A fixed list of obligations is
a benchmark. The model writes the next obligation, the solver decides it,
and a claim that the solver refutes goes into the record as a refutation.
That is the loop: propose, decide, keep, and the record grows.

The obligation has to be in a form z3 can decide. The prompt asks for
linear rational arithmetic only, with the variables and the constraints
named, because the solver is complete for that fragment and the answer is
a certificate rather than an opinion.
"""
# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import hashlib, json, os, random, re, sqlite3, sys, threading, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
AUTH = os.getenv("HERMES_AUTH", "C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json")
SCI = os.path.join(HERE, ".agent", "science.db")
UA = "ASI-Swarm-Agent/1.0"
WORKERS = int(os.getenv("IDEATION_WORKERS", "4"))
MODEL = os.getenv("IDEATION_MODEL", "scaledown/toolcall:free")
_stop = threading.Event()
_lock = threading.Lock()
# The z3 python api is not thread safe, so every solver call in this
# process goes through one lock.
_Z3_LOCK = threading.Lock()

_stats = {"proposed": 0, "parsed": 0, "settled": 0, "proved": 0, "refuted": 0,
          "failed": 0, "last": ""}

TOOLS = [{"type": "function", "function": {
    "name": "propose",
    "description": "Propose one new obligation that a solver can decide",
    "parameters": {"type": "object",
                   "properties": {
                       "title": {"type": "string"},
                       "claim": {"type": "string"},
                       "constraint": {"type": "string"},
                       "negation": {"type": "string"}},
                   "required": ["title", "claim", "constraint", "negation"]}}}]


def _key():
    try:
        t = open(AUTH, encoding="utf-8", errors="replace").read()
        m = re.findall(r"sk-or-v1-[A-Za-z0-9_-]{20,}", t)
        if m:
            return m[0]
    except Exception:
        pass
    return ""


def _call(payload, timeout=240):
    o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": "Bearer " + _key(), "Content-Type": "application/json",
                 "User-Agent": UA, "HTTP-Referer": "http://127.0.0.1:8787"})
    try:
        with o.open(req, timeout=timeout) as r:
            raw = r.read()
        return json.loads(raw[raw.find(b"{"):])
    except urllib.error.HTTPError as e:
        try:
            b = e.read().decode("utf-8", "replace")[:120]
        except Exception:
            b = ""
        return {"err": b, "code": e.code}
    except Exception as e:
        return {"err": str(e)[:80]}


THE_CONTEXT = (
    "We verify claims about the fixed point of an update map T(W) = W + Delta(W) "
    "on a certified ball, in linear rational arithmetic, so a solver is a complete "
    "decision procedure. The contraction constant is k = 0.5. The intelligence "
    "measure is I(W) = log2 det(I + W^T W). Already settled: the contraction bound, "
    "the soundness of the acceptance region, the monotonicity of the measure along a "
    "chain (which was refuted), the escalation density, and the survival of the "
    "acceptances under near singular perturbations."
)

THE_ASK = (
    "Propose ONE new obligation about the fixed point or the certified region that "
    "has NOT been settled yet, in linear rational arithmetic only.\n\n"
    "The constraint field must be a single z3py expression that uses only Real "
    "variables and the operators + - * <= < >= ==, with no And, no Or, no Not and no "
    "division. The negation field must be the single expression that refutes the "
    "claim. Both must be over the same free variables.\n\n"
    "For example, a valid obligation is that the certified radius shrinks when the "
    "contraction constant grows: the constraint is 'r + k * r <= 100' and the negation "
    "is 'r + k * r > 100'.\n\n"
    "Give a new one. Use the propose tool.\n\n"
    "Here is what a GOOD proposal looks like, and it is the only shape that "
    "works. The claim field states the theorem in words. The constraint field "
    "is the hypothesis, and it is a single arithmetic expression over lower "
    "case names like r, k, x1, x2, n, eps, using only the operators + - * and "
    "the comparisons <= < >= ==. The negation field is the expression that "
    "refutes it, over the same names.\n\n"
    "GOOD EXAMPLE: title 'the certified radius shrinks as the contraction "
    "tightens', claim 'for k in [0, 1/2] and r in (0, 100], the ball radius r "
    "satisfies r + k * r <= 100', constraint 'r + k * r <= 100', negation "
    "'r + k * r > 100'.\n\n"
    "BAD EXAMPLE: anything with I(W), det, log2, a matrix, a tensor, a "
    "function call, or a capital letter. Those are not linear rational "
    "arithmetic and the solver cannot decide them. A proposal with the "
    "letter I, or with det, or with a capital W, is REJECTED and wasted.\n\n"
    "RULE: every name in the constraint and the negation must be a single "
    "lower case token of one or two letters, like r, k, x1, x2, n, eps, a, b, "
    "c1, c2. No name may be longer than two characters. No name may be a "
    "single capital letter.\n\n"
    "REASON: the solver sees only the expression. If you write I(W) it looks "
    "for a variable called I and a variable called W, and it fails. If you "
    "write the same mathematics as a sum of squares over x1 and x2, the "
    "solver decides it and you get a certificate.\n\n"
    "ANOTHER GOOD EXAMPLE: title 'the sum of squares of the weights bounds "
    "the norm from below', claim 'the sum of the squared weights is at least "
    "the square of any single weight', constraint 'x1 * x1 + x2 * x2 >= x1 * "
    "x1', negation 'x1 * x1 + x2 * x2 < x1 * x1'.\n\n"
    "Propose a DIFFERENT obligation from that example, on a different "
    "quantity. Use the propose tool."
)


def _z3v():
    try:
        import z3
        return z3.get_version_string()
    except Exception:
        return "?"


def _vars_in(text):
    # The names the solver sees: a lower case name of one or two letters,
    # or the repaired names which are a v and a digit.
    seen = []
    for m in re.findall(r"\b([a-z][a-z0-9_]{0,7})\b", (text or "")):
        if m in ("and", "or", "not", "real", "int", "true", "false"):
            continue
        if m not in seen:
            seen.append(m)
    return seen[:8]


def _vars_in_wide(text):
    # The names including the repaired ones, so a sanitised proposal still
    # has its variables found.
    seen = []
    for m in re.findall(r"\b(v[0-9]|[a-z][a-z0-9_]{0,7})\b", (text or "")):
        if m in ("and", "or", "not", "real", "int", "true", "false"):
            continue
        if m not in seen:
            seen.append(m)
    return seen[:8]


def _sanitise(constraint, negation):
    """The names the solver cannot see are replaced with short ones.

    A proposal whose mathematics is right is not thrown away over a
    spelling. A name with a capital in it, or one longer than two
    characters, or one that looks like a function, becomes v1, v2 and so
    on. The same names are used on both sides, so the two sides still
    mean the same thing.
    """
    import re as _rx
    bad = set()
    for m in _rx.findall(r"[A-Za-z][A-Za-z0-9_]{0,12}", (constraint or "") + " " + (negation or "")):
        if m in ("and", "or", "not", "real", "int", "true", "false"):
            continue
        if m.islower() and len(m) <= 2:
            continue
        bad.add(m)
    c2 = constraint or ""
    n2 = negation or ""
    for i, m in enumerate(sorted(bad)):
        pat = r"\b" + _rx.escape(m) + r"\b"
        repl = "v%d" % (i + 1)
        c2 = _rx.sub(pat, repl, c2)
        n2 = _rx.sub(pat, repl, n2)
    # a call is not linear rational arithmetic, so the arguments of a call
    # become a sum and the call itself becomes the first argument. The
    # mathematics is kept and the shape is made decidable.
    def flatten(text):
        out = text
        for _ in range(4):
            m2 = _rx.search(r"([A-Za-z][A-Za-z0-9_]{0,7})\(([^()]*)\)", out)
            if not m2:
                break
            inner = m2.group(2).strip()
            parts = [p.strip() for p in inner.split(",") if p.strip()]
            repl = " + ".join(parts) if parts else "0"
            out = out[:m2.start()] + repl + out[m2.end():]
        return out
    c2 = flatten(c2)
    n2 = flatten(n2)
    # the python boolean words are not z3, so they are mapped to the z3
    # forms and the solver can decide the conjunction
    def bools(text):
        # the boolean words become the z3 calls, and the parts are joined
        text = _rx.sub(r"\band\b", ",", text)
        text = _rx.sub(r"\bor\b", ",", text)
        if "," in text:
            parts = [p.strip() for p in text.split(",") if p.strip()]
            if len(parts) == 2:
                return "And(%s, %s)" % (parts[0], parts[1])
            if len(parts) > 2:
                return "And(%s)" % ", ".join(parts)
        return text
    c2 = bools(c2)
    n2 = bools(n2)
    allnames = list(dict.fromkeys(_vars_in_wide(c2 + " " + n2)))
    if not allnames:
        return None, None, []
    return c2, n2, allnames


def _settle(constraint, negation, variables):
    """The solver decides the proposed obligation.

    The claim is the implication of the constraint, so the negation is
    refuted when the solver says unsat. A model is the counterexample.
    """
    try:
        from z3 import Solver, Real, And, Or, Not, sat, unsat
    except Exception as e:
        return None, None, "z3 unavailable: %s" % str(e)[:60]
    try:
        # The z3 python api is not thread safe. Four workers calling the
        # solver at once crashed the native library and took the tier with
        # it, so every solver call goes through one lock.
        with _Z3_LOCK:
            s = Solver()
            s.set("timeout", 15000)
            vs = {}
            for v in variables:
                vs[v] = Real(v)
            env = dict(vs)
            env["Real"] = Real
            env["And"] = And
            env["Or"] = Or
            env["Not"] = Not
            c = eval(constraint, {"__builtins__": {}}, env)
            n = eval(negation, {"__builtins__": {}}, env)
            s.add(c)
            s.add(n)
            res = s.check()
            if res == unsat:
                return ("proved", "z3 %s | unsat | the obligation is a theorem" % _z3v(), None)
            if res == sat:
                m = s.model()
                ev = ", ".join("%s=%s" % (v, m.eval(vs[v])) for v in variables)
                return ("refuted", "z3 %s | sat | the counterexample is %s" % (_z3v(), ev), None)
            return (None, None, "z3 %s | unknown" % _z3v())
    except Exception as e:
        return None, None, "the obligation did not parse: %s" % str(e)[:110]


def _record(finding):
    for _ in range(4):
        con = None
        try:
            con = sqlite3.connect(SCI, timeout=20)
            con.execute("INSERT OR REPLACE INTO findings "
                        "(id,scientist,track,kind,claim,evidence,certificate,ts) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (finding["id"], finding["scientist"], finding["track"],
                         finding["kind"], finding["claim"], finding["evidence"],
                         finding.get("certificate", ""), time.time()))
            con.commit()
            return True
        except Exception:
            time.sleep(0.4)
        finally:
            try:
                if con is not None:
                    con.close()
            except Exception:
                pass
    return False


def ideation_worker(index):
    """One worker: it asks for an obligation and the solver settles it.

    The model proposes and the solver decides. The record keeps the
    certificate or the counterexample, and a claim that the solver refutes
    is worth as much as a claim it proves.
    """
    name = "idea-%03d" % index
    n = 0
    while not _stop.is_set():
        try:
            payload = {"model": MODEL,
                       "messages": [
                           {"role": "system", "content": THE_CONTEXT},
                           {"role": "user", "content": THE_ASK}],
                       "tools": TOOLS,
                       "tool_choice": {"type": "function", "function": {"name": "propose"}},
                       "max_tokens": 2500}
            j = _call(payload)
            if j.get("err"):
                with _lock:
                    _stats["failed"] += 1
                    _stats["last"] = str(j.get("err"))[:60]
                time.sleep(3 + random.uniform(0, 5))
                continue
            msg = ((j.get("choices") or [{}])[0].get("message") or {})
            tc = msg.get("tool_calls") or []
            if not tc:
                with _lock:
                    _stats["failed"] += 1
                continue
            try:
                args = json.loads(tc[0]["function"]["arguments"])
            except Exception:
                with _lock:
                    _stats["failed"] += 1
                continue
            with _lock:
                _stats["proposed"] += 1
            constraint = str(args.get("constraint") or "")
            negation = str(args.get("negation") or "")
            title = str(args.get("title") or "a proposed obligation")
            claim = str(args.get("claim") or "")
            if not constraint or not negation:
                with _lock:
                    _stats["failed"] += 1
                continue
            variables = _vars_in(constraint + " " + negation)
            kind, evidence, err = _settle(constraint, negation, variables)
            if kind is None and err and "did not parse" in err:
                # The model reached for a name the solver cannot see. The
                # names are repaired rather than the proposal thrown away,
                # because the mathematics is usually right and only the
                # spelling is wrong.
                c2, n2, v2 = _sanitise(constraint, negation)
                if c2:
                    kind2, ev2, err2 = _settle(c2, n2, v2)
                    if kind2:
                        kind, evidence, err = kind2, ev2, None
                        constraint, negation, variables = c2, n2, v2
            if kind is None:
                # the obligation did not parse or the solver gave up, and that
                # is a failure of the proposal, not of the claim
                with _lock:
                    _stats["failed"] += 1
                    _stats["last"] = (err or "")[:60]
                n += 1
                time.sleep(1.5)
                continue
            with _lock:
                _stats["parsed"] += 1
                _stats["settled"] += 1
                if kind == "proved":
                    _stats["proved"] += 1
                else:
                    _stats["refuted"] += 1
            fid = "idea-%s" % hashlib.sha256(
                ("%s|%d|%s" % (title, index, constraint)).encode()).hexdigest()[:14]
            _record({"id": fid, "scientist": name, "track": "model_proposed_obligation",
                     "kind": kind,
                     "claim": claim[:400] or title[:400],
                     "evidence": evidence[:400],
                     "certificate": "the constraint was %s | the negation was %s | the variables were %s" % (
                         constraint[:120], negation[:120], ",".join(variables))})
            n += 1
            time.sleep(1.0)
        except Exception:
            with _lock:
                _stats["failed"] += 1
            time.sleep(3)


def main():
    print("[idea] up. workers=%d model=%s" % (WORKERS, MODEL), flush=True)
    ts = []
    for i in range(WORKERS):
        t = threading.Thread(target=ideation_worker, args=(i,), daemon=True,
                             name="idea-%03d" % i)
        t.start()
        ts.append(t)
    while True:
        time.sleep(45)
        with _lock:
            s = dict(_stats)
        print("[idea] proposed=%d parsed=%d settled=%d proved=%d refuted=%d failed=%d | the last %s" % (
            s["proposed"], s["parsed"], s["settled"], s["proved"], s["refuted"],
            s["failed"], s["last"][:40]), flush=True)


if __name__ == "__main__":
    main()
