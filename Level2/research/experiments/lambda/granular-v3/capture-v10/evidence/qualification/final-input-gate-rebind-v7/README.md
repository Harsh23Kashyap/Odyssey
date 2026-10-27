# V7 historical input-evidence rebind

Prepared for actual V13 source freeze bf7c78815a37e115bbedc0e4fcdcd6f24dbbe5765788024dce50cfa57202d1c3, identical-worker build 8477bc91b3273d51cb53e59d1f54ce8ea4ea0fda4eddc2064b85773f846db283, issued canonical b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 and sidecar 7a77b389f8dce2522ba6285fe997ba22d0cb12cfc272e7404fd0da2f6c2147ff.

Read-only preflight action efeb056152e343ef80b287f3754676da passed actual production local archive validators: 32 historical full-read receipts totaling 6,932,308,562 bytes and the matching archived HEAD locators. The full receipt rows remain verbatim from V6; V6 proof index/gates/terminals remain historical and hash-pinned. Dataset manifest, remote-full and remote-head indexes are unchanged. No new GET, HEAD or input download occurred. No gates were applied during preparation.

The first preflight action 47d17e30228747a4813b7521f879c2ae passed validation but failed to print its result because the validator's artifact_paths contain Path values. Its script is preserved as refresh_input_gates.before-summary-serialization-fix.py; the corrected script prints only JSON-safe status/count/hash provenance summaries. That change does not alter checks or apply behavior.

Inspect:

```sh
python evidence/qualification/final-input-gate-rebind-v7/refresh_input_gates.py
```

After root review, with no running controller or resume ACK:

```sh
python evidence/qualification/final-input-gate-rebind-v7/refresh_input_gates.py --apply both
```

Apply takes the campaign lock, revalidates all pins and canonical allocation validators, records new local input actions from archived evidence, supersedes the gate pointers through mark_gate (retaining history), and validates both new gates. It makes no AWS call and cannot admit main capture. The script is one-shot against the pinned old gates; do not rerun it after apply or split the normal both operation into independent invocations, because the first changed gate invalidates its old-gate precondition.

Hashes at preparation:

- refresh_input_gates.py: f0dc0bb5b3cf82c814cbb33d354f790169e0285c365fffa3817ecaf34025cff1
- preserved-input-proof-index-v7.json: 347758cd5f382ca559134cb1a0b5cdd7493b6c7a02664c49cd62313b41537130
- rebind-pins-v7.json: ab4a05ca092bd60c4380413d5fd70c157c5b2e7759f274571454fe3e03decc2c

The application action inputs exclude mutable gate-pointer paths but include their immutable old terminals, the new proof index, original V6 index, every historical full-read receipt and current source/build/qualification/sidecar/config identities. Printed claims explicitly distinguish local revalidation from fresh remote observation.
