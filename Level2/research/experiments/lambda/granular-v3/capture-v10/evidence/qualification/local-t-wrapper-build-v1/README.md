# Standalone T wrapper x86 build runner

Code-only candidate. Root must wait for QEMU and other compilers to exit. The runner refuses live QEMU/Cargo/rustc/zig, imports pinned release runner c22 and its native toolchain, verifies a796/native-test/freeze evidence and exact prepared wrapper bytes, and checks the original lock package records before and after building. Production source remains untouched and bytecode is disabled.

It reuses the existing attempt-1 cargo-target through the original release toolchain. The command builds only the separate wrapper using Cargo Lambda x86-64 release, locked/offline resolution and four jobs into fresh output/log paths. It does not run a VM, invoke AWS or execute the witness.

The local floor is 32 GiB plus a 1 GiB margin, observed every 200 ms. Only the owned compiler process group can be stopped. Campaign config 68d and its 48 GiB AWS floor remain unchanged. Logs and failure receipts remain; there is no cleanup or deletion.

Root command after review and VM exit: PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/local-t-wrapper-build-v1/build_wrapper.py --output "$PWD/evidence/qualification/local-t-wrapper-build-v1/build-r1" --execute

Without --execute it prints a code-only plan. Three synthetic tests passed. The author did not import the actual toolchain resolver, run Cargo, build, launch a VM or access AWS.
