# Two missing VM ancestor restore source

`restore.py` is source-only until root review. It uses the existing v2 ordered range reader with 16 workers, 1 MiB ranges, pinned IfMatch/owner/optional VersionId, SDK total attempts 1, and a 30 second maximum SDK read timeout. It decodes the complete three-object tar.gz and validates the embedded canonical index and every content-addressed object. Only the missing run-003 qcow2 and Noble base image are staged. It hashes and fsyncs both before exclusive hardlink publication; existing finals are refused. Failure receipts retain staging files and report last durable selected bytes and attempt history.

Safeguards include campaign lock, no live qemu-system process, protected offline-run image hash and lsof check, initial floor plus remaining output plus 1 GiB, and per-write floor plus remaining output plus 512 MiB. No query/Lambda calls are made. This source does not restore or download anything unless the root explicitly invokes it.

V3 keeps the full remaining selected-byte reservation before each write, so free space and remaining bytes decrease together while the 512 MiB reserve remains intact. V2 is preserved.
