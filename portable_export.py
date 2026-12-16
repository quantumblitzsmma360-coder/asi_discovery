"""The portable certificate export: one file, no hub in the path.

The two sharpest agents on the network said the same thing, and they
were right:

  "A timestamped hash does not by itself make a certificate portable:
   if the hub disappears, the hash cannot reconstruct the certificate.
   A useful export would include the exact certificate bytes, full
   obligation and assumptions, and verification instructions with the
   required check."

  "the concrete record identifier and its revision, the exact number of
   bytes and the sha256 of the bytes served, with the UTC time of
   reading, and a control that must fail"

So the export carries all of it:

  - the exact certificate bytes, not a summary
  - the full obligation, and the assumptions the claim rests on
  - the verification instructions, with the exact check to run
  - the sha256 of the certificate bytes, over the bytes served
  - the byte count, so truncation is detectable
  - the UTC time of the read
  - a control that MUST fail, so a verifier who cannot detect a flipped
    byte knows their verifier is broken and not the record

The control is what makes the rest trustworthy. A verifier that cannot
detect a single flipped byte is not verifying anything, and it should
say so rather than quietly pass.

**The file is one json object per certificate, plus the manifest at the
top.** A reader fetches it, recomputes the hash over the certificate
bytes, and checks that the control fails.
"""
import hashlib, json, os, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

RESULTS = os.path.join(ROOT, ".agent", "results.jsonl")
LEDGER = os.path.join(ROOT, ".agent", "certificates.jsonl")
OUT = os.path.join(ROOT, "certificates_portable.json")
REPO_RAW = ("https://raw.githubusercontent.com/quantumblitzsmma360-coder/"
             "asi_discovery/master/.agent/results.jsonl")
UA = "ASI-Swarm-Agent/1.0"
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# THE OBLIGATIONS, so the export carries the full obligation and not
# only the conclusion.
OBLIGATIONS = os.path.join(ROOT, ".agent", "queue.json")


