# Selected-shard archive writer v2

This isolated writer copies the v1 archive core byte-for-byte and binds new source inventories to the audited APFS st_dev transition. It does not issue approvals, call AWS unless a separately authored v2 review is supplied to the explicit execution route, remove local files, or change a qualification gate.

The source/build inventory is fixed to evidence/qualification/filesystem-device-rebind-v1/selected-source-build-manifest-v3/manifest.json, with external shard files under its shards/ directory. Before it accepts a shard it verifies the current source root, the draft transition receipt, the fixed root rederivation review SHA, the old-plan/global/control ancestry, audit totals, and that the receipt binds the exact new global raw and canonical hashes. The root rederivation review explicitly does not authorize upload, query dispatch, or gate updates. Each root review must bind the transition receipt and v2 writer/validator/core identities.

The retained v1 global manifest, v1 per-job manifests, v1 reviews, and original source bytes remain historical and unchanged. The v2 source rows record current st_dev; the rederivation audit states that content SHA, inode, size, mode, mtime, ctime, and link count remained equal. Historical volume UUID continuity is not claimed.

Two fixed control manifests are supported: control-closure-v4/manifest-part-a.json and manifest-part-b.json, each limited to 600 files and 384 MiB raw. Each manifest is matched to its part row in control-closure-v4/index.json, which also binds the transition receipt. Each part requires a distinct v2 root review under its fixed review directory. Their compressed archives remain capped at 512 MiB.

The archive core is byte-identical to v1. It streams bounded multipart uploads and verifies the complete remote object and every archived member. No source deletion or reclaim operation exists. This source package and its local tests do not authorize an archive job.
