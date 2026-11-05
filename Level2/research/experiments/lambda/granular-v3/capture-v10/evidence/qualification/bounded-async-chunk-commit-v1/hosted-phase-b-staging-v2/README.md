# Inactive Phase B staging v2

This version preserves the earlier staging candidate and binds the current native helper and launcher, synthetic probe, AL2023 image, Python overlay, and frozen fixture source. It is an inactive workflow candidate; it does not run Docker, a VM, a query, or Lambda during preparation.

The loader reads four retained archives: the native result ZIP, the synthetic probe result ZIP, the pinned AL2023 image tar, and the Python overlay tar.gz. It validates each archive's full SHA-256 and byte count before extracting only the reviewed binaries or files. The native manifest SHA-256 is 654a841d3de2062d03e9c51e80e2f05e2d6ee611d36bbdd3dd4fe6808603a8d8. The helper and launcher are staged at staged-inputs/bin/telemetry-extension and staged-inputs/bin/telemetry-limit-launcher, with hashes 180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430 and 171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b.

The synthetic probe archive is retained under a full-readback S3 proof. The loader finds its nested hosted-native-result.tar.gz, extracts only native-output/bin/remote-trace-probe, and validates ELF64 little-endian x86_64, mode 0755, 11,416,840 bytes, and SHA-256 c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc. This synthetic tool is not the production helper or a worker qualification.

The overlay archive contains 599 files, 40 directories including required implicit parents, and 61,195,800 bytes of file payload. Extraction is checked against the separately pinned normalized inventory. The staged python-overlay-root/overlay-files.sha256.json is the original raw 156,215-byte manifest, SHA-256 44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04; it is not replaced by the normalized inventory.

The loader also copies the exact 26-file frozen fixture-source snapshot into the ephemeral hosted checkout and verifies its paths, modes, sizes, and hashes. The candidate workflow is stored here as evidence and is not in .github/workflows. It requires separately root-approved input and execution reviews before a future run.

The existing fixture policy remains pinned: no Docker pull or network, the exact AL2023 image ID, launcher RLIMIT_AS 40 MiB, container memory/swap 192 MiB, 2 CPUs, 96 PIDs, 96 MiB tmpfs, and a 300-second fixture timeout. Tests exercise safe archive handling and fixed identity bindings; they do not download, load the image, execute Docker, or perform qualification.
