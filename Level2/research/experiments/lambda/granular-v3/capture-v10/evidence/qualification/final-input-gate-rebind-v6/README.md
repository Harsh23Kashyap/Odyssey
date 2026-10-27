# Final input gate rebind v6

This version prepares an offline rebind of the existing `inputs` and
`input-heads` gates to the current frozen source, build, and canonical
readiness receipt. It keeps the v5 proof index and the old gate/action receipts
as immutable history.

The default command is read-only:

```sh
python3 evidence/qualification/final-input-gate-rebind-v6/refresh_input_gates.py
```

It checks the pinned freeze/build/canonical hashes, the archived remote
indexes, each of the 32 historical full-GET receipt files (6,932,308,562
bytes total), and the prior successful gate pointers and terminals. The checks
read only local files. They do not contact AWS or perform a new HEAD/full GET;
the report explicitly leaves `fresh_head_performed`,
`fresh_full_get_performed`, and `new_input_bytes_downloaded` false.

Only the root operator should run an explicit apply after reviewing the
preflight output:

```sh
python3 evidence/qualification/final-input-gate-rebind-v6/refresh_input_gates.py --apply both
```

`--apply inputs` and `--apply input-heads` can refresh a single gate. Apply
creates new local action receipts from the already archived evidence and
supersedes the current gate pointer while preserving its prior history. It
does not refresh remote observations and does not admit the main campaign.
No apply was performed while preparing this version.
