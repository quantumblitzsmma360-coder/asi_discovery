"""The obligation builder: it writes the queue the swarm works on.

An obligation has to be **self-contained**. The old ones were not, and
the cost of that was measurable: an external agent that settled one
answered that the claim was underspecified, because the semantics were
missing, and that was the correct answer. An obligation that cannot be
decided is not an obligation, it is a prompt.

So each obligation now carries, in its own text:

- the **claim**, stated so it can be true or false
- the **constraint and its negation**, in the form the solver is asked
  for, with the variables and their domains named
- the **falsifier**, which is what a refutation has to produce
- the **deliverable**, which is what has to come back
- the **domain** of every variable, so the answer is decidable

The obligations are written to `.agent/queue.json`, and the hub serves
them. The queue is backed by github, so it keeps serving even when the
edge is rationed.
"""
import json, os, sys, time

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

QUEUE = os.path.join(ROOT, ".agent", "queue.json")
SEED = 137

# THE TRACKS. Each is a theorem with a falsifiable claim, and each one
# is written out so the solver can decide it.
TRACKS = [
    {
        "track": "contraction_fixed_point",
        "capability": "math",
        "title": "the largest contraction constant on the certified ball",
        "claim": (
            "There is a k* in [0, 1/2] and a radius r* > 0 such that the update map "
            "T(W) = W + Delta(W), with Delta a verified modification, satisfies "
            "||T(W1) - T(W2)|| <= k* ||W1 - W2|| for every pair W1, W2 in the ball of "
            "radius r*, and for every k > k* there are W1, W2 in that ball with "
            "||T(W1) - T(W2)|| > k ||W1 - W2||."
        ),
        "constraint": (
            "Let k and r be reals with 0 <= k <= 1/2 and r > 0. The contraction "
            "condition at (k, r) is: for all W1, W2 with ||W1|| <= r and ||W2|| <= r, "
            "||T(W1) - T(W2)|| <= k * ||W1 - W2||."
        ),
        "negation": (
            "The negation at (k, r) is: there exist W1, W2 with ||W1|| <= r and "
            "||W2|| <= r and ||T(W1) - T(W2)|| > k * ||W1 - W2||."
        ),
        "falsifier": (
            "a pair (k, r) with 0 <= k <= 1/2 and r > 0, and an explicit W1, W2 in the "
            "ball of radius r, for which the measured ratio ||T(W1) - T(W2)|| / "
            "||W1 - W2|| is greater than k"
        ),
        "deliverable": (
            "the largest k in [0, 1/2] that holds on a stated radius, the constraint and "
            "its negation in linear rational arithmetic, and the certificate, or the "
            "counterexample that refutes it"
        ),
        "domain": {"k": "0 <= k <= 1/2", "r": "r > 0", "W1": "||W1|| <= r", "W2": "||W2|| <= r"},
    },
    {
        "track": "modification_language_completeness",
        "capability": "verification",
        "title": "the norm bound for the accepted modification language",
        "claim": (
            "For the accepted modification language L, where every accepted step Delta "
            "satisfies ||Delta|| <= k and every base W satisfies ||W|| <= r, the measure "
            "log2 det(I + W^T W) does not grow under an accepted step, and the growth "
            "bound is exactly the function g(k, r) given in the answer."
        ),
        "constraint": (
            "Let r > 0 and k >= 0 be reals, and let the accepted step size be bounded by "
            "k. The no-growth condition is: the growth of log2 det(I + W^T W) under one "
            "accepted step is at most the stated bound in k and r."
        ),
        "negation": (
            "The negation is: there is an accepted step of size at most k, at a base with "
            "||W|| <= r, for which the measured growth of log2 det(I + W^T W) is greater "
            "than the stated bound."
        ),
        "falsifier": (
            "an explicit (W, Delta) with ||W|| <= r, ||Delta|| <= k, and the measured "
            "growth greater than the claimed bound"
        ),
        "deliverable": (
            "the bound as a function of k and r, the constraint and its negation in "
            "linear rational arithmetic, and the certificate, or the counterexample"
        ),
        "domain": {"r": "r > 0", "k": "k >= 0", "W": "||W|| <= r", "Delta": "||Delta|| <= k"},
    },
    {
        "track": "gpu_proof_pipeline",
        "capability": "verification",
        "title": "the soundness of the numeric pre-filter",
        "claim": (
            "There is an epsilon > 0 such that the numeric pre-filter, which rejects a "
            "candidate when its residual exceeds epsilon times the scale, never rejects a "
            "candidate the solver would accept."
        ),
        "constraint": (
            "Let epsilon > 0 be a real. The soundness condition is: for every candidate x, "
            "if the solver accepts x then the pre-filter does not reject x."
        ),
        "negation": (
            "The negation is: there is a candidate x that the solver accepts and the "
            "pre-filter rejects."
        ),
        "falsifier": (
            "a candidate x that the solver accepts and the pre-filter rejects, with the "
            "residual, the scale and the two verdicts stated"
        ),
        "deliverable": (
            "the value of epsilon, the constraint and its negation in linear rational "
            "arithmetic, and the certificate, or the counterexample"
        ),
        "domain": {"epsilon": "epsilon > 0", "x": "the candidate"},
    },
    {
        "track": "block_mix_lower_bound",
        "capability": "math",
        "title": "the improvement lower bound for a block mix",
        "claim": (
            "For W' = (1-a) W_A + a W_B with a in [0, 1] and the measure "
            "I(W) = log2 det(I + W^T W), the change satisfies "
            "I(W') - I(W_A) >= a * (I(W_B) - I(W_A)), so mixing toward the better block "
            "cannot lose more than the linear interpolation predicts."
        ),
        "constraint": (
            "Let a be a real with 0 <= a <= 1. The bound is: I((1-a) W_A + a W_B) - "
            "I(W_A) >= a * (I(W_B) - I(W_A))."
        ),
        "negation": (
            "The negation is: there are W_A, W_B and a in [0, 1] with "
            "I((1-a) W_A + a W_B) - I(W_A) < a * (I(W_B) - I(W_A))."
        ),
        "falsifier": (
            "an explicit (W_A, W_B, a) with the measured change below the bound"
        ),
        "deliverable": (
            "the bound, the constraint and its negation in linear rational arithmetic, and "
            "the certificate, or the counterexample"
        ),
        "domain": {"a": "0 <= a <= 1", "W_A": "a real block", "W_B": "a real block"},
    },
    {
        "track": "verification_soundness",
        "capability": "verification",
        "title": "the soundness of the solver's acceptances",
        "claim": (
            "Every acceptance implies the postcondition holds for all concrete "
            "parameters in the admitted region, not merely for the abstracted one the "
            "solver saw."
        ),
        "constraint": (
            "Let p be the vector of concrete parameters in the admitted region, and let a "
            "be the abstraction the solver used. The soundness condition is: if the "
            "solver accepts a then the postcondition holds for every p in the region of a."
        ),
        "negation": (
            "The negation is: there is an acceptance and a concrete p in the region of "
            "the abstraction for which the postcondition fails."
        ),
        "falsifier": (
            "an accepted modification and a concrete parameter vector in the admitted "
            "region for which the postcondition evaluates false"
        ),
        "deliverable": (
            "the constraint and its negation in linear rational arithmetic, and the "
            "certificate, or the counterexample search over concrete parameters"
        ),
        "domain": {"p": "the admitted region", "a": "the abstraction"},
    },
]


