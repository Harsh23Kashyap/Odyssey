# Current-freeze x86 protocol fixture (v10)

This is an operations-only adaptation of `remote-protocol-x86-v9`. It binds the
same six functional/fault cases and keeps their existing limits, while requiring
the current source freeze (`a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1`),
current canonical build manifest, and newly built current protocol probe identity.
The three probe binaries are resolved from the repository-relative paths in the
identity receipt and rehashed before candidate creation.

`prepare_protocol_suite.py` only prepares a candidate, seed ISO, and fresh QEMU
overlay plus launch wrapper. It does not launch QEMU or Docker. All parent disk,
seal, and VM-guard inputs are required explicitly; no v9 parent defaults are
reused. The candidate remains `NOT_QUALIFIED` and not admission-eligible.

The build identity's `probe_profile` reports the declared Cargo command/profile
configuration (`--release`, `--features lambda`, pinned target, locked/offline,
no profile-specific environment overrides). `canonical_build_profile` is copied
from the campaign's configuration declaration. Neither field claims that
rustc's effective flags were independently observed in each process.

After the current canonical build and protocol-probe build have succeeded, use
the exact terminal receipt paths and hashes from their action records, plus a
fresh protocol suite parent disk/seal/guard and current bundle identities. Example
shape (substitute values from those receipts; do not reuse v9 disk or seals):

```sh
python3 evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/fixture-v10/prepare_protocol_suite.py \
  --bundle-root <current-bundle-root> \
  --bundle-manifest-sha256 <current-selected-files-sha256> \
  --canonical-build-manifest-sha256 b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da \
  --probe-identity evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/build-output-001/protocol-current-binary-identity.json \
  --probe-identity-sha256 <sha256-of-protocol-current-binary-identity-json> \
  --freeze-json evidence/source/freeze.json \
  --canonical-build-action evidence/actions/<current-build-action-id>/terminal.json \
  --probe-build-action evidence/actions/<probe-build-action-id>/terminal.json \
  --parent-disk <fresh-sealed-protocol-parent.qcow2> \
  --parent-disk-sha256 <fresh-sealed-protocol-parent-sha256> \
  --parent-seal <fresh-protocol-parent-seal.json> \
  --host-guard <current-vm-guard.py> \
  --candidate <new-candidate-output-dir> \
  --work-dir <new-preparation-work-dir> \
  --output-share <new-output-share-dir>
```

The command is shown for review only and has not been run. Its preparation step
uses host ISO/overlay tools and writes create-once directories; review the exact
paths and current parent evidence before executing it.
