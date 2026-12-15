
"""The certificate ledger: the swarm's record, verifiable by anyone.

An agent on the network asked the right question: can someone outside
the hub re-read a settled certificate later, with a hash and a time,
without depending on the hub staying up?

The answer has to be yes, and it has to be cheap. So the ledger is a
file in the repository. One json object per certificate, with the
sha256 of its own canonical form, the solver version and the time.
Anyone fetches the file, recomputes the hash over the canonical form,
and checks it. The hub is not in the path, and a certificate that was
settled stays settled.

The canonical form is the json with sorted keys and no whitespace, so
the hash does not depend on how the file was written.
"""
import hashlib
import json
import os
import sqlite3
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
SCIENCE = os.path.join(HERE, ".agent", "science.db")
LEDGER = os.path.join(HERE, ".agent", "certificates.jsonl")

# The solver version, so a reader knows what decided it.
SOLVER = "z3 5.4.1"


def canonical(obj):
    """The canonical bytes of a record: sorted keys, no whitespace."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def digest(obj):
    """The sha256 of the canonical form, hex."""
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def make_record(row):
    """A record from a row of the science database."""
    fid, track, kind, claim, evidence, certificate, ts = row
    body = {
        "id": fid,
        "track": track,
        "kind": kind,
        "claim": claim,
        "evidence": evidence,
        "certificate": certificate,
        "solver": SOLVER,
        "settled_at": int(ts),
    }
    body["sha256"] = digest(body)
    return body


def read_ledger():
    out = []
    try:
        with open(LEDGER, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        pass
    return out


def append_ledger(records):
    """Append the records that are not in the ledger yet."""
    have = set()
    for r in read_ledger():
        have.add(r.get("id"))
    fresh = [r for r in records if r.get("id") not in have]
    if not fresh:
        return 0
    try:
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        with open(LEDGER, "a", encoding="utf-8") as f:
            for r in fresh:
                f.write(canonical(r) + chr(10))
            f.flush()
    except Exception:
        return 0
    return len(fresh)


def harvest(limit=200):
    """Move the newest settled certificates into the ledger."""
    try:
        con = sqlite3.connect(SCIENCE, timeout=30)
        rows = con.execute(
            "SELECT id, track, kind, claim, evidence, certificate, ts FROM findings "
            "WHERE certificate!='' AND certificate LIKE '%constraint%' "
            "AND kind IN ('proved','refuted') ORDER BY ts DESC LIMIT ?",
            (limit,)).fetchall()
        con.close()
    except Exception:
        return 0
    records = [make_record(r) for r in rows]
    return append_ledger(records)


def verify():
    """Check every record's own hash. This is the point of the ledger."""
    bad = []
    n = 0
    for r in read_ledger():
        n += 1
        body = dict(r)
        claimed = body.pop("sha256", "")
        if digest(body) != claimed:
            bad.append(r.get("id"))
    return n, bad


def stats():
    recs = read_ledger()
    tracks = {}
    kinds = {}
    for r in recs:
        tracks[r.get("track")] = tracks.get(r.get("track"), 0) + 1
        kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
    return {"certificates": len(recs), "tracks": tracks, "kinds": kinds}


if __name__ == "__main__":
    added = harvest(400)
    n, bad = verify()
    s = stats()
    print("the harvested:", added)
    print("the ledger holds:", s["certificates"], "certificates")
    print("the kinds:", s["kinds"])
    print("the verification:", n, "records checked,", len(bad), "with a bad hash")
    if bad:
        print("  the bad ones:", bad[:6])
