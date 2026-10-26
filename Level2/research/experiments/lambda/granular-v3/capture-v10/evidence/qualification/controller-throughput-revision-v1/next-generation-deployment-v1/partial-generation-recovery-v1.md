# Partial next-generation recovery recipe

Status: prepared for root review; not run. No AWS create, update, publish, invoke, or delete was issued by the recipe author.

The first S3-backed deployment action `806d1d3366d643bf9423a679d0ae8baf` failed with `ConnectionClosedError` during the `3072` flow. Its immutable terminal receipt, `3072-create-started.json`, and `3072-create-response.json` are preserved and hash-pinned in `recover_partial_next_generation_v1.py`. The preserved response artifact is treated as ambiguous evidence only; the recovery row will not claim it as the authoritative create response. A later read-only AWS probe `221ff77512f445df8d1cb8f32a460d51` observed versions 1 for 1769 and 3072 in `Active` state with the expected code SHA. That probe saw `Qualifier=1` not found for 6144 and 10240; it did not inspect their unqualified `$LATEST` state, so it cannot authorize creation.

## Run order

From `Level2/research/experiments/lambda/granular-v3/capture-v10`, first run the read-only inspection:

```sh
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 \
  --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' -- \
  python evidence/qualification/controller-throughput-revision-v1/next-generation-deployment-v1/recover_partial_next_generation_v1.py --inspect
```

Review its action receipt and require these outcomes before applying:

- 1769 is still exact and its existing generation row stays byte-for-byte unchanged.
- 3072 `$LATEST`, version 1, configuration, code SHA, telemetry layer reference, and ownership tags all match. Reconcile its local row only from fresh unqualified `$LATEST` and published version 1 GETs, including exact code/config/layer/tags. Preserve the failed request and ambiguous response artifact hashes as supporting evidence; do not create this function again.
- For both 6144 and 10240, the script must first GET unqualified `$LATEST` and list published versions. If either exists, validate it and wait for version 1 to become `Active`; never recreate it. If a request fails or the state is unclear, stop and inspect again. Only a confirmed unqualified `ResourceNotFound` plus an empty version listing allows creation.
- The existing telemetry layer record and S3 receipts remain unchanged. Fresh S3 HEADs must still match the previously full-GET-verified SHA256, byte length, checksum, ETag, and version receipt. The current S3 objects have no VersionId, so the recovery uses their exact conditional-create immutable keys and verifies they have not changed.

After the inspect receipt is reviewed, an authorized root run can use the same command with `--apply`. The script re-runs every resource check before acting, uses a fresh Lambda client for each request with 10-second connect timeout, 25-second read timeout, and no SDK retries, and never issues a second create after an ambiguous response. A failed create leaves its request artifact; the next run starts with unqualified GET and version-list reconciliation.

The script never republishes the telemetry layer, never invokes a function, never overwrites an existing row, and creates the immutable generation index only after all four exact version-1 configurations have passed normal `validate_generation_index()` validation. If the index already exists, it must validate identically or recovery stops without overwriting it.
