# Fresh v4 strict validator binding

Preserves v3 unchanged. This revision replaces the deferred ambient worker_roles import with an isolated loader of the exact a796 source-manifest worker_roles.py bytes. It verifies manifest SHA, the unique source row, length, SHA and module origin before calling its strict runtime validator. A foreign cached worker_roles module cannot replace the validator. All exact safeids, outer artifact-list, root attestation, metadata and no-main-admission checks remain.

Five tests passed, including a foreign cached validator trap and mutated pinned-source refusal. No actual issuance, deployment, AWS or installation by the author. Root uses this folder's output_role_deployment.py and fresh v4 destinations after independent review; old v3 attestation bytes remain evidence and are not silently rewritten.
