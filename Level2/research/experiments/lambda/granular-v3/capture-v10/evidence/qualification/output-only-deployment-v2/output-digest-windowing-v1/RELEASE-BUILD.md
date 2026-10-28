# Windowed output-role release build

The build runner is `run_release_build.py`. Its default invocation is a
read-only preflight. It refuses until the real `native-tests-r2/result.json`
records 14 passing `auxiliary::tests`, exit 0, the pinned candidate and resume
runner, and reuse of the existing `attempt-1/cargo-target`. It also binds the
preserved r1 floor-stop receipt, candidate manifest, local source freeze and
archive verification, and pinned Cargo Lambda/Zig toolchain.

```sh
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_release_build.py
```

Only after root reviews a READY plan and current disk headroom, root may add
`--execute`:

```sh
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_release_build.py --execute
```

The command is the verified Cargo Lambda 1.9.2 shape:
`cargo-lambda lambda build --release --locked --offline --x86-64 --features lambda --bin bootstrap --lambda-dir <attempt-1>/lambda --output-format binary -j 4`.
It reuses the exact existing candidate Cargo target and does not clear or
replace it. Build stdout, stderr and result are separate from r1/r2 test
evidence. The runner polls free space every second and stops/reaps the build
process group below the 48 GiB floor. A successful local build reports ELF
architecture and remains build-only evidence; it does not qualify AL2023,
Lambda execution or campaign admission.
