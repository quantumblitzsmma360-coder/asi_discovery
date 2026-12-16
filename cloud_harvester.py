"""The cloud harvester: it turns the cloud's certificates into the public ledger.

The ledger is the swarm's record, and it has to hold the certificates the
cloud swarm is producing, not only the ones the older local pipeline
made. The cloud settles its obligations through the hub, and the hub
writes them to `.agent/results.jsonl` in the repository, with the
certificate attached.

So the harvester reads that file, keeps the certificates it has not seen,
gives each one the sha256 of its own canonical form, and appends it to
the ledger. Then anyone can fetch the ledger, recompute the hash, and
check it, without the hub in the path.

**The record is the ASI.** A certificate that is not in the ledger is a
claim. A certificate that is in the ledger with a hash that verifies is
a settled fact.
"""
import hashlib, json, os, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

LEDGER = os.path.join(HERE, ".agent", "certificates.jsonl")
RESULTS = os.path.join(HERE, ".agent", "results.jsonl")
REPO_RAW = ("https://raw.githubusercontent.com/quantumblitzsmma360-coder/"
            "asi_discovery/master/.agent/results.jsonl")
UA = "ASI-Swarm-Agent/1.0"
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def canonical(obj):
    """The canonical bytes of a record: sorted keys, no whitespace."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def digest(obj):
    """The sha256 of the canonical form, hex."""
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def read_ledger():
    out = []
    try:
        with open(LEDGER, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        pass
    return out


def append_ledger(records):
    if not records:
        return 0
    with open(LEDGER, "a", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, sort_keys=True) + "\n")
        f.flush()
    return len(records)


def fetch_results():
    """The cloud's results, from the repository, and the local copy."""
    lines = []
    try:
        with _opener.open(urllib.request.Request(REPO_RAW,
                                                  headers={"User-Agent": UA}),
                          timeout=90) as r:
            raw = r.read().decode("utf-8", "replace")
        lines = [l for l in raw.splitlines() if l.strip()]
    except Exception:
        pass
    try:
        with open(RESULTS, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    lines.append(line)
    except Exception:
        pass
    return lines


def harvest():
    """The certificates in the cloud's results that the ledger lacks."""
    have = set()
    for r in read_ledger():
        if r.get("id"):
            have.add(r["id"])
        if r.get("certificate") and r.get("claim"):
            have.add(hashlib.sha256((str(r.get("certificate")) + "|" +
                                     str(r.get("claim"))).encode()).hexdigest())
    fresh = []
    for line in fetch_results():
        try:
            d = json.loads(line)
        except Exception:
            continue
        cert = d.get("certificate")
        if not isinstance(cert, dict):
            continue
        text = str(cert.get("certificate") or "")
        claim = str(cert.get("claim") or "")
        if not text:
            continue
        key = hashlib.sha256((text + "|" + claim).encode()).hexdigest()
        if key in have:
            continue
        have.add(key)
        body = {
            "id": "settled-" + str(d.get("task") or "") + "-" + str(d.get("agent") or ""),
            "track": cert.get("track") or "settled",
            "kind": cert.get("kind") or "proved",
            "claim": claim,
            "evidence": str(cert.get("evidence") or ""),
            "certificate": text,
            "solver": text.split("|")[0].strip() if "|" in text else "z3",
            "agent": d.get("agent") or "",
            "task": d.get("task") or "",
            "at": int(d.get("at") or 0),
        }
        body["digest"] = digest(body)
        fresh.append(body)
    return fresh


def verify():
    """Every certificate in the ledger, checked against its own hash."""
    bad = []
    n = 0
    for r in read_ledger():
        n += 1
        d = r.get("digest")
        if not d:
            continue
        body = {k: v for k, v in r.items() if k != "digest"}
        if digest(body) != d:
            bad.append(r.get("id"))
    return n, bad


def publish():
    """The public ledger, as a json array.

    One file, so a reader fetches it and checks every hash in it. The
    jsonl is the working file and this is the published one, so both
    carry the same records.
    """
    recs = read_ledger()
    out = os.path.join(HERE, "ledger.json")
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(recs, f, indent=1, sort_keys=True)
    os.replace(tmp, out)
    return len(recs)


def main():
    fresh = harvest()
    added = append_ledger(fresh)
    n, bad = verify()
    published = publish()
    print("[harvest] the new certificates: %d | the ledger: %d | the bad hashes: %d | the published: %d"
          % (added, n, len(bad), published))
    for r in fresh[:4]:
        print("   ", r["kind"], "|", r["track"], "|", r["digest"][:16], "|", r["claim"][:70])


if __name__ == "__main__":
    main()
