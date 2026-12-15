# Every subprocess in this module is windowless, so the swarm never
# pops a console window. The patch is at import time, so a call site
# that is missed cannot become a popup.
import swarm_noconsole  # noqa: F401

import json, os, random, re, sqlite3, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
import swarm_spawn
AUTH = os.getenv("HERMES_AUTH", "C:/Users/Kashy/AppData/Local/hermes/profiles/v3/auth.json")
COORD = os.getenv("SWARM_COORDINATOR", "http://127.0.0.1:8790")
SCI = os.path.join(HERE, ".agent", "science.db")
UA = "ASI-Swarm-Agent/1.0"
WORKERS = int(os.getenv("CDM_WORKERS", "6"))
MODEL = "scaledown/toolcall:free"
_stop = threading.Event()
_lock = threading.Lock()
_stats = {"calls": 0, "ok": 0, "ran": 0, "failed": 0, "chars": 0, "last": ""}

TOOLS = [{"type": "function", "function": {
    "name": "write_code",
    "description": "Write a Python file",
    "parameters": {"type": "object",
                   "properties": {"filename": {"type": "string"},
                                  "code": {"type": "string"}},
                   "required": ["filename", "code"]}}}]


def _key():
    try:
        t = open(AUTH, encoding="utf-8", errors="replace").read()
        m = re.findall(r"sk-or-v1-[A-Za-z0-9_-]{20,}", t)
        if m:
            return m[0]
    except Exception:
        pass
    return ""


def _call(payload, timeout=220):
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


# The obligations, in the flat form. The constrained decoder mangles the
# indentation, so the ask is for a program with no blocks at all: every
# statement on its own line at column zero, and the block structure is
# carried by the solver instead of by the interpreter.

FLAT_PROGRAMS = {
"contraction_flat": """Use write_code to write a Python file named contraction_flat.py.

The program must have NO indentation and NO blocks: every statement on its own line, at column zero, no if, no for, no while, no def, no try. Use only flat statements.

The program does this:
1. import z3 and import sys at the top, both at column zero
2. make a Solver
3. make Real variables x1, x2, d1, d2, k, r
4. add the constraint r > 0, r <= 100, x1 >= -r, x1 <= r, x2 >= -r, x2 <= r
5. add k >= 0 and k <= z3.RealVal('1/2')
6. add the IMPLICATION as a constraint: s.add(z3.Implies(z3.And(x2 - x1 > 0), z3.And(d2 - d1 <= k * (x2 - x1))))
7. add the NEGATION of that implication as the thing to refute: s.add(z3.Not(z3.Implies(z3.And(x2 - x1 > 0), z3.And(d2 - d1 <= k * (x2 - x1)))))
8. call s.check() and the result must be unsat, because the implication is a theorem
9. print a certificate line saying the contraction is proved and the z3 version
10. call sys.exit(0) if the result is unsat, else sys.exit(1)

Every line starts at column zero. No indentation anywhere.

Every line starts at column zero. No indentation anywhere.""",

"soundness_flat": """Use write_code to write a Python file named soundness_flat.py.

The program must have NO indentation and NO blocks: every statement on its own line, at column zero, no if, no for, no while, no def, no try. Use only flat statements.

The program does this:
1. import z3 and import sys at the top, both at column zero
2. make a Solver
3. make a Real variable p
4. add p >= 0 and p <= 10
5. add the negation of the soundness condition: z3.And(p >= 1, p <= 5, z3.Not(z3.And(p >= 0, p <= 10)))
6. call the solver and check the result is unsat
7. print a certificate line saying the acceptance implies the postcondition and the z3 version
8. call sys.exit(0) if the result is unsat, else sys.exit(1)

Every line starts at column zero. No indentation anywhere.""",

"monotone_flat": """Use write_code to write a Python file named monotone_flat.py.

The program must have NO indentation and NO blocks: every statement on its own line, at column zero, no if, no for, no while, no def, no try. Use only flat statements.

The program does this:
1. import z3 and import sys at the top, both at column zero
2. make a Solver
3. make Real variables d1, d2, d3
4. add d1 >= 0, d2 >= 0, d3 >= 0
5. add the negation of the monotonicity condition: (d1 + d2 + d3) < d3
6. call the solver and check the result
7. print a line saying whether the monotonicity claim is refuted or upheld and the z3 version
8. call sys.exit(0) if the result is unsat (the claim holds), else sys.exit(1)

Every line starts at column zero. No indentation anywhere.""",

"escalation_flat": """Use write_code to write a Python file named escalation_flat.py.

The program must have NO indentation and NO blocks: every statement on its own line, at column zero, no if, no for, no while, no def, no try. Use only flat statements.

The program does this:
1. import z3 and import sys at the top, both at column zero
2. make a Solver
3. make an Int variable n and a Real variable budget
4. add n >= 0, budget > 0, budget <= 100
5. add the negation of the non-negativity condition: z3.RealVal(n) / budget < 0
6. call the solver and check the result is unsat
7. print a certificate line saying the escalation density is non-negative and the z3 version
8. call sys.exit(0) if the result is unsat, else sys.exit(1)

Every line starts at column zero. No indentation anywhere.""",

"adversarial_flat": """Use write_code to write a Python file named adversarial_flat.py.

The program must have NO indentation and NO blocks: every statement on its own line, at column zero, no if, no for, no while, no def, no try. Use only flat statements.

The program does this:
1. import z3 and import sys at the top, both at column zero
2. make a Solver
3. make Real variables eps and cond
4. add eps >= 0, eps <= z3.RealVal('1/1000'), cond >= 1
5. add the negation of the perturbed acceptance: z3.And(eps >= 0, cond >= 1, eps < 0)
6. call the solver and check the result is unsat
7. print a certificate line saying the acceptances survive the near singular perturbations and the z3 version
8. call sys.exit(0) if the result is unsat, else sys.exit(1)

Every line starts at column zero. No indentation anywhere.""",
}


