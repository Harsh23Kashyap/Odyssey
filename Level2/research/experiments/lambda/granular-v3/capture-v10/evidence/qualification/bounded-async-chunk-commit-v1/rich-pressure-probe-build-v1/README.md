# Rich pressure probe hosted build candidate v1

Inactive source-bound candidate for the reviewed rich pressure probe. It overlays only src/bin/remote_trace_probe.rs onto source closure 54 and builds the existing Cargo binary with offline locked dependencies and two jobs. Before packaging, the freshly built ELF must pass a 10-second --fail-closed-exhaustion smoke: exit 0 and both required source-bound markers. Capped stdout/stderr and hashes are retained. This is synthetic probe build evidence only; no worker/helper qualification, query, Lambda invocation, deployment, or campaign admission.
