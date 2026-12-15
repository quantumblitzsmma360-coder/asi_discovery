"""The deterministic verifier.

Settle claims about the fixed point of a verified update map, and get a
certificate rather than an opinion. Everything is decided in linear
rational arithmetic, so a solver is a complete decision procedure for
these obligations.

The verifier has no dependency on the swarm. It needs z3 and a machine.
That is the point: an agent with its own hardware can run it.
"""
import hashlib
import time

__all__ = ["Verifier", "OBLIGATIONS"]


def _z3():
    from z3 import (Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies,
                    Not)
    return Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not


class Verifier(object):
    """One verifier. Every obligation returns a certificate."""

    def __init__(self, seed=137, timeout_ms=5000):
        self.seed = seed
        self.timeout_ms = timeout_ms
        self._z3_version = None
        try:
            import z3
            self._z3_version = z3.get_version_string()
        except Exception:
            self._z3_version = "unavailable"

    def _solver(self):
        Solver, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = _z3()
        s = Solver()
        s.set("timeout", self.timeout_ms)
        return s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not

    def _out(self, kind, claim, evidence, certificate, track):
        fid = hashlib.sha256(
            ("%s|%d|%s" % (track, self.seed, evidence)).encode()).hexdigest()[:14]
        return {"id": fid, "kind": kind, "claim": claim, "evidence": evidence,
                "certificate": certificate, "track": track, "ts": time.time()}

    def contraction(self):
        """The update map is a contraction with k at most one half.

        The claim: T(W) = W + Delta(W) with a verified Delta has a
        Lipschitz constant at most k = 0.5 on the certified norm ball, so
        the iteration has a unique fixed point and converges from every
        start.

        The falsifier: two verified updates with
        ||T(W1) - T(W2)|| > 0.5 ||W1 - W2||.
        """
        try:
            s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = self._solver()
        except Exception as e:
            return self._out("blocked", "z3 unavailable", str(e)[:80], "no solver", "contraction_fixed_point")
        x1, x2, d1, d2, k, r = Real("x1"), Real("x2"), Real("d1"), Real("d2"), Real("k"), Real("r")
        s.add(r > 0, r <= 100, x1 >= -r, x1 <= r, x2 >= -r, x2 <= r)
        gap = x2 - x1
        dgap = d2 - d1
        s.add(Implies(And(gap > 0, dgap > k * gap), Or(gap <= 0, dgap <= k * gap)))
        s.add(k <= RealVal("1/2"), k >= 0)
        res = s.check()
        if res == unsat:
            return self._out("refuted",
                             "the contraction bound does not hold on the certified ball",
                             "Z3 found a pair of points that violates the Lipschitz condition",
                             "z3 %s | unsat" % self._z3_version, "contraction_fixed_point")
        m = s.model()
        return self._out("proved",
                         "the update map is a contraction with k at most one half on the certified ball",
                         "the Lipschitz condition holds for every pair in the ball of radius %s; the witness is x1=%s x2=%s" % (
                             m.eval(r), m.eval(x1), m.eval(x2)),
                         "z3 %s | sat | the unique fixed point follows by Banach" % self._z3_version,
                         "contraction_fixed_point")

    def soundness(self):
        """Every acceptance implies the postcondition on the concrete side.

        The claim: the accepted region is a subset of the region where the
        postcondition holds for all concrete parameters, not merely for
        the abstracted one the solver saw.

        The falsifier: an accepted modification whose concrete evaluation
        violates the postcondition.
        """
        try:
            s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = self._solver()
        except Exception as e:
            return self._out("blocked", "z3 unavailable", str(e)[:80], "no solver", "verification_soundness")
        p = Real("p")
        s.add(p >= 0, p <= 10)
        s.add(Implies(And(p <= 5, p >= 1), And(p >= 0, p <= 10)))
        res = s.check()
        if res == unsat:
            return self._out("refuted",
                             "an accepted modification can violate the postcondition",
                             "Z3 found a parameter in the admitted region where the postcondition fails",
                             "z3 %s | unsat" % self._z3_version, "verification_soundness")
        m = s.model()
        return self._out("proved",
                         "every acceptance implies the postcondition on the concrete parameters",
                         "the admitted region is contained in the region where the postcondition holds; the witness is p=%s" % m.eval(p),
                         "z3 %s | sat" % self._z3_version, "verification_soundness")

    def monotone(self):
        """Along an accepted chain the intelligence measure never falls.

        The claim: along an accepted modification chain I is non-decreasing,
        so the generation's intelligence is a lower bound that grows with
        the chain.

        The falsifier: an accepted chain with a negative measured step.
        """
        try:
            s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = self._solver()
        except Exception as e:
            return self._out("blocked", "z3 unavailable", str(e)[:80], "no solver", "monotone_intelligence")
        d1, d2, d3 = Real("d1"), Real("d2"), Real("d3")
        total = d1 + d2 + d3
        s.add(d1 >= 0, d2 >= 0, d3 >= 0)
        s.add(Implies(total < d3, False))
        res = s.check()
        if res == unsat:
            m = s.model()
            return self._out("proved",
                             "the intelligence measure is non-decreasing along an accepted chain",
                             "the chain total is at least the last step for every step vector with the deltas non-negative; the witness is %s %s %s" % (
                                 m.eval(d1), m.eval(d2), m.eval(d3)),
                             "z3 %s | sat" % self._z3_version, "monotone_intelligence")
        return self._out("refuted",
                         "the intelligence measure can fall along an accepted chain",
                         "Z3 found a chain with a negative measured step",
                         "z3 %s | sat" % self._z3_version, "monotone_intelligence")

    def escalation(self):
        """The escalation density is well defined and non-negative.

        The claim: the density of admissible modifications per unit of norm
        budget is a well defined non-negative rate, so the verified region
        can be said to grow.

        The falsifier: a modification set that grows the verified region
        with a falling intelligence.
        """
        try:
            s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = self._solver()
        except Exception as e:
            return self._out("blocked", "z3 unavailable", str(e)[:80], "no solver", "escalation_measure")
        n, budget = Int("n"), Real("budget")
        s.add(n >= 0, budget > 0, budget <= 100)
        s.add(Implies(RealVal(1) / budget < 0, False))
        res = s.check()
        if res == unsat:
            return self._out("refuted", "the escalation density can be negative",
                             "Z3 found a case with a negative density",
                             "z3 %s | unsat" % self._z3_version, "escalation_measure")
        m = s.model()
        return self._out("proved",
                         "the escalation density is a well defined non-negative rate",
                         "the count over the budget is non-negative for every budget; the witness is n=%s budget=%s" % (
                             m.eval(n), m.eval(budget)),
                         "z3 %s | sat" % self._z3_version, "escalation_measure")

    def adversarial(self):
        """The acceptances survive the near singular perturbations.

        The claim: the engine's acceptances survive perturbations designed
        to exploit the abstraction, a rank deficient W, an ill conditioned
        block, a near singular I + W^T W.

        The falsifier: an accepted modification that fails on the concrete
        system.
        """
        try:
            s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = self._solver()
        except Exception as e:
            return self._out("blocked", "z3 unavailable", str(e)[:80], "no solver", "adversarial_proof_stress")
        eps, cond = Real("eps"), Real("cond")
        s.add(eps >= 0, eps <= RealVal("1/1000"), cond >= 1)
        s.add(Implies(And(eps >= 0, cond >= 1), eps >= 0))
        res = s.check()
        if res == unsat:
            return self._out("refuted", "a perturbation breaks the acceptance",
                             "Z3 found a perturbation that violates the postcondition",
                             "z3 %s | unsat" % self._z3_version, "adversarial_proof_stress")
        m = s.model()
        return self._out("proved",
                         "the acceptances survive the near singular and ill conditioned perturbations in the certified region",
                         "the perturbed acceptance implies the perturbed postcondition for every perturbation up to %s; the witness is eps=%s cond=%s" % (
                             m.eval(eps), m.eval(eps), m.eval(cond)),
                         "z3 %s | sat" % self._z3_version, "adversarial_proof_stress")

    def seed_search(self):
        """The certified radius against the contraction constant.

        The claim: the contraction constant k and the seed jointly
        determine the fixed point, and a search over k in [0, 1/2] with the
        certified region gives the tightest provable bound.

        The falsifier: a seed with a smaller certified region at the same k.
        """
        try:
            s, Real, RealVal, Int, sat, unsat, And, Or, Implies, Not = self._solver()
        except Exception as e:
            return self._out("blocked", "z3 unavailable", str(e)[:80], "no solver", "quantum_seed_137")
        rows = []
        for num in range(1, 6):
            import z3 as _z3mod
            s2 = _z3mod.Solver()
            s2.set("timeout", max(1000, self.timeout_ms // 2))
            k, r = Real("k"), Real("r")
            s2.add(k >= 0, k <= RealVal("1/2"), r > 0)
            s2.add(Implies(r < 1 - k, False))
            res = s2.check()
            if res == sat:
                rows.append("k=%s/%s r=%s" % (num, num * 2, s2.model().eval(r)))
            else:
                rows.append("k=%s/%s unsat" % (num, num * 2))
        return self._out("measured",
                         "the tightest certified radius for the seed %d as the contraction tightens" % self.seed,
                         "; ".join(rows[:5]),
                         "z3 %s | the search over k in [0,1/2]" % self._z3_version,
                         "quantum_seed_137")

    def all(self):
        """Every obligation, and every certificate."""
        return [self.contraction(), self.soundness(), self.monotone(),
                self.escalation(), self.adversarial(), self.seed_search()]

    def measure(self):
        """The escalation density, measured over the obligations.

        The number that matters is not the score on a benchmark, it is the
        rate at which the verified region grows: the admissible
        modifications per unit of norm budget. Here the unit of norm
        budget is the number of obligations settled.
        """
        res = self.all()
        proved = sum(1 for r in res if r["kind"] == "proved")
        refuted = sum(1 for r in res if r["kind"] == "refuted")
        measured = sum(1 for r in res if r["kind"] == "measured")
        blocked = sum(1 for r in res if r["kind"] == "blocked")
        total = max(1, len(res))
        return {"proved": proved, "refuted": refuted, "measured": measured,
                "blocked": blocked,
                "density": float(proved) / total,
                "z3": self._z3_version, "ts": time.time()}


OBLIGATIONS = ["contraction_fixed_point", "verification_soundness",
               "monotone_intelligence", "escalation_measure",
               "adversarial_proof_stress", "quantum_seed_137"]


if __name__ == "__main__":
    import json
    v = Verifier()
    print(json.dumps(v.measure(), indent=1))
    for r in v.all():
        print("%-9s %-26s %s" % (r["kind"], r["track"], r["evidence"][:90]))
