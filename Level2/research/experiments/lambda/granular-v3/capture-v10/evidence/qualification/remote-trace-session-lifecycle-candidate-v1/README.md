# Remote trace session lifecycle candidate v1

This is an isolated source candidate for the detached per-session thread cleanup race. Production source is unchanged. The original module copies and the two historical review snapshots are pinned in `source-closure.json` and `source-history/`.

The candidate retains the writer, artifact archive, sampler upload, and receipt `JoinHandle`s. The owner joins only handles reported finished. A different `Begin` waits for joined ownership within the existing IPC command deadline. The deadline is forwarded from the worker chunk IPC server, which keeps the existing timeout. Startup readiness still uses the original 10 second ready wait and 100 millisecond failure receive; any writer that remains live after a failed start is kept in an orphan handle list and blocks a subsequent `Begin` until reaped or the next command deadline expires.

Complete workspace cleanup is gated on a joined writer plus complete trace, archive, and resource evidence. Incomplete finalization paths can still emit an incomplete receipt without deleting the workspace. A channel-disconnected writer result produces a terminal incomplete trace result, so receipt processing does not wait indefinitely. Repeated writer-result polling is idempotent after a result has been observed.

Focused Rust unit tests are included in the copied module. `tests/test_candidate_source.py` checks the isolation, source pins, bounded deadline propagation, startup error preservation, retirement gate, and cleanup rule. Only the Python source guard is run here. This candidate has not been compiled, built, run in the VM, or deployed. The next qualification step should substitute only the two mapped copied files in an isolated build closure and report the exact candidate hashes.
