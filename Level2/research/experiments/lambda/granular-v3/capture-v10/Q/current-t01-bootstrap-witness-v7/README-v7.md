# T01 bootstrap functional witness candidate v7

This isolated candidate preserves v3 and fixes two runner integration defects: it pins the canonical `python/telemetry_memory_fixture.py` beside the exporter fixture, and it stages SHA-verified worker/launcher entrypoints at the `/input` guest paths consumed by the container harness. The helper binary remains mounted under `/opt/granular-telemetry`.

The workflow runs network-free fake tests before artifact/input downloads and always uploads only the three JSON fetch receipts as a separate artifact. It does not upload Parquet, image, overlay, presigned URLs, or credentials in that receipt artifact. Execution and CI remain unauthorized until a separate exact root review is issued. The candidate makes only a local functional claim; Lambda, performance, memory, campaign admission, and benchmark eligibility remain false.


V5 adds the required `AWS_LAMBDA_FUNCTION_VERSION=$LATEST` runtime field and narrows helper S3 output to the exact attempt prefix plus validated platform status/raw-batch keys. It verifies trace-index acknowledgements, retained chunk references, helper receipt, worker sidecars and observation, pre-collection artifact, and any application completion artifact. After both producers exit, every successful PUT must exactly match a locally hash-verified attempt artifact or separately joined helper environment artifact. This is a fake-only candidate; it has not been run against hosted CI or Lambda.


V6 keeps reference policy metadata separate from measured digest fields and blocks a second Runtime API poll until the single worker has exited. This is a candidate only; it has not been executed in hosted CI or Lambda.


V7 binds the T01 request keys to the frozen bootstrap `Request` serde schema (`deny_unknown_fields`). The runtime request ID lives only at the plan level and is used in the Runtime API header; it is deliberately absent from the worker payload. This candidate has not been run in hosted CI or Lambda.
