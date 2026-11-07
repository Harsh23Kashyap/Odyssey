# Bounded platform-read recovery candidate

This is an inactive Q-only helper for a single already-terminal stress platform
collection. It leaves `python/platform_logs.py` and all canonical source files
unchanged. It is not a deployment, Lambda invocation, or campaign-dispatch tool.

The only proxied S3 methods are `list_objects_v2` and `get_object`; bucket and
prefixes are derived from the pinned campaign config and stress request files.
Listed objects are fetched in windows of at most four. Each body is read fresh,
bounded to the existing 1 MiB collector limit, and returned as the original SDK
response mapping with only `Body` replaced by a `BytesIO` over the exact bytes.
The summary counts every GET attempt, retry, byte, and peak concurrency. A GET
may make at most three total attempts, and only explicitly classified transient
errors are retried. S3 and CloudWatch clients are configured for one SDK attempt.

The tool checks reserve-ledger type and size metadata only. It refuses a
nonempty reserve ledger and never opens reserve contents. It validates an exact
root-review document before making network calls; the review must bind the
wrapper, collector, config, stress ledger, request files, and fixed transport
bounds. Even with that review, execution requires `--execute`. It records the
collection through the existing action mechanism and writes the ordinary
`platform-stress` gate only after the collector reports a complete eligible
result, while holding the campaign lock.

No root review is included in this candidate. Do not use it until a separate
root-reviewed document is issued for the final source and ledger hashes.

The local tests use a fake S3 client and temporary directory only. They do not
contact AWS, run the collector, write campaign evidence, or activate a gate.
