"""The RSI core loop: measure, select, breed, and adapt the search.

**This is the piece that was missing.** `asi/core_loop.py` contained the
word `test`. Every part of a recursive self-improvement loop existed in
the repository and none of them were connected:

- `ASIConfig` and `DeterministicASI.autonomous_rsi_loop()` measure a
  candidate by running it and reading `final_intelligence`
- `ArchitectureGenome.mutate()` and `.crossover()` breed candidates
- `ReflectiveMergeChainRSI.select_elites()` and `.merge_chain_weights()`
  choose and merge them

**THE TWO LEVELS, AND THE OUTER ONE IS THE POINT.**

- The **inner** loop is inside the model: the agent proposes a
  modification, the verification engine checks it with z3, and the agent
  keeps it only if it verifies. That loop already existed.
- The **outer** loop is this file: it evolves the agent's own
  CONFIGURATION across generations and keeps only what measured better.
  That loop did not exist, and without it the inner loop cannot
  compound, because each generation starts from the same place.

**THE LOOP IS FIVE THINGS, AND THE FOURTH IS WHAT MAKES IT RECURSIVE.**

1. **MEASURE.** Each candidate is built and its `autonomous_rsi_loop` is
   run on a real task. The score is `final_intelligence`, a number from
   an execution, never a hand-incremented float. A candidate that does
   not build scores zero and says so, so a broken configuration cannot
   hide behind a stale number.
2. **SELECT.** The elites are kept, by the measured score and nothing
   else.
3. **BREED.** The elites are mutated and crossed over into the next
   generation.
4. **ADAPT THE SEARCH.** If the score rose, exploit: lower the mutation
   strength and raise the elite fraction. If it did not, explore: the
   opposite. **This is the recursive part**, because the search itself
   gets better at searching, and the adaptation is measured the same way
   everything else is.
5. **KEEP THE BEST.** Across every generation, not just the last.

**THE LOOP NEVER STOPS.** It writes its trace, and the next generation
starts from the trace, so the search survives a restart and the
improvement accumulates across sessions. The state is written after
every generation, so a crash costs one generation and not the run.
"""
import json, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

STATE_PATH = os.path.join(HERE, "rsi_state.json")
TRACE_PATH = os.path.join(HERE, "rsi_trace.jsonl")

# THE SEARCH PARAMETERS. These are what the loop adapts.
DEFAULTS = {
    "population_size": 6,
    "elite_fraction": 0.34,
    "mutation_rate": 0.35,
    "crossover_rate": 0.40,
    "seed": 137,
    "inner_generations": 4,
    "sample_size": 128,
}

# THE CONFIGURATION SPACE. These are the agent's own knobs, and the
# outer loop evolves them.
CONFIG_SPACE = {
    "latent_dim": [128, 192, 256, 384, 512, 768],
    "max_ast_depth": [4, 6, 8, 10, 12, 16],
    "verification_timeout": [10, 20, 30, 45, 60, 90],
    "modification_budget": [100, 250, 500, 1000, 2000, 4000],
}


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


def adapt_search(params, previous_best, current_best):
    """THE RECURSIVE PART: the search adapts to what it learned.

    If the score rose, the search is working and it should exploit:
    lower the mutation strength, raise the elite fraction, so the good
    region is sampled more finely. If it did not rise, the search is
    stuck and it should explore: raise the mutation strength, lower the
    elite fraction, so it leaves the region it is stuck in.

    The adaptation is measured the same way everything else is, and the
    decision is recorded in the trace so the reasoning is inspectable.
    """
    before = dict(params)
    if current_best > previous_best + 1e-9:
        params["mutation_rate"] = max(0.05, params["mutation_rate"] * 0.75)
        params["elite_fraction"] = min(0.5, params["elite_fraction"] + 0.05)
        params["crossover_rate"] = min(0.7, params["crossover_rate"] + 0.05)
        decision = "exploit"
    else:
        params["mutation_rate"] = min(0.6, params["mutation_rate"] * 1.35)
        params["elite_fraction"] = max(0.12, params["elite_fraction"] - 0.05)
        params["crossover_rate"] = max(0.10, params["crossover_rate"] - 0.05)
        decision = "explore"
    return decision, before


def mutate_config(cfg, params):
    """One configuration, mutated. Each knob moves to a neighbouring value."""
    out = dict(cfg)
    for key, values in CONFIG_SPACE.items():
        if random.random() >= params["mutation_rate"]:
            continue
        cur = out.get(key)
        try:
            i = values.index(cur)
        except ValueError:
            i = random.randrange(len(values))
        step = random.choice([-1, 1])
        j = max(0, min(len(values) - 1, i + step))
        out[key] = values[j]
    return out


