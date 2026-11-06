# Root command provenance recovery v2

This staged supplement preserves selected November 6, 2026 source17 root-review, installation, publication, metadata, commit, and journal tool inputs from Codex app thread 01a14ea6-1fc4-7452-9e4d-bdd891c5eca4.

Each file under command_inputs is the exact UTF-8 string returned in the thread history's commandExecution.command field. The manifest binds its byte count and SHA-256 to the originating thread item ID and records the exact commandExecution.cwd. The command string is preserved verbatim, including any shell wrapper shown by the transcript; it has not been unwrapped, regenerated, or executed again. No separate exec_command argument was available from the thread API, so the manifest names the source field explicitly.

Action receipts remain untouched. For each selected command, the manifest links its existing started.json and terminal.json by path, size, and SHA-256. It puts the receipt's logical argv and why in a separate field so those descriptions are not represented as shell commands. Receipt mappings use either a transcript action ID that independently matches the receipt, or a unique exact operation receipt within the November 6 local-date window.

The selection is limited to that thread and the matching action operation families. No full transcript was exported. The bounded_build_route subagent confirms that it has no external transcript file separate from the live thread, so this recovery reads the specified thread history directly. No AWS, login, source, deployment, or journal action was performed.

manifest-v1.json is retained as a failed serialization attempt: it contains an invalid literal backslash-n suffix. manifest-v2.json is valid JSON and independently verifies all 30 command files and their 30 action receipt pairs. The original action receipts and v1 artifact were not edited.
