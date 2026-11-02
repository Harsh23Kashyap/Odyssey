# Ranged archive readback candidate

This directory contains a local, qualification-only ordered S3 range reader.
It is not wired into `campaign.py` or the Lambda archive verifier and it does
not itself establish canonical archive proof.

`OrderedRangeReader` requires a caller-provided S3 client configured with one
SDK attempt and a connection pool at least as large as the worker count. The
caller must issue and validate HEAD before construction and after the complete
read. Each range request carries `IfMatch`, `ExpectedBucketOwner`, and the
pinned `VersionId` when present. Only exact HTTP 206 responses with the
expected ETag, content range, length, version identity, request id, and zero
observed retries are accepted. Bodies close in worker `finally` blocks.

Reads are returned in increasing byte order even when requests complete out
of order. There are at most 16 workers, range sizes are at most 16 MiB, and
`workers * (range_bytes + 1) + 2 * 16 MiB` must stay within a 128 MiB buffer
budget. This includes outstanding range responses, one-byte overflow probes,
the capped 16 MiB assembly buffer, and its `bytes` return copy. The default
bound is 8 x 4 MiB plus two 16 MiB read buffers. A
negative or unbounded read is rejected; an oversized positive read is capped
to 16 MiB. Any failed range cancels queued work, waits for active SDK calls to
finish under the caller's bounded connect/read timeouts, and refuses a proof.

`proof()` succeeds only after every byte is consumed in order and EOF is
observed. Its status is explicitly
`RANGE_GET_OBJECT_COMPLETE_NOT_SINGLE_FULL_GET`; it records each range's
request id, inclusive bounds, content range, byte count, ETag/version, and
SHA-256, plus aggregate byte and peak-held-buffer accounting. The caller must
still compute the complete compressed-object SHA-256 while consuming bytes,
fully decode the tar/gzip stream and every expected member, revalidate HEAD,
and verify the frozen local source identity. Range completion is not stated
as a single full-object GET.

The qualification target is at most 16 workers with 1 MiB ranges. Extra range memory includes raw responses and assembly/return buffers and remains bounded by the existing 128 MiB accounting. Run the fake-client tests from the phase root with `record_command.py`:

```sh
python3 -B python/record_command.py --why 'Test local ordered bounded S3 range reader using fake responses only' -- python3 -B -m unittest discover -s evidence/qualification/ranged-archive-readback-v2 -p 'test_*.py' -v
```
