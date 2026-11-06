# Root command provenance recovery v4

The exact 30 command inputs recovered from the specified Codex thread remain in manifest-v2.json and are referenced by manifest-v3.json. This version preserves those bindings and the 30 additional Nov 6 source17-related action receipts that have no recovered matching direct command input from that thread.

For 29 receipt-only gaps, the recorded action argv is kept as receipt metadata; it is not promoted to an executed shell command or outer Codex exec_command. For action 06a3f7fb4f4d4fb8914694696172e7e6, the engineering-command receipt records the subprocess argv and working directory. The local record_command.py implementation shows that this wrapper passes its command to subprocess_checked. That supports the recorded subprocess argv only; the enclosing Codex tool-call command remains unavailable.

The identified helper chain is bound to receipts: plan a14b76c8f36b4ae3b4067e85dc96c679, publish outer receipt 06a3f7fb4f4d4fb8914694696172e7e6, inner publish receipt c053a2c84ee74ee7acdbad8b82168b1e, and rekey receipts 7f38d2377a1841fca67db20e6db7420f, c6e985d7ec3d48e3be1b54c910bc8b51, and 05635390b9eb4c739566a11cabfeca62. No unrecorded command text was synthesized and no historical command was rerun.
