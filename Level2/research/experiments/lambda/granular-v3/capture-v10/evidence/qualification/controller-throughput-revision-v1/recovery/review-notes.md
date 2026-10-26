# e760 pending-attempt recovery packet

## Scope and status

Prepared an offline proof and executable recovery driver for the already-dispatched readiness attempt `e760a375-3e48-40f7-9dc1-39721a7613e4` (`Q6-sf5-m10240-n2`). The driver is not applied. Only its default offline preflight and Python syntax compilation were run. No AWS request, Lambda invocation, dispatch, ledger settlement, or deployment occurred.

The original controller recorded `ReadTimeoutError` after dispatch. The durable local final response is HTTP 200, `FunctionError` absent, executed version 1, request ID `76c495c0-931b-4251-a721-d50407a08ea2`. Its body says query/correctness/trace/archive complete, but `final_workspace_cleanup` is false. Recovery must preserve this field; it does not establish an eligible qualification result by itself.

## Pinned evidence

- Dispatch row exists once in `evidence/raw/readiness.jsonl`, with request SHA `255843f5cf7784325a11e426f27488854c5e2ec5bd93e4b30a6c060918daf55a`.
- `invoke-response.bin`: SHA `522376f1ccd639e134c98dde10c260633c9efe46790e9ebca0f0c4383692e011`.
- `invoke-metadata.json`: SHA `b396ecfc26f6faf9060dbf3bbba355667607ff139fd3b2fe34ba18478a148528`.
- Prior timeout diagnostic remains untouched: SHA `b786d6dc344694b8187a505504ba9a2589e605f9da1149813ba1531d30f6c1c3`.
- Dispatch retains f3 deployment identity: source freeze `f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705`, build `eaa172c70e78112f4bf7a881b34a17450e871924eafc2a3a38d6af17dae7f3a9`, package SHA `8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea`, version 1.
- Staged controller SHA `6b348c015052676c4919921ca21329f3659915c22aef6877816e4d275b90d875`; staged operations SHA `c163a9c82294f011e5458ac0eb34e1f876a32d3988a0358a3f18afffdded713d`. The archive agent added an owner-equivalence regression for the original immutable mirror result; updated controller tests SHA `f6634d6678c0deb2103189fd80f3c313dc1ec93dfb3ff963c787f6e1d79078a6`. The staged implementation has 12 mocked tests passing in parent-reviewed action `8dc1954638ac4e9181aaa61d1b4a6cf4`; it is not installed in active `python/`.

Proof file SHA: `80dcdbb5ec61b00b9637d060fb7b6379d91065f03cf93ab705bb109a1fd16abf`.
Driver SHA: `836aec6e4547904869d1c965c928cca3dd21006eb06e8eccfacbd581270e20b5`.

## Driver behavior

`recover_e760_without_reinvoke.py` defaults to offline preflight. It pins the existing request/response/metadata/error files, the one unresolved dispatch, campaign config, f3 source freeze/build linkage, and staged code hashes. `--apply` acquires the campaign lock, revalidates the same attempt, then calls only staged `controller.resolve_attempt(..., FINAL_INVOKE_RESPONSE)`. That path settles the response and performs response/artifact reconciliation; it does not create a Lambda invocation or a new dispatch.

The driver isolates only staged `controller.py` and `operations.py` via `sys.path`; the active frozen project modules remain read-only imports. It supplies no Lambda client to the staged resolver. The S3 client uses the configured profile, region, path-style addressing, and the same STS account check, with a 10-second connect timeout and 180-second read timeout. SDK retries are disabled; full-object verification is retried at most three times after the initial attempt, and only for `ReadTimeoutError` or `ConnectionClosedError`. Each retry repeats the verifier's full HEAD/GET/hash path. Failed temporary streams are removed by the frozen verifier; no pre-existing partial local objects are reused without full-GET proof. Retry count and the explicit transport override are included in the action result.

The existing `application-timing-join.json` is pinned at SHA `d9cabbb8711d11751ae9b1c22748eefc8f4d756b16482627832dea75a815823a` and rechecked both in preflight and under the campaign lock. This guards the original immutable application completion provenance against replay differences.

The staged mirror session deduplicates only exact artifact identities within this single settlement, validates original full-GET proof before reuse, and uses four workers for ordinary artifact mirroring. Its executor joins in-flight tasks before returning. Application and helper ingestion use the same per-settlement session.

## Offline verification and boundary

Commands run:

```text
python3 -m py_compile evidence/qualification/controller-throughput-revision-v1/recovery/recover_e760_without_reinvoke.py
python3 evidence/qualification/controller-throughput-revision-v1/recovery/recover_e760_without_reinvoke.py
```

The driver returned `READY_OFFLINE_PREFLIGHT_ONLY`, with no AWS access. Reconciliation remains unexecuted for parent review. A failed settlement attempt may leave immutable timestamped artifacts; inspect the attempt directory and ledger before any later retry, since this driver rejects any already-terminal attempt.
