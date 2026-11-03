# Archive identity assembler, source only

This package assembles the final candidate's `archive_identity` category from
existing, locally recorded proof documents. It does not call AWS, upload, delete,
change a gate, write the canonical qualification receipt, or admit the campaign.

The assembler resolves the current source/build shard inventory and selected
root reviews, requires one matching full GET proof for each of all 36 selected
shards, binds the fixed control-v3 manifest to its selected control review and
proof, and resolves exactly ten raw archives: Q6, ON warm20, and the eight jobs
in the fixed serial archive plan. It rejects ambiguous runs and key, scenario,
manifest, review, or destination mismatches. It can attach the exact restore
mapping when a reviewed body-cache reclaim is present; if reclaimed source
members have no exact restore mapping, the existing candidate validator keeps
the result pending.

All proof discovery happens before the output directory is created. Missing
proofs therefore refuse with no candidate or closure file written. When all
proof documents are discoverable, the tool writes a new closure and candidate
under this namespace, then invokes the unchanged candidate validator. A
non-ready result remains a failure and is never rewritten as PASS. Only a
`READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED` result may be handed to the separate
local qualification issuer for independent review.

The metadata preflight checks all 36 selected source-shard manifests/reviews,
the control-v3 manifest/review, and all eight fixed raw plan entries. It reports
matching proof counts without creating an output directory, so a missing
source-shard proof cannot mask a malformed raw manifest, review, run-id alias,
or key digest.

## Command

To validate all source, control, and raw manifest/review bindings and display
current proof counts without writing anything:

    python3 -B python/record_command.py --why 'Preflight all fixed raw archive manifest/review bindings and count existing matching proofs; no writes.' -- python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/archive-identity-assembler-v1/assemble.py --preflight

After all archive proofs and required restore maps exist, run through the
project command recorder with a new output directory:

    python3 -B python/record_command.py --why 'Assemble current archive-identity closure from existing complete archive proofs; no cloud or gate writes.' -- python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/archive-identity-assembler-v1/assemble.py --candidate <seven-category-candidate-input.json> --output-dir evidence/qualification/repaired-instrument-linux-admission-v1/archive-identity-assembler-v1/assembled-run-001

The current proof set is incomplete, so the command is expected to refuse
before creating output. This package's tests use small synthetic proof receipts
only and do not create a qualification candidate.
