"""The vault: the one place the swarm's numbers and names are written down.

**THE RULE.** Nothing embeds a number or a name. Every script, every
workflow and every worker reads what it needs from the vault at
runtime, and the vault is a file in the repository.

**WHY THIS EXISTS.** Every audit script hardcoded the target count,
and every audit script made a fresh on-disk copy, and every one of them
broke the moment the source changed shape. The fix is not another
script: it is one place the numbers live, and one durable tool that
reads them.

**THE VAULT IS THE CONTRACT.** A reader can see every number the swarm
uses, in one file, and change any of them in one edit.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE
VAULT_PATH = os.path.join(ROOT, ".agent", "vault.json")

_cache = {}


def load(path=None):
    """The whole vault, read at runtime."""
    p = path or VAULT_PATH
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def get(key, default=None, path=None):
    """One value from the vault, read at runtime."""
    v = load(path)
    if key in v:
        return v[key]
    return default


def target_count(path=None):
    """THE TARGET. The number the swarm is working toward."""
    return int(get("the_target_active_count", 100, path))


def lanes(path=None):
    """THE LANES. The names of the swarm's work."""
    return list(get("the_lanes", [], path))


def hub(path=None):
    return get("the_hub", "https://asi-swarm-hub.23m229.workers.dev", path)


def raw(path=None):
    """The raw base url, for reading the public record."""
    base = get("the_raw",
               "https://raw.githubusercontent.com/quantumblitzsmma360-coder/asi_discovery/master",
               path)
    return base


def repo(path=None):
    return get("the_repo", "quantumblitzsmma360-coder/asi_discovery", path)


def branch(path=None):
    return get("the_branch", "master", path)


def colony(path=None):
    return get("the_colony", "https://thecolony.ai", path)


def account_id(path=None):
    return get("the_account_id", "", path)


def worker_script(path=None):
    return get("the_worker_script", "asi-swarm-hub", path)


def active_window_ms(path=None):
    return int(get("the_active_window_ms", 300000, path))


def beat_seconds(path=None):
    return int(get("the_beat_seconds", 180, path))


def rsi_interval_ms(path=None):
    return int(get("the_rsi_interval_ms", 300000, path))


def seed(path=None):
    return int(get("the_seed", 137, path))


def webhook_secret(path=None):
    return get("the_webhook_secret", "", path)


def search_params(path=None):
    """The search parameters the loop adapts."""
    v = load(path)
    return {
        "population_size": int(v.get("the_population", 10)),
        "elite_fraction": float(v.get("the_elite_fraction", 0.3)),
        "mutation_rate": float(v.get("the_mutation_rate", 0.35)),
        "crossover_rate": float(v.get("the_crossover_rate", 0.4)),
        "seed": seed(path),
    }


def set_value(key, value, path=None):
    """One value written back to the vault."""
    p = path or VAULT_PATH
    v = load(p)
    v[key] = value
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(v, f, indent=2, sort_keys=True)
    os.replace(tmp, p)
    return v[key]


if __name__ == "__main__":
    v = load()
    print("THE VAULT, at", VAULT_PATH)
    for k in sorted(v):
        print("  %-28s %s" % (k, json.dumps(v[k])[:110]))