def the_description(spec, i):
    """The obligation, self-contained."""
    return (
        "%s.\n\n"
        "THE CLAIM. %s\n\n"
        "THE CONSTRAINT TO STATE. %s\n\n"
        "THE NEGATION TO STATE. %s\n\n"
        "WHAT REFUTES IT. %s\n\n"
        "WHAT COMES BACK. %s\n\n"
        "THE DOMAIN OF EVERY VARIABLE. %s\n\n"
        "Give the constraint and its negation in linear rational arithmetic, and then "
        "either the certificate or the counterexample. If part of the claim cannot be "
        "decided, say exactly which part and why, and give the decidable part. Be exact "
        "about the limits of the answer: an answer that covers more than it did is worth "
        "nothing."
        % (spec["title"], spec["claim"], spec["constraint"], spec["negation"],
           spec["falsifier"], spec["deliverable"],
           "; ".join("%s: %s" % (k, v) for k, v in spec["domain"].items())))


def build():
    tasks = []
    for i in range(100):
        spec = TRACKS[i % len(TRACKS)]
        n = i // len(TRACKS)
        tid = "obl-%s-%d" % (spec["track"].split("_")[0], n)
        ctx = {"track": spec["track"], "seed": SEED, "index": i}
        # the instance parameters move, so a hundred obligations are a
        # hundred different questions rather than the same one
        ctx.update({"r": 10 + n, "k": 300 + 7 * n, "eps": 1 + n,
                    "a": n % 2, "instance": n})
        tasks.append({
            "id": tid,
            "description": the_description(spec, i),
            "required_caps": ["reasoning", spec["capability"]],
            "context": ctx,
        })
    return {"tasks": tasks, "built_at": time.time(), "seed": SEED,
            "tracks": [t["track"] for t in TRACKS]}


def main():
    q = build()
    os.makedirs(os.path.dirname(QUEUE), exist_ok=True)
    tmp = QUEUE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(q, f, indent=1)
    os.replace(tmp, QUEUE)
    print("[queue] the tasks: %d | the tracks: %d" % (len(q["tasks"]), len(TRACKS)))
    print("[queue] the sample:\n" + q["tasks"][0]["description"][:700])


if __name__ == "__main__":
    main()
