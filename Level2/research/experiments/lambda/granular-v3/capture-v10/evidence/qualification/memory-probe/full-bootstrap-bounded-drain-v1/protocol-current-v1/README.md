# Current x86 protocol probe build

`build_protocol_probes.py` is prepared for the current source freeze and
canonical build manifest. It uses the repository-pinned offline Cargo Lambda
and Zig toolchain, records the three exact commands and x86-64 ELF hashes, and
checks the worker build source closure before and after the build.

After the current canonical build action has a successful terminal receipt and
the `build` gate is current, run it with that manifest's SHA-256:

```sh
python3 evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/build_protocol_probes.py \
  --expected-build-manifest-sha256 b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da
```

The wrapper builds binaries only. It does not execute probes, start a VM, or
establish runtime qualification. Its fixed `build-output-001` path is
create-only; preserve any existing output.
