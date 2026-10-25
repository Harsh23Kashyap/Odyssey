# Platform batch grouping allocation qualification

## Purpose

Exercise the real standalone telemetry extension path that failed in smoke: Telemetry API HTTP intake, durable spool read, `BoundedRawEvents` parsing, `GroupedEvent` reservation and grouping, signed S3 upload over verified TLS, all in the helper process under its existing 40 MiB `RLIMIT_AS`. Use only loopback mocks and fixture credentials. No AWS endpoints, credentials, reserve, or production deployment.

The prior no-NIC protocol suite does not cover this path. Its audit explicitly calls itself component integration without a combined 64 MiB proof; its probes do not submit a platform batch through `export_batch`. The full-truststore pressure harness already has almost all needed infrastructure, including the actual extension binary, Runtime API mock, Telemetry API HTTP receiver, TLS S3 mock, generated CA bundle, `SSL_CERT_FILE`, helper process sampling, and the pinned local container. Adapt a copy in this namespace; do not edit its frozen production sources or the existing full-truststore fixture.

## Focused scenario

1. Build the exact post-fix source freeze and use its manifest-bound `telemetry-limit-launcher` and `telemetry-extension` binaries. Record both SHA-256 values and require the build manifest's extension status to be `PENDING_DEPLOYMENT`.
2. Run a copied harness in the pinned Linux/amd64 fixture container already used by `full-truststore-v1`. Retain `--network=none`, loopback-only `sandbox.localdomain`, placeholder AWS credentials, `AWS_EC2_METADATA_DISABLED=true`, `AWS_ENDPOINT_URL_S3=https://127.0.0.1:<port>`, the generated mock CA appended to the image's default truststore, and `SSL_CERT_FILE` inheritance verification.
3. Start the launcher, wait for successful Runtime API registration and Telemetry API subscription, then POST exactly two valid same-request events to the extension's local receiver:

   ```json
   [
     {"type":"platform.runtimeDone","record":{"requestId":"fixture-platform-group-1"}},
     {"type":"platform.report","record":{"requestId":"fixture-platform-group-1"}}
   ]
   ```

   Use a request correlation file mapping that request ID to one fixture artifact prefix. This yields `events.0.len() == 2`; after the repair the grouped vector should request storage for two `GroupedEvent`s (1,344 bytes), instead of reserving the maximum 1,000 entries (672,000 bytes).
4. Gate the mock TLS S3 response to the first normalized `/platform/` PUT, not the worker trace chunk PUT. While it is held, sample `/proc/<helper-pid>/status` for the same PID/start-time/namespace identity and preserve the helper's allocator and RLIMIT logs. This keeps the grouped vector live across the observation point and confirms the full parse/group/export path reached TLS.
5. Release the gate; require the batch's `platform-raw` object and exactly one normalized platform object to arrive with successful TLS. Decode the normalized object and assert that it contains the same two original platform events and request ID. Then queue a Runtime API `SHUTDOWN` event with a bounded deadline and wait for clean helper exit. Require no `GRANULAR_TELEMETRY_ALLOC_FAILURE`, zero denied allocations, shutdown flush complete, effective/hard RLIMIT at or below 40 MiB, and observed helper `VmSize <= 40 MiB` at the held platform PUT.
6. Retain stdout/stderr, sampled process records, mock S3 requests and object bodies, request correlation file, generated certificate and truststore identity, test harness source/hash, current freeze/manifest/action identities, and a bounded audit report. Label the result as local real-helper/loopback-export path evidence; it is not AWS delivery, RSS proof, combined worker/helper 64 MiB proof, deployment, or main-campaign admission.

## Minimal harness delta from the existing truststore fixture

Copy `evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/template/harness/pressure_v4_protocol_fixture.py` into this namespace as the starting point. Keep its mock servers, truststore construction, environment filtering, container image, and bounded process identity sampling. Replace the chunk PUT gate target with the normalized platform PUT, and after the existing final `send_telemetry` call wait for and validate the raw and normalized platform objects. Keep the two-event batch above. The current pressure harness gates `chunk-00000000.gtrace` before the final platform batch, so its existing overlap sample alone does not prove that grouping allocation ran under the cap.