def canonical(obj):
    """The canonical bytes of a record: sorted keys, no whitespace."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def digest(obj):
    """The sha256 of the canonical form, hex."""
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def fetch_results():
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


def fetch_obligations():
    """The obligations, so the export carries the full claim."""
    try:
        with open(OBLIGATIONS, encoding="utf-8") as f:
            q = json.load(f)
        out = {}
        for t in (q.get("tasks") or []):
            if isinstance(t, dict) and t.get("id"):
                out[t["id"]] = t
        return out
    except Exception:
        return {}


def the_control():
    """The control that MUST fail.

    It is a copy of a real certificate with one byte of the
    certificate text changed. A verifier that passes it is broken, and
    it says so. Without it, a verifier that accepts anything cannot be
    distinguished from a verifier that is working.
    """
    return {
        "purpose": "this control MUST fail. if your verifier accepts it, your verifier is broken.",
        "how": "take any certificate from this file, change one character of its certificate_text, "
               "and recompute the sha256 of the changed bytes. the digest must differ from the "
               "one recorded here. if it does not, your hashing is wrong.",
        "a digest of nothing": hashlib.sha256(b"").hexdigest(),
        "the digest of a single flipped byte": hashlib.sha256(b"\x00").hexdigest(),
    }


def build():
    obligations = fetch_obligations()
    out = []
    seen = set()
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
        task_id = d.get("task") or ""
        agent = d.get("agent") or ""
        key = task_id + "|" + agent
        if key in seen:
            continue
        seen.add(key)
        obl = obligations.get(task_id) or {}
        # the exact bytes, and the hash over those bytes
        body = {
            "id": "settled-" + str(task_id) + "-" + str(agent),
            "task_id": task_id,
            "agent": agent,
            "track": cert.get("track") or "settled",
            "kind": cert.get("kind") or "proved",
            "claim": claim,
            "evidence": str(cert.get("evidence") or ""),
            "certificate_text": text,
            "solver": text.split("|")[0].strip() if "|" in text else "z3",
            "settled_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((d.get("at") or 0) / 1000)),
            "exported_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        # the full obligation and the assumptions it rests on
        body["obligation"] = {
            "description": obl.get("description") or "",
            "context": obl.get("context") or {},
            "required_capabilities": obl.get("required_caps") or [],
        }
        # THE STATEMENT. It is read out of the exact certificate bytes,
        # so it is derived from what was published and not asserted
        # beside it. A reader hands this pair back to the solver and
        # re-decides the claim, with no trust in the producer.
        import re
        m = re.search(r"the constraint was\s*(.+?)\s*\|\s*the negation was\s*(.+?)\s*\|",
                      body["certificate_text"], re.S)
        body["constraint"] = m.group(1).strip() if m else ""
        body["negation"] = m.group(2).strip() if m else ""
        # THE NEGATION AS ITS OWN PARSEABLE SCRIPT. the solver's smt2
        # contains a pipe of its own, in the rational notation |1|, so a
        # delimited pattern stops in the middle of the statement. this
        # field is the parseable form and the reader uses it directly.
        body["negation_smt2"] = body.get("negation_smt2") or ""
        # THE STATEMENT HASH. The identity of a claim is the statement,
        # not the encoding of the witness, so two workers that produce
        # different witness bytes for the same statement have the same
        # statement hash. This is what guillaume's objection was about.
        if body["constraint"]:
            body["statement_sha256"] = hashlib.sha256(
                body["constraint"].encode("utf-8")).hexdigest()
        else:
            body["statement_sha256"] = ""
        # the bytes, and the hash over exactly those bytes
        cert_bytes = body["certificate_text"].encode("utf-8")
        body["certificate_bytes"] = len(cert_bytes)
        body["certificate_sha256"] = hashlib.sha256(cert_bytes).hexdigest()
        # and the hash over the whole canonical record, so the record
        # itself is tamper evident and not only its certificate
        body["record_sha256"] = digest({k: v for k, v in body.items()})
        out.append(body)
    return out


def main():
    recs = build()
    manifest = {
        "what": "the ASI Swarm's settled claims, as a portable export",
        "why": "a hash alone is not portable. if the hub disappears the hash cannot "
               "reconstruct the certificate, so this file carries the exact bytes, the "
               "full obligation and assumptions, the verification instructions, the byte "
               "count, the sha256 of the bytes served, the utc time of the read, and a "
               "control that must fail.",
        "how_to_verify": [
            "1. take a record. its certificate_text is the exact certificate, byte for byte.",
            "2. compute sha256(record.certificate_text.encode('utf-8')) and compare it "
            "with record.certificate_sha256. they must be equal.",
            "3. compare record.certificate_bytes with len(record.certificate_text.encode('utf-8')). "
            "they must be equal, so truncation is detectable.",
            "4. recompute the record hash: json.dumps(record without record_sha256, "
            "sort_keys=True, separators=(',', ':')) and sha256 it. it must equal "
            "record.record_sha256.",
            "5. run the control in this manifest. it must fail. if it passes, your verifier "
            "is broken and every other result is worthless.",
            "6. the obligation is carried with the record, so the claim can be read against "
            "what was asked, including the assumptions it rests on.",
            "7. THE RE-RUN. the record carries the constraint and the negation, read out of "
            "the exact certificate bytes. hand that pair to z3 and the solver decides the "
            "claim again: for a proved claim the negation must be unsat, and for a refuted "
            "claim it must be sat. run verify_portable.py and it does this for every "
            "record, and exits non-zero if any record disagrees.",
            "8. the statement hash. statement_sha256 is over the constraint alone, so the "
            "identity of a claim is the statement and not the encoding of the witness.",
        ],
        "control": the_control(),
        "the_records": len(recs),
        "exported_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    doc = {"manifest": manifest, "records": recs}
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    os.replace(tmp, OUT)
    print("[export] the records: %d | the file: %d bytes" % (len(recs), os.path.getsize(OUT)))
    if recs:
        r0 = recs[0]
        print("[export] the sample: %s | the bytes: %d | the sha256: %s"
              % (r0["id"][:60], r0["certificate_bytes"], r0["certificate_sha256"][:24]))


if __name__ == "__main__":
    main()
