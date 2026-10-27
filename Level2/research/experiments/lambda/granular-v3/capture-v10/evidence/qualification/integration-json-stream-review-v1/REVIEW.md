# Independent review: integration JSON stream failure

Actual V7 run `5d8a3e9b-82cf-4945-9811-468b4c7e19ec`, batch 1, `auditor-auto-terminal-preflight/stdout.bin` contains 5,369 bytes and exactly two complete JSON documents: the auditor's single-line preflight result, followed by a pretty-printed DNS-wrapper receipt (`2f302af40385411e8fd1d8182147d896`).

The integration's `json_docs` calls `json.loads` on each line. It successfully parses the auditor's first document, then fails on the wrapper's opening `{` line. This is a local result-parser failure after the worker batch, not evidence the queries failed. The main driver's strict stdout parser already understands whole document streams; the integration's separate parser remains the faulty seam.

Minimal successor fix: parse UTF-8 stdout using `JSONDecoder.raw_decode`, advancing across whitespace between complete dictionary documents. Use an `object_pairs_hook` to reject duplicate keys. Reject invalid UTF-8, truncated JSON, non-object documents and non-whitespace trailing bytes. Preserve all documents so the wrapper remains available; do not remove pretty formatting, regex IDs, discard trailing output or change the frozen DNS adapter.

Use the same parser at both preflight and apply result sites. Select exactly one document with the required audit status; reject missing or multiple matching documents rather than silently taking the first. Retain all existing session/query IDs, zero invocation/ledger-write assertions, proof hashes, strict scope validation and driver receipt attribution.

`parser_fixture.py` is a standalone evidence-only example, not installed in the operational driver. Four independent local tests passed: exact historical preflight bytes, synthetic apply-shaped result plus the actual pretty wrapper, malformed/duplicate/trailing/non-object/UTF-8 inputs, and missing/duplicate status matches. The apply case is explicitly a format fixture; it does not claim that an apply command ran.

No AWS call, worker requery, active source, gate, ACK or historical receipt was modified. Root may recover the existing archive full-GET audit and review a versioned successor seam; completed workers must not be rerun to repair stdout parsing.
