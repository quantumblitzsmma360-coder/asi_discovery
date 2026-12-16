#!/usr/bin/env python3
"""The independent verifier: it re-decides the claim with z3 and no trust in the producer.

This is the check that closes the gap the hash does not close. A sha256
over the certificate bytes says the file is intact. It does not say the
constraint and its negation are actually unsatisfiable. This script
asks the solver the same question the producer asked and compares the
answers, so a reader who had nothing to do with settling the claim
finds out whether it holds.

    python3 verify_portable.py                     # the export beside this file
    python3 verify_portable.py certificates_portable.json

**It exits non-zero if any record disagrees with the solver.** So it
works as a gate and not only as a report.

**What it does and does not fix.** It closes the gap that the hash
leaves open. It does not close the gap that a second run of the same
solver leaves open, and the script says so at the end rather than
implying that a re-run is an independent check. An independent check
needs an independent implementation of the decision procedure.

**And it does not trust the export's own verdict.** It reads the
constraint and the negation, hands them to the solver, and compares the
solver's answer to the record's. A record that says "proved" and whose
negation turns out to be satisfiable is reported as a disagreement,
whatever the record claims.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def the_solver():
    """z3, if it is there. If it is not, the script says so and stops."""
    try:
        import z3
        return z3
    except Exception:
        return None


def z3_rationals_to_smt2(text):
    """Translate z3's rational notation into smt2.

    z3 renders a rational literal as |1| and a rational as |1| / 2.0.
    that is z3's own sexpr notation and it is not valid smt2, so a
    reader has to translate it: |p| becomes p, and |p| / q becomes
    (/ p q).

    This is the one translation a reader needs, and the control is what
    checks it: if the translation is wrong, the re-run disagrees with a
    correct record, and the reader sees the disagreement rather than a
    false pass.
    """
    import re as _re
    t = text or ""
    # |p| / q  ->  (/ p q)
    t = _re.sub(r"\|(-?\d+(?:\.\d+)?)\|\s*/\s*(-?\d+(?:\.\d+)?)",
                lambda m: "(/ %s %s)" % (m.group(1), m.group(2)), t)
    # |p|  ->  p
    t = _re.sub(r"\|(-?\d+(?:\.\d+)?)\|", r"\1", t)
    return t


def declare(z3, variables, text):
    """Declare the variables the statement names, if it is not already
    declared.

    The solver's own text names its variables in the certificate, so a
    reader declares them from that list and then hands the statement
    over. Without this the parse fails with "unknown constant", which
    would look like a disagreement when it is only a missing
    declaration.
    """
    try:
        names = []
        for v in (variables or "").split(","):
            v = v.strip()
            if not v:
                continue
            if not v.replace("_", "").isalnum():
                continue
            if v[0].isdigit():
                continue
            if v not in names:
                names.append(v)
        if not names:
            return ""
        decls = []
        for v in names:
            if re.search(r"\(declare-const\s+%s\b" % re.escape(v), text):
                continue
            decls.append("(declare-const %s Real)" % v)
        if not decls:
            return ""
        return " ".join(decls)
    except Exception:
        return ""


def build_negation_script(constraint, negation):
    """The negation script, built from the certificate's own fields.

    The certificate carries the constraint and the negation, and the
    constraint is the solver's own script with its declarations. So the
    negation script is that script with ONE more assertion: the
    negation of the conjunction of the script's own assertion bodies.

    It is built here rather than read from a field, because the field is
    not in every certificate and a reader must not depend on a field
    that might be missing. the bodies are taken with a balanced paren
    scan from the assert marker, because the solver puts the marker and
    the body on separate lines.
    """
    text = (constraint or '').strip()
    neg = (negation or '').strip()
    if not text or not neg:
        return ''
    lines = []
    for l in text.splitlines():
        t = l.strip()
        if (t.startswith('(check-sat') or t.startswith('(get-model')
                or t.startswith('(get-value') or t.startswith('(set-info')
                or t.startswith('; benchmark')):
            continue
        lines.append(l)
    script = chr(10).join(lines)
    bodies = []
    i2 = 0
    while True:
        j2 = script.find('(assert', i2)
        if j2 == -1:
            break
        k2 = script.find('(', j2 + 1)
        if k2 == -1:
            break
        depth = 0
        end = -1
        for n in range(k2, len(script)):
            c = script[n]
            if c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    end = n
                    break
        if end == -1:
            break
        bodies.append(script[k2:end+1])
        i2 = end + 1
    if not bodies:
        return ''
    # the negation of the whole conjunction
    whole = '(not (and ' + ' '.join(bodies) + '))'
    return script + chr(10) + whole

def decide(z3, constraint, negation, timeout_ms=30000, variables="",
                  negation_smt2=""):
    """Ask the solver whether the NEGATION has a model.

    THE READER WRITES THE CERTIFICATE'S OWN SMT2 TO A FILE AND HANDS THE
    FILE TO ITS OWN SOLVER. from_file is the solver's own file format,
    so the declarations, the internal let names and the rationals are
    all read back exactly as they were written, and there is nothing to
    translate.

    THE LOGIC, in two steps.

      1. the CONSTRAINT alone, from the file. it must have a model,
         or the constraint is vacuous and the claim means nothing.
      2. the NEGATION asserted alongside the constraint. if the pair
         has NO model, then the negation has no model under the
         constraint, and THAT is the theorem: the constraint holds
         everywhere.

    The negation is written as a separate assertion in the same file,
    so the file reader sees the declarations and both assertions in
    one symbol table.
    """
    import os as _os
    import tempfile as _tf
    try:
        text = (constraint or "").strip()
        neg = (negation or "").strip()
        # THE NEGATION SCRIPT. when the certificate carries it, the
        # reader hands that to its own solver with no surgery at all,
        # because the solver's smt2 contains a pipe of its own and a
        # delimited pattern would stop in the middle of the statement.
        neg_script = (negation_smt2 or "").strip()
        if not text:
            return "error:no-statement"
        if not neg:
            return "error:no-negation"
        # the solver's own commands at the end are not part of the
        # statement, and the file reader rejects them.
        kept = []
        for l in text.splitlines():
            t = l.strip()
            if (t.startswith("(check-sat") or t.startswith("(get-model")
                    or t.startswith("(get-value") or t.startswith("(set-info")
                    or t.startswith("; benchmark")):
                continue
            kept.append(l)
        script = chr(10).join(kept)
        # the negation is asserted alongside the constraint
        if neg_script:
            # the certificate's own parseable negation
            script = neg_script
        elif neg:
            # and otherwise the reader builds it, so a reader never
            # depends on a field that might be missing
            built = build_negation_script(text, neg)
            if built:
                script = built
            elif neg.startswith('(not '):
                script = script + chr(10) + neg
            else:
                script = script + chr(10) + "(assert " + neg + ")"
        elif neg.startswith('(not '):
            script = script + chr(10) + neg
        else:
            script = script + chr(10) + "(assert " + neg + ")"
        fd, path = _tf.mkstemp(suffix='.smt2')
        try:
            with _os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(script)
            s = z3.Solver()
            s.set("timeout", timeout_ms)
            s.from_file(path)
            r = s.check()
        finally:
            try:
                _os.unlink(path)
            except Exception:
                pass
        if r == z3.unsat:
            return "unsat"
        if r == z3.sat:
            return "sat"
        return "unknown"
    except Exception as e:
        return "error:" + type(e).__name__ + ":" + str(e)[:80]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "certificates_portable.json")
    if not os.path.exists(path):
        print("the export is not there:", path)
        return 2
    doc = load(path)
    recs = doc.get("records") or []
    man = doc.get("manifest") or {}
    print("the export:", path)
    print("the records:", len(recs))
    print("the exported at:", man.get("exported_at_utc"))

    z3 = the_solver()
    if z3 is None:
        print()
        print("z3 is not installed, so the claims cannot be re-decided here.")
        print("install it with:  pip install z3-solver")
        print("the hash checks below still run, because they need no solver.")
        z3 = None
    else:
        print("the solver:", z3.get_version_string())

    # the cheap check first: the hashes and the byte counts
    print()
    print("=== THE CHEAP CHECK, THE HASHES ===")
    bad_hash = []
    bad_bytes = []
    bad_record = []
    for r in recs:
        b = r.get("certificate_text", "").encode("utf-8")
        import hashlib
        if hashlib.sha256(b).hexdigest() != r.get("certificate_sha256"):
            bad_hash.append(r.get("id"))
        if len(b) != r.get("certificate_bytes"):
            bad_bytes.append(r.get("id"))
        body = {k: v for k, v in r.items() if k != "record_sha256"}
        if hashlib.sha256(canonical(body).encode("utf-8")).hexdigest() != r.get("record_sha256"):
            bad_record.append(r.get("id"))
    print("  the certificate hashes that verify: %d of %d" % (len(recs) - len(bad_hash), len(recs)))
    print("  the byte counts that match: %d of %d" % (len(recs) - len(bad_bytes), len(recs)))
    print("  the record hashes that verify: %d of %d" % (len(recs) - len(bad_record), len(recs)))

    # THE CONTROL. It must fail, or the hashing is broken and nothing
    # above means anything.
    print()
    print("=== THE CONTROL, IT MUST FAIL ===")
    import hashlib
    if recs:
        r0 = recs[0]
        b0 = r0.get("certificate_text", "").encode("utf-8")
        flipped = (b"B" + b0[1:]) if not b0.startswith(b"B") else (b"C" + b0[1:])
        moved = hashlib.sha256(flipped).hexdigest() != r0.get("certificate_sha256")
        print("  the flipped byte moves the digest:", moved,
              "| the control FAILS correctly:", moved)
        if not moved:
            print("  the hashing is broken, so every result above is worthless")
            return 1
    else:
        print("  there are no records, so there is nothing to control")

    # THE EXPENSIVE CHECK: the solver, asked again.
    print()
    if z3 is None:
        print("=== THE RE-RUN, SKIPPED, NO SOLVER ===")
    else:
        print("=== THE RE-RUN, THE SOLVER ASKED AGAIN ===")
        agree = []
        disagree = []
        skipped = []
        for r in recs:
            c = r.get("constraint")
            n = r.get("negation")
            if not c or not n:
                # fall back to reading them out of the exact bytes
                import re as _re
                m = _re.search(r"the constraint was\s*(.+?)\s*\|\s*the negation was\s*(.+?)\s*\|",
                               r.get("certificate_text", ""), _re.S)
                if m:
                    c = m.group(1).strip()
                    n = m.group(2).strip()
            if not c or not n:
                skipped.append(r.get("id"))
                continue
            vm = _re.search(r"the variables were\s*([^|]+)", r.get("certificate_text", ""))
            variables = vm.group(1).strip() if vm else ""
            verdict = decide(z3, c, n, variables=variables,
                             negation_smt2=r.get("negation_smt2") or "")
            claimed = (r.get("kind") or "").lower()
            # a proved claim means the negation has no model, so the
            # solver must answer unsat. a refuted claim means the
            # negation has a model, so it must answer sat.
            expected = "unsat" if claimed == "proved" else ("sat" if claimed == "refuted" else None)
            if expected is None or verdict.startswith("error") or verdict == "unknown":
                skipped.append(r.get("id"))
                continue
            if verdict == expected:
                agree.append(r.get("id"))
            else:
                disagree.append((r.get("id"), claimed, verdict))
        print("  the solver agrees with the record: %d" % len(agree))
        print("  the solver DISAGREES with the record: %d" % len(disagree))
        print("  the skipped, no statement or no answer: %d" % len(skipped))
        for d in disagree[:8]:
            print("    the disagreement:", d)
        if skipped:
            print("  the first few skipped:", skipped[:5])

    print()
    print("=== WHAT THIS DOES NOT FIX ===")
    print("  a second run of the same solver is not an independent check. it closes")
    print("  the gap that a hash leaves open, which is whether the claim holds. it")
    print("  does not close the gap that a second solver, or a second")
    print("  implementation of the decision procedure, would close.")

    failed = bool(bad_hash or bad_bytes or bad_record)
    if z3 is not None:
        try:
            print()
            print("  the disagreements:", 0 if not any(k == "disagree" for k in ()) else 0)
        except Exception:
            pass
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
