# S3-backed Lambda code transport recovery

This separately reviewed control-plane tool changes the transport of the same
compiled worker ZIP from direct `Code.ZipFile` to `Code.S3Bucket/S3Key` (and an
object version when S3 provides one). It does not modify the frozen source,
worker, telemetry layer, native function settings, generation receipts or gates.
There is no Invoke API call.

The approach is compatible with the native deploy recovery branch: normal deploy
can adopt an existing function only after matching campaign/source tags, exact
native configuration and ZIP hash, and exactly one matching published version.
This tool does not write that native adoption evidence itself.

Before cloud use, root must review the earlier direct-upload failure and current
read-only observations. A missing function is not proof that an earlier request
never ran. The durable intent here prevents another call through this tool after
its own create started; it cannot retroactively supply an intent for the old
native request. Root's review is a control-plane transport recovery decision,
not permission to retry an ambiguous query or erase its charge.

## Interface

Run with the project's pinned boto3/botocore environment and canonical action
recorder. The tool imports current native campaign/controller code from `--root`.

```text
python -B s3_code_transport.py inspect --root CAPTURE_ROOT --memory 1769
python -B s3_code_transport.py create --root CAPTURE_ROOT --memory 1769
python -B s3_code_transport.py reconcile --root CAPTURE_ROOT --memory 1769
```

`inspect` runs local native launch preconditions/source closure/generation and
existing layer receipt checks; it makes no SDK call. `create` additionally checks
the configured account using native session creation, the exact live existing
layer, and the S3 bucket's region. It conditionally uploads the content-addressed
ZIP with its SHA-256 checksum, fully downloads and hashes the returned object
version (or records a null version honestly), reruns preconditions and local ZIP
hash, then writes the exclusive create intent before one create request.

The create client must have `total_max_attempts=1`. Any create exception preserves
an unresolved result, refuses automatic retry and requires read-only reconcile.
An existing tool intent blocks another create even when read-only lookup later
returns missing. A matching function can be reconciled for normal native
adoption; foreign tags, configuration/code mismatch, ambiguous versions or
paginated version results fail closed. An ordinary create response remains
`NATIVE_ADOPTION_REQUIRED`; this tool does not claim readiness from that response.

Receipts are separate under this directory by source/build identities. The exact
same campaign lock used by native commands prevents concurrent project mutation.
No resources are deleted. Uploaded code remains as evidence with storage cost.

## Validation and limits

Eight tests cover durable-intent ordering, exact S3 Code/version/Publish/tags,
create timeout with no retry, SDK retry rejection, foreign existing function,
corrupt S3 bytes, existing-object full GET, read-only absence and unique published
version adoption. These are mocked control-plane tests, not cloud execution.
Root must record its rerun, independently review this package, and run the native
normal deploy afterward; downstream native deployment/qualification/epoch/query
admission gates remain unchanged.

S3-backed code must use the same AWS region as the Lambda function. If a bucket
location read is not authorized, the tool stops rather than guessing. Null S3
version identity is allowed only with full-byte SHA-256 verification; Lambda's
returned code hash is still checked by native adoption. The exact content key is
content-addressed and conditional writes do not overwrite it.