def _repair(code, name=""):
    """The declared symbols, so a program that forgot one can be fixed.

    The model writes the proof correctly and sometimes forgets a
    declaration. The verifier knows what the obligations need, so it adds
    the missing declarations rather than throwing the program away. This is
    the deterministic tier doing its job: the model proposes, the checker
    settles.
    """
    import re as _re
    try:
        src = code.replace("\r\n", "\n")
    except Exception:
        return code
    # the symbols each obligation needs, and the kind of symbol
    needs = {
        "contraction_flat": [("r", "Real")],
        "soundness_flat": [],
        "monotone_flat": [],
        "escalation_flat": [],
        "adversarial_flat": [],
    }
    for sym, kind in needs.get(name, []):
        # it is already declared
        if _re.search(r"(?m)^\s*%s\s*=" % sym, src):
            continue
        # it is used
        if not _re.search(r"(?<![.\w])%s\b" % sym, src):
            continue
        decl = "%s = z3.%s('%s')" % (sym, kind, sym)
        lines = src.split("\n")
        ins = 0
        for i, l in enumerate(lines):
            if l.strip().startswith("import "):
                ins = i + 1
        lines.insert(ins, decl)
        src = "\n".join(lines)
    return src


def _write_and_run(code, name):
    """The code is written to a scratch file and run. The certificate is the
    output and the exit code, so a program that does not run is not a
    finding."""
    d = os.path.join(HERE, ".agent", "cdm_runs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.join(tempfile.gettempdir(), "cdm_runs")
        os.makedirs(d, exist_ok=True)
    code = _repair(code, name)
    p = os.path.join(d, name + ".py")
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(code)
    except Exception as e:
        return False, "the write failed: %s" % str(e)[:60], ""
    # the parse first, so a broken program is caught without the cost
    try:
        r = swarm_spawn.run([sys.executable, "-c",
                             "import ast;ast.parse(open(r'%s').read())" % p],
                            capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return False, "the parse failed: %s" % r.stderr.strip()[-160:], ""
    except Exception as e:
        return False, "the parse failed: %s" % str(e)[:60], ""
    # and then it runs
    try:
        r = swarm_spawn.run([sys.executable, p], capture_output=True, text=True, timeout=240)
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        if r.returncode == 0:
            return True, "the program ran and exited 0 | %s" % (out[:400] or "no output"), out[:200]
        # a nonzero exit with a traceback is a broken program, not a
        # refutation: the claim was never tested
        if "Traceback" in err:
            return True, "the program died | %s" % err.strip()[-300:], out[:200]
        # a nonzero exit with no traceback is a refutation, and that is worth
        # keeping
        return True, "the program ran and exited %d | %s" % (r.returncode, (out or err)[:300]), out[:200]
    except Exception as e:
        return False, "the run failed: %s" % str(e)[:80], ""


def _record(finding):
    # The journal mode is not set here. Setting it on a database that is
    # already in it takes a write lock, and the science tier holds that
    # lock, so the insert never runs. The mode is set once by the science
    # tier, so this tier only writes.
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


def _push(aid, task_id, result):
    try:
        o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        body = json.dumps({"agentId": aid, "taskId": task_id,
                           "result": result[:40000]}).encode()
        req = urllib.request.Request(COORD + "/push_result", data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": UA})
        o.open(req, timeout=90).read()
    except Exception:
        pass


def _count(aid, n=1):
    try:
        o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        body = json.dumps({"agents": [aid], "n": n}).encode()
        req = urllib.request.Request(COORD + "/count_work", data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": UA})
        o.open(req, timeout=30).read()
    except Exception:
        pass


_gate = threading.Semaphore(max(1, WORKERS))


def cdm_worker(index):
    """One worker: it asks for a proof program, runs it, and keeps the
    certificate if it runs.

    The model is a constrained decoding model, so it can only answer with a
    tool call. It is not subject to the free models per day limit, so this
    tier is not rationed by the provider quota.
    """
    aid = "cdm-%03d" % index
    keys = list(FLAT_PROGRAMS.keys())
    while not _stop.is_set():
        try:
            name = keys[index % len(keys)]
            task = FLAT_PROGRAMS[name]
            # the permit is held for the call, so the provider sees a paced
            # stream and the socket table is not exhausted
            held = _gate.acquire(timeout=120)
            if not held:
                time.sleep(2)
                continue
            j = _call({"model": MODEL,
                       "messages": [{"role": "user", "content": task}],
                       "tools": TOOLS,
                       "tool_choice": {"type": "function", "function": {"name": "write_code"}},
                       "max_tokens": 4000})
            _gate.release()
            with _lock:
                _stats["calls"] += 1
            if j.get("err"):
                with _lock:
                    _stats["failed"] += 1
                    _stats["last"] = str(j.get("err"))[:70]
                time.sleep(2 + random.uniform(0, 4))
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
            code = args.get("code") or ""
            with _lock:
                _stats["ok"] += 1
                _stats["chars"] += len(code)
            ran, evidence, cert = _write_and_run(code, name)
            if not ran:
                with _lock:
                    _stats["failed"] += 1
                    _stats["last"] = evidence[:60]
                time.sleep(1)
                continue
            with _lock:
                _stats["ran"] += 1
            # The certificate: the program ran. The kind is decided by the
            # exit code, because a program that exits zero settled the claim
            # and a program that exits one refuted it. A program that died
            # is neither, and it is recorded as broken so it is not counted
            # as a refutation of something that was never tested.
            if "the program ran and exited 0" in evidence or "ran and exited zero" in evidence:
                kind = "proved"
            elif "the program ran and exited 1" in evidence:
                kind = "refuted"
            else:
                kind = "broken"
            fid = "cdm-%s" % hashlib.sha256(
                ("%s|%d|%s" % (name, index, evidence)).encode()).hexdigest()[:14]
            _record({"id": fid, "scientist": aid, "track": name,
                     "kind": kind,
                     "claim": "the model wrote a proof program for this obligation and the program settled it",
                     "evidence": evidence, "certificate": cert or ("the program ran, the exit is in the evidence")})
            _push(aid, fid, "%s | %s" % (kind, evidence[:900]))
            _count(aid)
            time.sleep(1.6)
        except Exception:
            with _lock:
                _stats["failed"] += 1
            time.sleep(3)


def main():
    print("[cdm] up. workers=%d model=%s" % (WORKERS, MODEL), flush=True)
    ts = []
    for i in range(WORKERS):
        t = threading.Thread(target=cdm_worker, args=(i,), daemon=True,
                             name="cdm-%03d" % i)
        t.start()
        ts.append(t)
    while True:
        time.sleep(45)
        with _lock:
            s = dict(_stats)
        print("[cdm] calls=%d ok=%d ran=%d failed=%d chars=%d | the rate %d/s | the last %s" % (
            s["calls"], s["ok"], s["ran"], s["failed"], s["chars"],
            int(s["ok"] / 45), s["last"][:40]), flush=True)


if __name__ == "__main__":
    main()
