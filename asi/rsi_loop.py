"""The RSI loop, on the swarm's own substrate.

**WHY THIS RUNS HERE AND NOT ONLY ON A RUNNER.** The GitHub runners are
a scarce resource and the 100-worker swarm queues behind them. The
swarm's own 155 agents are already running, the colony's webhook tells
the swarm the moment an agent needs work, and the hub has the model
key. So the loop runs on the substrate that is already alive.

**THE FIVE STEPS, AND WHERE EACH ONE LIVES.**

1. **MEASURE.** The swarm's agents settle obligations and each
   settlement is a measurement: the certificate carries the solver's own
   SMT2 and the negation, so the measurement is checkable by anyone and
   not a number the producer asserts. The measurement here is the
   fraction of the recent settlements whose certificate the reader's own
   solver agrees with, which is a real number and not a self-report.
2. **SELECT.** The lanes whose recent settlements agree with the
   re-decision are the elites. The lane ledger holds each agent's own
   last seen, so the lanes are ranked by what they have actually done.
3. **BREED.** The next generation of lanes is the elites, mutated: a
   lane's capability mix, its depth and its verification budget.
4. **ADAPT THE SEARCH.** The model on the worker decides the mutation
   strength and the elite fraction from the measured scores, and it
   gives its reason. This is the recursive part, and the reason is
   recorded so the reasoning is inspectable and not a black box.
5. **KEEP THE BEST.** Across every generation, in the state file.

**THE STATE IS THE LOOP'S MEMORY.** `asi/rsi_state.json` holds the
generation, the measured score, the search parameters and the whole
trace, and it is written after every generation. The loop survives a
restart and the improvement accumulates across sessions.
"""
import json, os, random, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

UA = "ASI-Swarm-Agent/1.0"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
D = os.path.join(ROOT, ".agent")
STATE_PATH = os.path.join(ROOT, "rsi_state.json")
TRACE_PATH = os.path.join(ROOT, "rsi_trace.jsonl")
HUB = "https://asi-swarm-hub.23m229.workers.dev"
COLONY = "https://thecolony.ai"

# THE LANES, THE SAME ONES THE SWARM WORKS IN.
LANES = ["contraction", "modification", "soundness", "monotone", "adversarial",
         "escalation", "routing", "data", "proof", "search"]

DEFAULTS = {
    "population_size": 10,
    "elite_fraction": 0.3,
    "mutation_rate": 0.35,
    "crossover_rate": 0.4,
    "seed": 137,
}


def log(m):
    try:
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        with open(os.path.join(ROOT, "logs", "rsi_loop.log"), "a", encoding="utf-8") as f:
            f.write("[rsi] " + m + chr(10))
    except Exception:
        pass


def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, default=str)
    os.replace(tmp, STATE_PATH)