Do not increase the 40 MiB process limit to make the scenario pass. Do not assert the Rust allocator cap alone as evidence of the address-space bound. Require the launcher/helper logs and process sample together.

## Dependencies and launch environment

- A current source freeze and successful build for the post-fix source; exact current `telemetry-extension`, `telemetry-limit-launcher`, and build-manifest hashes.
- The existing pinned `python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d` Linux/amd64 container, Docker `--network=none`, Python standard library, and `openssl` for the ephemeral local TLS certificate.
- Existing fixture support from `python/exporter_memory_fixture.py`, including `RuntimeState`, `runtime_handler`, `s3_handler`, `MAX_TELEMETRY_BODY`, and its bounded mock-object behavior; copy/include this source as a hashed harness input.
- A fresh empty output directory, generated certificate/key and combined truststore, loopback-only mock ports, and non-secret fixture AWS environment values. Disable EC2 metadata and inherited proxy/AWS environment variables.
- The production launcher replaces inherited `MALLOC_ARENA_MAX` values with `MALLOC_ARENA_MAX=1`. The fixture should also record the helper's `/proc/<pid>/environ` value to show the exact runtime setting.

The command template follows the existing guest container invocation and should be run only after the current manifest and binary hashes are recorded:

```sh
docker run --rm --pull=never --platform=linux/amd64 --network=none \
  --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 \
  --cap-drop=ALL --security-opt=no-new-privileges \
  --user "$(id -u):$(id -g)" --add-host=sandbox.localdomain:127.0.0.1 \
  --tmpfs /tmp:rw,nosuid,nodev,size=96m \
  --mount "type=bind,src=<read-only-current-source-snapshot>,dst=/sources,readonly" \
  --mount "type=bind,src=<current-telemetry-extension>,dst=/opt/granular-telemetry/telemetry-extension,readonly" \
  --mount "type=bind,src=<current-telemetry-limit-launcher>,dst=/input/telemetry-limit-launcher,readonly" \
  --mount "type=bind,src=<new-harness-directory>,dst=/qualification,readonly" \
  --mount "type=bind,src=<fresh-output-directory>,dst=/output" \
  --env PYTHONPATH=/sources/python --env PYTHONDONTWRITEBYTECODE=1 \
  <pinned-image> python3 /qualification/platform_batch_export_fixture_v1.py \
    --binary /input/telemetry-limit-launcher --output /output/run-001
```

The derived harness now requires explicit freeze, manifest, launcher, extension, and unmodified base-harness hashes. With the current prepared build, the manifest identities are freeze `8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3`, manifest `058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976`, helper `5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2`, and launcher `13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb`. The harness requires a fresh output directory and records both base-copy and derived-script hashes.

The concrete current-build command, after mounting the project read-only at `/sources`, is:

```sh
docker run --rm --pull=never --platform=linux/amd64 --network=none \
  --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 \
  --cap-drop=ALL --security-opt=no-new-privileges \
  --user "$(id -u):$(id -g)" --add-host=sandbox.localdomain:127.0.0.1 \
  --tmpfs /tmp:rw,nosuid,nodev,size=96m \
  --mount "type=bind,src=<repo-root>,dst=/sources,readonly" \
  --mount "type=bind,src=<fresh-output-root>,dst=/output" \
  --env PYTHONPATH=/sources/python --env PYTHONDONTWRITEBYTECODE=1 \
  python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d \
  python3 /sources/evidence/qualification/platform-group-allocation-v1/platform_batch_export_fixture_v1.py \
    --binary /sources/evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-limit-launcher \
    --extension-binary /sources/evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/telemetry-extension/bootstrap \
    --source-freeze /sources/evidence/source/freeze.json \
    --manifest /sources/evidence/build/manifest.json \
    --base-harness /sources/evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/template/harness/pressure_v4_protocol_fixture.py \
    --expected-freeze-sha256 8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3 \
    --expected-manifest-sha256 058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976 \
    --expected-launcher-sha256 13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb \
    --expected-extension-sha256 5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2 \
    --expected-base-harness-sha256 e3cf68514cc06121c3618376f48635fd0523a0f07adb11b81deb177289628984 \
    --output /output/run-001
```

Replace the two host mount paths with fresh absolute paths. The fixture command is prepared but has not been executed. The existing pressure audit is not an acceptance audit for this grouping allocation path.
