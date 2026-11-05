# Linux hosted toolchain provisioning candidate

This package is a candidate installer for the pinned Linux x86_64 toolchain. It was not run against the network or installed in this preparation.

## Inputs and outputs

Plan mode reads only the sibling official pin manifests and Rust channel TOML:

```sh
python3 provision_linux_toolchain.py --plan
```

Provisioning requires an externally issued `hosted-native-toolchain-provision-review-v1` review with status `ROOT_APPROVED_HOSTED_NATIVE_TOOLCHAIN_PROVISION`. The review must bind the recipe SHA, official pin hashes, all five archive URL/hash/byte pins, and Linux target. It also requires a new absolute installation prefix:

```sh
python3 provision_linux_toolchain.py --provision \
  --review /path/to/root-provision-review.json \
  --review-sha256 <review-sha256> \
  --install-prefix /isolated/new/prefix
```

The candidate keeps verified archive bytes in `<prefix>/archives/`, extraction trees in `<prefix>/stage/`, installed executables in `<prefix>/bin/`, and writes `<prefix>/toolchain-manifest.json`. Its status is `PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW`. A separate final review must bind the resulting manifest hash and all four executable rows before changing the manifest to the driver’s accepted `ROOT_REVIEWED_HOSTED_NATIVE_LINUX_TOOLCHAIN` status and issuing its `hosted-native-build-linux-toolchain-review-v1` review.

The manifest contains the driver-required `host_target`, `rust_target`, `official_pins`, `rust_std_archive_sha256`, and `tools` object with `cargo`, `rustc`, `cargo_lambda`, and `zig` executable path/hash/size/version rows. It also records archive identities and observed versions. Cargo CLI version is derived from the Rust release plus the channel metadata commit/date suffix; the channel package metadata label `0.97.0` is not emitted as the CLI version.

## Bounds and checks

The installer permits HTTPS from the named official origins only, caps each archive and the combined compressed inputs, checks SHA-256 before extraction, rejects traversal, all symbolic/hard links, special files, duplicate paths, excessive member counts, oversized members, and excessive expanded bytes. Rust package install scripts run only after all five pinned archives are downloaded and validated. Tool executable hashes and version probes are recorded after installation. A failed attempt retains its isolated prefix for explicit review/reconciliation.

Runtime prerequisites are Linux x86_64 and Python 3.11+ standard library (for `tomllib`); no AWS credentials or SDK are used. The bounded tests can run on another platform with:

```sh
python3 -B -m unittest test_provision_linux_toolchain -v
```
