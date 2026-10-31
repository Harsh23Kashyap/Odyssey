# Protocol corrections to frozen native integration v1

This successor uses v4 adapter code, retaining v3 original controller/config snapshots for historical reconstruction. It corrects equivalence validation to consume actual native ActionReceipt inputs: absolute root-contained paths with SHA-256 and no byte field. It derives a relative reference only in memory, checks actual bytes and keeps the original receipt unchanged. Native outputs retain their actual relative path/byte/SHA format. The exact equivalence output must appear in terminal.outputs; source/build/index must appear in normalized terminal.inputs. Failed actions, changed results, foreign input paths and changed bytes are rejected.

Static policy metadata is limited to 32 MiB; finite source-reference count is limited to 100,000, sufficient for actual original archived source closure. No dependency is omitted merely to satisfy a smaller cap. The read-only issuer→source_paths roundtrip hashes the actual original source closure without installing policy or issuing gates.

The runbook issuer emits real actions.run_action receipts only after computing actual native equivalence, and does not create synthetic success receipts. No artifact in this directory is itself an admission or a result of cloud execution.

Controller-only historical source classification is an exact finite policy set. Canonical native/config/vendor/Cargo/dependency paths and current build-tool paths are rejected. Actual archived source-object paths are content-addressed. Cache identity is root plus exact policy SHA, with an inode/mtime/size lookup to avoid rehashing megabytes for every native-input classifier call. Full freeze verification still checks actual historical source bytes. The real projected old/current/new worker-map preflight passed 24,413 identical worker inputs; 21,118 added historical references are controller-only.

`validate_epoch_document` is the common complete validator for a candidate document and persisted epoch. The issuer runs it before exclusive publication and in read-only preflight, then reloads the published document. Failed preflight cannot leave a fixed-name unvalidated epoch artifact.
