# Independent review: bounded full-object verification recovery

**Disposition:** GO for the root-reviewed bounded recovery operation under the exact scope in `root-review.json`: three total full-verifier attempts per logical object verification call (initial attempt plus at most two retries). This does not authorize a worker or SQL re-invocation.

## Findings

- The prepared manifest contains 70 pinned files; all matched their listed SHA-256 digests. The original-response proof names attempt `777b21a0-ee55-475d-8f53-07f8cb675e5f`, `FINAL_INVOKE_RESPONSE`, and exact metadata/response digests. Both saved files match those digests.
- Preflight requires that attempt to be the single unresolved readiness dispatch, with its original request path/hash and response proof intact, no existing outcome/resolution or recovered index/response, no other pending worker, and no pending auditor sessions. It compares current readiness and analysis ledger hashes to the manifest. Protected reserve/confirmation state is tested by path existence/symlink metadata only; no protected ledger contents are opened.
- Apply uses the original `campaign.py reconcile` path once with the existing final-invoke-response proof. The wrapper does not invoke a worker or rerun SQL. Normal controller settlement and any resulting analysis-auditor session retain their normal identity, charging, and eligibility checks.
- Only `remote_archive.verify_remote_reference` is wrapped, and the original function is restored in `finally`. Each logical verifier call gets at most three complete attempts. Retries occur only for actual botocore `ReadTimeoutError`, `ConnectTimeoutError`, `ConnectionClosedError`, `ResponseStreamingError`, or `EndpointConnectionError` instances/subclasses. TLS, checksum, size, ETag, version, scope, and arbitrary same-named exceptions fail without retry. Each attempt runs a fresh full identity verification; the original verifier closes response bodies and removes failed temporary files.
- The separate S3 backend uses the configured boto3 profile and region, validates STS account identity, and disables SDK retries (`total_max_attempts: 1`) so they cannot multiply the wrapper's per-call cap.

## Verification

I independently ran the package's pinned offline unittest discovery: **7 tests passed**. These tests cover partial-body timeout followed by a fresh full verification, exhaustion at three GETs without a fourth, non-transport failures without retries, scope rejection before the client, explicit-profile/account behavior, no SDK retry, and original-attempt preflight refusal cases.

The root-reviewed evidence records successful offline preflight action `c497d145c1b54d6295009b606ded5d1c` and root test action `712214dd588f4524bcb5bc92918a982f`. I made no AWS call or active-source change.

## Source identities

| File | SHA-256 |
| --- | --- |
| `prepared-manifest.json` | `6cdb46b539a9b0ce532478410e6ed07f24394d6da3e7f1ae155518a083a780ef` |
| `recover.py` | `633413a9a0acc84367e3895347a8828b3b5a5584923af98c14626dd01dce0bd0` |
| `retry_verifier.py` | `0a8f291f466e7a48c731501b7fe3abf8437c23a1e884df4ccea258b1f0e10ce8` |
| `test_retry_verifier.py` | `576024c998590435f16c1e7f00f0352f76a5b922dbb42773a1e894412598749e` |
| `test_preflight.py` | `94fce34f5b4c588cb61e17cd555cae1ee24a8e61d9dbb38cc870d3e71f6abdda` |
