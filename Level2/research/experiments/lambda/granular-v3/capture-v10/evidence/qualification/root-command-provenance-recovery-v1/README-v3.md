# Root command provenance recovery v3

This version preserves the 30 exact command inputs recovered from the specified Codex thread in manifest-v2.json and adds 30 receipt-only gaps from Nov 6 action records. It does not replace or edit v1 or v2.

The transcript bindings hold the recorded commandExecution.command string and commandExecution.cwd as supplied by the thread. They are not reconstructed from action receipt argv. The receipt-only entries in manifest-v3.json bind each action's started.json and terminal.json hashes, status, operation, timestamp, and logical argv, while explicitly stating that the matching direct shell/tool command was not recovered from the specified thread. This distinction matters especially for inner rekey helper receipts: their argv is not the outer Codex exec_command.

The identified rekey chain is represented only at the receipt level where no corresponding exact thread command is present: plan a14b76c8f36b4ae3b4067e85dc96c679, source build publication outer receipt 06a3f7fb4f4d4fb8914694696172e7e6, inner publish receipt c053a2c84ee74ee7acdbad8b82168b1e, and three native-readiness rekey receipts 7f38d2377a1841fca67db20e6db7420f, c6e985d7ec3d48e3be1b54c910bc8b51, 05635390b9eb4c739566a11cabfeca62.

Validation covered all 30 transcript command files and their start/terminal receipt references from v2, plus both receipt hashes and recorded JSON fields for all 30 v3 gaps. It checked unique thread-item IDs, non-overlap between exact command bindings and receipt-only gaps, UTC Nov 6 scope, and the named rekey action IDs. No command was rerun or synthesized. A separate external root-tool transcript was not available in the inspected session paths or bounded-agent response.