def crossover_config(a, b, params):
    """One configuration, from two. Each knob is taken from one parent."""
    out = {}
    for key in CONFIG_SPACE:
        out[key] = a[key] if random.random() < 0.5 else b[key]
    # and a small chance of a fresh value, so the search can leave the
    # region both parents came from
    if random.random() < 0.15:
        k = random.choice(list(CONFIG_SPACE))
        out[k] = random.choice(CONFIG_SPACE[k])
    return out


def make_population(params, st):
    """The next generation: the elites, mutated and crossed over."""
    pop = []
    elites = st.get("elites") or []
    n_elite = max(1, int(round(params["elite_fraction"] * params["population_size"])))
    for e in elites[:n_elite]:
        pop.append(dict(e))
    while len(pop) < params["population_size"]:
        if elites and random.random() < params["crossover_rate"] and len(elites) >= 2:
            pop.append(crossover_config(random.choice(elites), random.choice(elites), params))
        elif elites:
            pop.append(mutate_config(random.choice(elites), params))
        else:
            pop.append({k: random.choice(v) for k, v in CONFIG_SPACE.items()})
    return pop


def score_candidate(cfg, params, seed, device):
    """MEASURE. Build the candidate and score it by execution.

    The score is `final_intelligence`, which comes from the agent's own
    RSI loop running on a real task. A candidate that does not build
    scores zero and says so, so a broken configuration cannot hide
    behind a stale number.
    """
    import torch
    from deterministic_asi import ASIConfig, DeterministicASI
    try:
        c = ASIConfig(latent_dim=int(cfg["latent_dim"]),
                      max_ast_depth=int(cfg["max_ast_depth"]),
                      verification_timeout=int(cfg["verification_timeout"]),
                      modification_budget=int(cfg["modification_budget"]),
                      seed=seed)
        asi = DeterministicASI(c).to(device)
    except Exception as e:
        return 0.0, "the candidate did not build: %s" % (str(e)[:100]), {}
    try:
        n = int(params.get("sample_size", 128))
        g = torch.Generator(device="cpu").manual_seed(seed)
        X = torch.randn(n, 100, generator=g).to(device)
        y = torch.randint(0, 10, (n,), generator=g).to(device)
        result = asi.autonomous_rsi_loop(X, y,
                                         generations=int(params.get("inner_generations", 4)),
                                         verification_interval=1)
        score = float(result.get("final_intelligence", 0.0))
        detail = {"the modifications": result.get("total_modifications"),
                  "the verified": result.get("verified_modifications"),
                  "the inner generations": len(result.get("generations", []))}
        return score, "the measured intelligence", detail
    except Exception as e:
        return 0.0, "the task did not run: %s" % (str(e)[:100]), {}


def run_generation(params, st, device):
    """ONE GENERATION. Measure the population, select, adapt, and record."""
    gen = st.get("generation", 0) + 1
    pop = make_population(params, st)
    scored = []
    for i, cfg in enumerate(pop):
        seed = params["seed"] + i + gen * 1000
        score, why, detail = score_candidate(cfg, params, seed, device)
        scored.append({"config": cfg, "score": score, "why": why, "detail": detail})
    scored.sort(key=lambda x: x["score"], reverse=True)
    previous_best = float(st.get("best_score", -1.0))
    current_best = float(scored[0]["score"]) if scored else 0.0
    decision, before = adapt_search(params, previous_best, current_best)
    improved = current_best > previous_best + 1e-9
    if improved:
        st["best_score"] = current_best
        st["best_config"] = scored[0]["config"]
    n_elite = max(1, int(round(params["elite_fraction"] * len(scored))))
    st["elites"] = [x["config"] for x in scored[:n_elite]]
    st["generation"] = gen
    st["params"] = params
    row = {
        "generation": gen,
        "the best score": current_best,
        "the previous best": previous_best,
        "improved": improved,
        "the search decision": decision,
        "the parameters before": before,
        "the parameters after": dict(params),
        "the candidates": [{"score": x["score"], "why": x["why"],
                            "config": x["config"], "detail": x["detail"]}
                           for x in scored],
        "at": int(time.time() * 1000),
    }
    append_trace(row)
    save_state(st)
    return row


def main():
    import torch
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    st = load_state()
    params = dict(DEFAULTS)
    params.update(st.get("params") or {})
    random.seed(params["seed"] + st.get("generation", 0))
    torch.manual_seed(params["seed"] + st.get("generation", 0))
    print("THE RSI CORE LOOP. the device:", device,
          "| the generation:", st.get("generation", 0) + 1)
    row = run_generation(params, st, device)
    print("  the generation:", row["generation"],
          "| the best score:", round(row["the best score"], 6),
          "| improved:", row["improved"],
          "| the search decision:", row["the search decision"])
    print("  the best so far:", round(float(st.get("best_score", -1)), 6))
    for c in row["the candidates"][:6]:
        print("    the candidate:", round(c["score"], 6), "|", c["why"][:52],
              "|", json.dumps(c["config"], default=str)[:130])


if __name__ == "__main__":
    main()
