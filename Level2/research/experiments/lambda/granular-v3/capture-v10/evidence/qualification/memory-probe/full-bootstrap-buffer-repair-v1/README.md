# Buffer repair v1 offline fixture preparation

This new namespace contains unexecuted Q3/Q9 fixture operations for the current x86 build. It preserves all previous fixture and raw-run outputs. The scripts can stage fixtures and prepare guarded VM overlays; they do not start QEMU, call AWS, deploy, or open any reserve. Root review is required before proceeding from preparation to VM launch.

Pinned source freeze: `4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0` (freeze action `03e262ec3d6d4898b2c69f32d755b86b`). Pinned manifest: `7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a`. Pinned build: `ad4680ad1d6d4178a51b59045710f3d0`, terminal status `BUILT_NOT_DEPLOYED`. This recipe is not deployment, local runtime qualification, or AWS qualification.

All operations re-check the exact current freeze, build manifest, build terminal, package paths and query lock. Fixture roots are new: `/tmp/edinburgh-qual/buffer-repair-v1/q3-001` and `q9-001`; prepared output roots are `q3-run001-output` and `q9-run001-output` in this directory.

After root has created a package-identity review action and report for this exact build, the reviewed sequence is:

```sh
python3 evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/review_build.py --build-action ad4680ad1d6d4178a51b59045710f3d0 --expected-manifest-sha256 7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a
python3 evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/stage_q3.py --root-review-action <ROOT_REVIEW_ACTION_ID> --root-review-report <ROOT_REVIEW_REPORT_PATH>
python3 evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/prepare_q3.py
python3 evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/stage_q9.py --root-review-action <ROOT_REVIEW_ACTION_ID> --root-review-report <ROOT_REVIEW_REPORT_PATH>
python3 evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/prepare_q9.py
```

Do not substitute another build or freeze; the pinned checks reject it. Stop after preparation for root review. No QEMU launch command is included.
