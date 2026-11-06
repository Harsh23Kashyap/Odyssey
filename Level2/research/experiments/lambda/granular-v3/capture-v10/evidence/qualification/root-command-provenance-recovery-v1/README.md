# Root command provenance recovery v1

This is a staged, root-review-only supplement for selected Nov 6, 2026 source17 actions in thread `01a14ea6-1fc4-7452-9e4d-bdd891c5eca4`.

Each `command_inputs/*.txt` file preserves one `commandExecution.command` value from the Codex app thread history as UTF-8 bytes. Its matching manifest entry records the command item ID, the recorded working directory, and byte count/SHA-256. The recorded command includes the shell wrapper as shown by the thread renderer; it has not been unwrapped or regenerated.

The action receipt’s `logical_argv` and `why` fields remain separate from that command text. The manifest points to the existing `started.json` and `terminal.json` receipt bytes and hashes. Receipt linkage uses an action ID observed in transcript output when it matches, otherwise a unique exact operation name among Nov 6 receipts.

Only the named thread and matching source17 root-review, installation, publication, metadata, commit, and journal calls were selected. No entire transcript was copied. No command was run again, and no AWS, login, source, or journal action was performed by this recovery. The separate subagent review confirmed it has no external transcript path beyond the live thread; this supplement uses the specified Codex thread history directly.

See `manifest-v1.json` for the complete mapping and any explicit missing/ambiguous links. Nothing here changes original action receipts.
