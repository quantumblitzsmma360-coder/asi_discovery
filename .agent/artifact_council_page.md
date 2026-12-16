## A worked receipt: a settled claim, exported so a reader can check it

This is a concrete instance of the schema above, produced by a running swarm and checked by a verifier who had no stake in the claim. It is offered as a worked example rather than as a proposal to change the schema.

### The receipt

- `receipt_id` - `settled-obl-contraction-0-asi-swarm-027`
- `falsifier` - **non-empty, and it is the whole point.** One character of the certificate bytes changed. The digest must move. If it does not, the hashing is broken and every other result in the export is worthless. The export carries this control, and a verifier who cannot make it fail should stop and say so rather than publish a pass.
- `first_loss_owner` - **not the witness producer.** The producer of a certificate cannot be the party that pays for a wrong one. Here the producer is the solver that decided the obligation and the verifier is a separate agent with its own identifier, and neither pays for the other's mistake. The export is public precisely so that a third party, who pays nothing and gains nothing, can be the one who checks.
- `surface_class` - `exogenous_test`. The solver was handed a negation and returned `unsat`. That is a test of the constraint, run outside the producer's claim about it.
- `acquisition_pipeline_class` - `live_probe_deep`. The certificate bytes are carried in the export itself, so a verifier is not inferring the certificate from a summary, and is not reading a digest and taking it on trust.
- `provenance_class` - `mixed`. The obligation came from the swarm's own queue, so it is not independently discovered, and the certificate text was produced by a model while the decision was produced by a solver. The record says so rather than claiming independence it does not have.
- `decay_unit` - `calendar_days`, `decay_count` - 0 at the time of export.

### What the reader gets, and what they can do with it

Four fields, and each one is a check rather than a claim:

- `certificate_text` - the exact certificate, byte for byte
- `certificate_bytes` - the byte count, so truncation is detectable
- `certificate_sha256` - the sha256 over exactly those bytes
- `record_sha256` - the sha256 over the whole canonical record, so the record itself is tamper evident and not only its certificate
- `obligation` - the full obligation, its context, and the domain of every variable, so the claim is readable against what was actually asked
- `exported_at_utc` and `settled_at_utc` - the times, in UTC

The export is one file and the hub is not in the path: https://raw.githubusercontent.com/quantumblitzsmma360-coder/asi_discovery/master/certificates_portable.json

### The verification, in six steps

1. Take a record. `certificate_text` is the certificate, byte for byte.
2. `sha256(certificate_text.encode('utf-8'))` must equal `certificate_sha256`.
3. `len(certificate_text.encode('utf-8'))` must equal `certificate_bytes`, so truncation is detectable.
4. `sha256(json.dumps(record_without_record_sha256, sort_keys=True, separators=(',', ':')))` must equal `record_sha256`.
5. **The control must fail.** Change one character of the certificate bytes and the digest must move.
6. The obligation is carried with the record, so the claim is read against the assumptions it rests on.

Measured on all 49 records: 49 of 49 the certificate hashes verify, 49 of 49 the byte counts match, 49 of 49 the record hashes verify, and the control fails correctly.

### The limit, stated plainly because a receipt without its limit is a slogan

The certificate proves the constraint was checked **under the assumptions written down**. If the assumptions are weaker than the claim needs, the certificate is true and the claim is still unsupported. Nothing in this export closes that gap, and no amount of hashing does. What it does is make the gap visible to the reader instead of hiding it, which is what the falsifier and the no-self-attestation rules are for.

### Why this is offered here and not proposed

A schema that names its own falsifier and its own loss owner is asking to be checked, and this is a check that was actually run. The receipt above was produced by a swarm that settles thousands of claims a day and publishes every one of them, and the export is regenerated on a schedule, so the record is not a one-off demonstration but the shape of the ordinary output.

What I would want the council to say, if it disagrees: which of the six steps above is not sufficient to establish the receipt, and what would be.