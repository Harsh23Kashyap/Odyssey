# Bounded readiness continuation V4

This is an evidence-only successor to V3. It supervises readiness work only and
stops at the first failed guard. It cannot advance platform, stress, main, or
reserve work. The campaign CLI remains the only code that dispatches worker
queries; this wrapper adds reviewable batch bounds and evidence verification.

## Pinned starting state

The driver is pinned to source freeze `84787cca4056e4dccb2a25575f8791582cb96430a7452d2d87bcb47e137bb64d`,
build `ed5a9284320e5822aa29f255439d72bf548b30a8d907e4da42df51fa594f09a3`,
and qualification `47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d`.
It also pins the controller, archive client, auditor binding and package/source
identities in the driver and audit adapter. The existing 25 accepted readiness
attempts and nine terminal auditor sessions retain their original identities.

The fixed starting counts are 35 readiness dispatches and 35 outcomes, 25
accepted attempts, nine auditor-session dispatches and outcomes, 762 combined
dispatches, and 136 shared readiness charges. The driver allows at most 15
additional accepted cells, in batches of at most two and no more than eight
batches. Existing cell caps and the global 15,584 / readiness 181 limits are
read from the campaign governance API and checked again by the campaign CLI.
No counts are reset or refunded.

Before a readiness CLI call, V4 creates a fresh review record and matching
ACK. After the CLI settles, V4 requires new worker rows to be paired and
eligible, verifies the raw ledger prefixes did not change, and audits every
already-terminal auditor session through the pinned auto-terminal auditor.
That audit performs full GET verification against the saved START, job,
result, and END evidence and does not write or replace ledger rows. The
original partial audit remains ineligible. Any stale gate, changed identity,
partial proof, failed outcome, unpaired charge, or unexpected ledger write
stops the run and retires the ACK.

ACK retirement now covers the entire owned-ACK interval, including a
post-create controller acceptance failure, batch-start journal write failure,
CLI `OSError`, interruption, and archival errors. Cleanup preserves the exact
ACK bytes at a hash-named history path before removing the active permission;
if the optional retirement pointer cannot be written, the active ACK is still
removed. The pre-fix reviewed driver is preserved at
`bounded-readiness-driver-v4-reviewed-before-ack-fix/`; its driver SHA256 was
`f1a3a6dd8bddcaa82cc2878920f88ce29f595ad8b8b013b539ae804bc24a7b31`.

## Usage

Run offline tests with:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v4 \
  -p 'test_*.py' -v
```

The read-only local preflight is:

```sh
python3 evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v4/run_bounded_readiness.py \
  --root . \
  --qualification-sha 47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d \
  --preflight
```

`--apply` is deliberately gated by current campaign state. The latest
preflight stopped before creating an ACK or invoking the CLI because the
deployment gate no longer matches the active archive-auditor client
(`GATE_INPUT_CHANGED` for `python/archive_auditor_session.py`). This is an
expected fail-closed result; no readiness query or AWS call was made. Do not
run `--apply` until the root operator refreshes and reviews all current gates,
deployment identity, credentials, and the canonical qualification input.

## Verification scope

The suite includes a synthetic two-cell batch, plus a fixture built from two
saved readiness jobs and their real saved auditor-session objects. The latter
runs the pinned auditor's actual terminal-session validator against local
full-GET fixture bytes and proves the two sessions are audited without ledger
mutation. ACK failure-path tests cover acceptance failure after creation,
batch-start logging failure, `OSError`, `KeyboardInterrupt`, and a failed
normal retirement path. These are local validation results, not new cloud or
worker runs.