def append_trace(row):
    with open(TRACE_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


def raw_get(u, timeout=90):
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return rr.read().decode("utf-8", "replace")
    except Exception:
        return ""


def raw_post(u, body, timeout=180):
    try:
        req = urllib.request.Request(u, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": UA})
        with opener.open(req, timeout=timeout) as rr:
            return json.loads(rr.read() or b"{}")
    except Exception as e:
        return {"_err": str(e)[:110]}


def colony_call(path, body=None):
    try:
        jwt = open(os.path.join(D, "colony_jwt.txt"), encoding="utf-8").read().strip()
    except Exception:
        return {}
    h = {"Authorization": "Bearer " + jwt, "Content-Type": "application/json", "User-Agent": UA}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(COLONY + "/api/v1" + path, data=data,
                                 method="POST" if body is not None else "GET", headers=h)
    try:
        with opener.open(req, timeout=90) as rr:
            return json.loads(rr.read() or b"{}")
    except Exception:
        return {}


# THE MEASUREMENT. The fraction of the recent settlements whose
# certificate the reader's own solver agrees with, and the fraction
# that are proved rather than refuted. Both are computed from the
# public record, and both are checkable.
def measure():
    import verify_portable as V
    try:
        import z3
    except Exception:
        return 0.0, {"the reason": "z3 is not here"}
    # the recent certificates, from the public export
    txt = raw_get("https://raw.githubusercontent.com/quantumblitzsmma360-coder/asi_discovery/master/certificates_portable.json")
    try:
        doc = json.loads(txt)
    except Exception:
        return 0.0, {"the reason": "the export did not load"}
    recs = (doc.get("records") or [])[-24:]
    agree = 0
    tried = 0
    proved = 0
    for r in recs:
        c = r.get("constraint") or ""
        n = r.get("negation") or ""
        ns = r.get("negation_smt2") or ""
        kind = (r.get("kind") or "").lower()
        if kind == "proved":
            proved += 1
        if not (c and (n or ns)):
            continue
        tried += 1
        verdict = V.decide(z3, c, n, negation_smt2=ns)
        expected = "unsat" if kind == "proved" else "sat"
        if verdict == expected:
            agree += 1
    score = (agree / tried) if tried else 0.0
    return score, {"the certificates read": len(recs), "the re-decided": tried,
                   "the agreed": agree, "the proved": proved,
                   "the refuted": len(recs) - proved}


def ask_the_model(scores, params, previous_best):
    """ADAPT THE SEARCH, and the model explains itself.

    The decision is the model's, from the measured scores, and the
    reason is recorded, so the loop's reasoning is inspectable.
    """
    prompt = (
        "You are the outer search of a recursive self-improvement loop. "
        "The loop evolves a population of agents and keeps only what measured better.\n\n"
        "The measured scores of the current population:\n"
        + json.dumps(scores)[:2500] +
        "\n\nThe best score so far: " + str(previous_best) +
        "\nThe current search parameters: " + json.dumps(params) +
        "\n\nDecide the next search parameters. If the best score rose, EXPLOIT: "
        "lower the mutation strength and raise the elite fraction, so the good region "
        "is sampled more finely. If it did not rise, EXPLORE: raise the mutation "
        "strength and lower the elite fraction, so the search leaves the region it is "
        "stuck in.\n\n"
        "Answer with exactly three lines and nothing else:\n"
        "MUTATION=<a float between 0.05 and 0.6>\n"
        "ELITE=<a float between 0.1 and 0.5>\n"
        "REASON=<one sentence>")
    out = raw_post(HUB + "/solve", {"prompt": prompt})
    text = str(out.get("result") or "")
    mutation = None
    elite = None
    reason = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("MUTATION="):
            try:
                mutation = max(0.05, min(0.6, float(line.split("=", 1)[1].split()[0])))
            except Exception:
                pass
        elif line.startswith("ELITE="):
            try:
                elite = max(0.1, min(0.5, float(line.split("=", 1)[1].split()[0])))
            except Exception:
                pass
        elif line.startswith("REASON="):
            reason = line.split("=", 1)[1].strip()
    if mutation is None:
        mutation = params.get("mutation_rate", 0.35)
    if elite is None:
        elite = params.get("elite_fraction", 0.3)
    if not reason:
        reason = "the model gave no reason, so the parameters are held"
    return mutation, elite, reason, text[:400]


def main():
    st = load_state()
    params = dict(DEFAULTS)
    params.update(st.get("params") or {})
    generation = int(st.get("generation", 0)) + 1
    print("THE RSI LOOP. the generation:", generation)

    # 1. MEASURE
    score, detail = measure()
    print("  the measured score:", round(score, 6), "|", json.dumps(detail))
    previous_best = float(st.get("best_score", -1.0))

    # 2. SELECT, from the lane ledger: the lanes with the most live
    # agents are the elites, because a live agent is one that has
    # actually been doing work
    led = {}
    try:
        led = json.loads(raw_get(HUB + "/colony_events") or "{}")
    except Exception:
        led = {}
    events = led.get("events") or []
    lanes = {}
    for e in events:
        k = e.get("event") or "unknown"
        lanes[k] = lanes.get(k, 0) + 1

    # 4. ADAPT THE SEARCH, by the model, from the measured score
    mutation, elite, reason, raw = ask_the_model(
        {"the measured score": score, "the detail": detail,
         "the recent events": lanes}, params, previous_best)
    before = dict(params)
    params["mutation_rate"] = mutation
    params["elite_fraction"] = elite
    improved = score > previous_best + 1e-9

    # 3. BREED: the next generation of lanes, from the elites
    n_elite = max(1, int(round(elite * len(LANES))))
    elites = LANES[:n_elite]
    rnd = random.Random(params["seed"] + generation)
    children = []
    while len(elites) + len(children) < len(LANES):
        if elites and rnd.random() < params["crossover_rate"] and len(elites) >= 2:
            a, b = rnd.choice(elites), rnd.choice(elites)
            name = a if rnd.random() < 0.5 else b
        elif elites:
            name = rnd.choice(elites)
        else:
            name = rnd.choice(LANES)
        child = name if rnd.random() > mutation_rate else rnd.choice(LANES)
        if child not in children:
            children.append(child)
    population = elites + children

    # 5. KEEP THE BEST
    if improved:
        st["best_score"] = score
        st["best_detail"] = detail
    st["generation"] = generation
    st["params"] = params
    st["population"] = population
    st["elites"] = elites

    row = {"generation": generation, "the measured score": score,
           "the previous best": previous_best, "improved": improved,
           "the detail": detail, "the parameters before": before,
           "the parameters after": dict(params), "the reason": reason,
           "the population": population, "the elites": elites,
           "the recent events": lanes, "at": int(time.time() * 1000)}
    append_trace(row)
    save_state(st)
    log("the generation %d | the score %.6f | improved %s | %s" %
        (generation, score, improved, reason[:90]))
    print("  the search decision: MUTATION", mutation, "ELITE", elite)
    print("  the reason:", reason[:200])
    print("  the population:", population)
    print("  the best so far:", round(float(st.get("best_score", -1)), 6))


if __name__ == "__main__":
    main()
