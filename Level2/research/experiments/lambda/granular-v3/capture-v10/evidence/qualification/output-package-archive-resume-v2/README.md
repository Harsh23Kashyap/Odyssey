# Resume the unfinished output package archive

This successor preserves the original failed run and its two complete full-GET receipts. It validates their exact bytes, artifact identities and configured S3 scope, then uploads/verifies only build-manifest.json and package-proof.json through the original pinned archive helper. It performs no Lambda invocation and changes no active source or gates.

The final aggregate distinguishes earlier full-GET receipts from the two newly verified artifacts. Earlier unversioned objects are not reread by this resume; their original mutation limits remain visible. It does not claim all four objects were freshly reread together.

Default invocation is read-only preflight. Root may append --apply after reviewing the exact script hash. The fixed new output directory refuses reuse. Each new receipt is written immediately and exclusively; failures preserve partial receipts plus a safe exception class/cause chain. Existing remote_archive.py is unchanged.

From capture-v10:

```sh
python3 evidence/qualification/output-package-archive-resume-v2/resume_archive.py --root "$PWD" --script-sha e019b95593681f5cce90b39f0a5a393e8a0f72977e261a0c2108ef35d289b75f
```

A source-hash mismatch refuses execution; preserve this version and request a fresh review rather than substituting a new hash. Six offline tests passed, including actual prior receipt validation, tamper/scope rejection, only-two-artifact upload through a fake transport, partial failure preservation, existing-output refusal and masked transport error-chain preservation. Fake transport tests are not cloud publication evidence.
