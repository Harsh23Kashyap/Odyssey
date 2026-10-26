# V3 local qualification issuer

This is an evidence-only, root-review-gated recipe for replacing the local
canonical x86 telemetry qualification receipt. The generated candidate and
review template are pending. No canonical file has been written by this stage.

The candidate carries forward existing runtime observations under their
original deployment identity. It makes no fresh runtime qualification claim,
does not admit the main campaign, and does not make AWS calls.

## Bound inputs

- Current canonical precondition: `85b57466c14e80beb116f90c424342a8d3ea2b43c0af403fe4ca6c594c697d52`
- Current source freeze: `622bb95fd156deb216cba6c6decac807ba1625fb0536573eb907e98b4dcdbe4e`
- Current build manifest: `ad0f8141e3c0999618b458b0b3a68ae71f2b8d100b716260623edaae7aec85b5`
- Current sidecar: `a86f0041018aeaea5804b7bb131cafbd7c3ca8755b883f7ff313218586d2f976`
- V3 postfreeze proof: `cfa26c301f7cab4a74cd994d172a3897e5712ed53f6938a59565a1189675fc16`
- Source candidate: `e9ebbde0f0761d18501f9a2c3cd6f93ebd79da21c88ca28f71d9c26dac287621`
- Corrected pending candidate: `429a0c99cce8b980207254bd0c17229e5968ee88fbc4b2a0a0514021923c7024`
- Issuer source: `61bd881096c5e2464163a7f19a932cec34bf8077cccbf08b5c0cec00b911ebdd`
- Review template: `df39910a7fd6e9f9ba3498bdb6676b439e9dc66826bada3b7fbf5dbe07b04cfc`

The pending candidate preserves all 1,541 prior evidence rows and adds six
verified V3 bridge-proof snapshots/records. Its copied top-level canonical
precondition is corrected to the actual current canonical hash. The nested
historical `c8c3...` precondition remains provenance from the older candidate.
The issuer independently re-hashes all 1,547 evidence references and the five
deployed native artifacts before creating an issuance payload.

## Review and application boundary

The issuer defaults to read-only inspection. The explicit `--prepare-candidate`
mode only created the candidate and pending template in this directory. Before
any canonical write, a reviewer must inspect the candidate, confirm the normal
campaign qualification guard in a disposable view, and create a separate
approved review receipt matching `root-review-template-v1.json`. That receipt
must set `status=APPROVED`, `normal_campaign_qualification_guard=PASSED_IN_DISPOSABLE_VIEW`,
`allow_atomic_canonical_write=true`, and
`allow_rollback_on_validator_rejection=true`, while keeping both admission and
fresh-runtime flags false. The review receipt's exact SHA must then be supplied
to `--issue`.

Issuance preserves the exact existing canonical bytes under a content-addressed
history path, atomically replaces the canonical receipt, and runs the actual
campaign telemetry-resource and qualification validators. Any validator
rejection restores and verifies the exact historical bytes. A successful
issuance writes an action receipt. This package does not execute that path.

## Prepared review commands

From the `capture-v10` project root, the read-only verification command is:

```sh
python evidence/qualification/in-region-archive-auditor-v1/controller-stage/qualification-issuer-v3/issue_local_qualification.py --inspect
```

The only invocation that can write the canonical receipt is `--issue`; it
requires a separately root-approved review receipt and its exact SHA-256. It is
intentionally not included here because approval is still pending.

## Offline tests

Run the issuer-only tests with:

```sh
python evidence/qualification/in-region-archive-auditor-v1/controller-stage/qualification-issuer-v3/test_issue_local_qualification.py
```
