# V11 local qualification issuer

This is the V11 continuation of the reviewed V9 local qualification issuer.
It inspects and prepares a noncanonical candidate, with canonical issuance
available only behind separate hash-bound root approval. It makes no AWS calls.
The final V11 proof and freeze/build pins are present and bound below.

## Frozen precondition and preservation rules

The current canonical receipt is
`evidence/qualification/telemetry-allocation-x86.json`, SHA-256
`f17b21e7945e31ac739c7c7c1c9d59b0f1c2430baf9129bdb71c2dae5a8b1edc`, with
1,565 evidence rows. The issuer pins that exact precondition. It copies every
existing evidence row unchanged, preserves the current canonical bytes in
content-addressed history, and recursively retains the entire prior canonical
context chain.

The V11 candidate preserves the 18 accepted readiness attempts from the
compatibility receipt and postfreeze proof, checks those IDs against the raw
readiness ledger, and excludes the failed Q3SF10N2 attempt
`5d194823-9474-4143-89a7-26ce06b2f57a`. That attempt remains ineligible. The
update claims neither fresh runtime qualification nor main campaign admission.
Configuration, SQL, data, and native artifacts remain unchanged; proof pins the
controller-only runtime bridge and unchanged worker/layer hashes.

## Final proof and evidence additions

The final proof is
`evidence/qualification/in-region-archive-auditor-v1/controller-stage/root-promotion-v11/postfreeze-bridge-proof.json`,
SHA-256 `00d2ff7370e3d737b3d6d695cb58bf217e622ff862922dac6c12f9d3ff5eafe2`.
The source freeze is `fffbfecdecf7cef76ab61eb00a92019cb1343838e2213f17bc68831b78858dc6`,
the build manifest is `e9cf84b736747f7dca160e3d7111cb6d449709f8b6ac645d2a74ebf824e9e089`,
the sidecar is `c9c10409fe7785b3c0fdf0fcca12ec2091065439d564330809a62e46824a31ab`,
and the compatibility receipt is `eef2a087cac68c7f39a42c78c668653655b87ada333eae6403562e40742791b8`.

The issuer verifies the proof's original qualification, final source freeze,
final build manifest, sidecar, compatibility receipt, and prior generation
index. It derives expected evidence additions from the five proof-bound inputs
(excluding the already-preserved original canonical) plus the proof itself.
Those six unique references are computed from the proof, not hardcoded as paths.
Each referenced file must be a regular in-root file with matching byte count
and SHA-256. Symlinks, path traversal, mismatched references, seed-set changes,
native identity changes, and changes to any of the existing 1,565 evidence rows
fail closed.

Candidate preparation writes only V11 candidate/review evidence and the
content-addressed history copy; it does not change the canonical receipt. The
earlier `root-review-template-v1.json` remains an unapproved placeholder. The
hash-bound candidate-specific review template is emitted as
`root-review-template-v4.json`.

## Commands

The issuer's offline tests passed 11/11. Prepare the candidate, then inspect it
read-only:

```sh
python3 -u evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v11/test_issue_local_qualification.py
python3 -u evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v11/issue_local_qualification.py --prepare-candidate
python3 -u evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v11/issue_local_qualification.py --inspect
```

Root review must bind the candidate SHA-256, exact canonical precondition,
final proof/freeze/build/sidecar/compatibility pins, issuer-source SHA-256, and
derived evidence counts. It must also confirm the normal campaign qualification
validator in a disposable view. Only after separate approval should root use
`--issue` with the exact review file and SHA-256 and a fresh action directory.
The issuer takes the campaign lock, archives the current canonical bytes,
atomically writes the candidate, invokes the actual campaign validators, and
restores the exact archived bytes if a validator rejects the receipt.

Candidate preparation and inspection do not issue approval or change the
canonical qualification receipt.
