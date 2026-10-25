# AL2023 local runtime follow-up

## Status and scope

This packet investigates the AWS Lambda `provided.al2023` runtime environment after the grouped allocation fix removed the 672 KiB failure but the live AWS allocation at 65,543 bytes still returned `ENOMEM` with about 14.2 MiB live and 40.89 MiB virtual size against a 40 MiB limit.

Public ECR digest and manifest reads are complete. Both image archives were recovered with the pinned local crane binary. Their config and every uncompressed layer diff ID were verified; neither archive has been extracted into a complete root filesystem. A selected 58.4 MiB Python `/var/lang` overlay was extracted from the donor archive, hashed per file, and independently verified. No container or VM was launched, no Lambda call was made, and no runtime compatibility or deployment qualification is claimed.

## Pinned images and archive evidence

AWS identifies `public.ecr.aws/lambda/provided:al2023` as the Lambda OS-only base image. The mutable tags observed and immutable references are recorded in `resolved-image-identities-v1.json`.

- Base `provided.al2023`: root index `sha256:612c98f126c2a95e77a016d56fed50a83055e11d636132ee6ebdd461f01b9617`; linux/amd64 manifest `sha256:2161c8c439f558301813c62d11f013ce43ae425d9a1c18274781b710341583a1`; config `sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506`; verified archive 120,753,664 bytes, SHA-256 `36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091`.
- Python 3.12 donor: root index `sha256:25aee9bac65f131c5d090d3e3a36ccf232d65cf3e6c1dbd0bffd43ca7ce34406`; linux/amd64 manifest `sha256:c73d459e2dcaefa83c47c095560ad164d732251312b3371c7a49c46f1c4d4ff5`; config `sha256:a857a8c8631a243d6c765f888627ecfb55c3c8d12d1287767384793b4999a7da`; verified archive 531,168,256 bytes, SHA-256 `b44a0295aae451e156a579dfe2d695d8294baa0582df8ab81f124be965221b57`.

The archives are under `images/`. Recovery receipts bind each archive to its pinned manifest and verify all layer diff IDs. Each archive is below the 512 MiB cap. Recovery used `recover_ecr_lambda_image_v2.py` and the locally built crane binary; its build receipt and both recovery actions are in the project action ledger.

## Correct layer metadata and Python overlay plan

Use only `*-member-inventory-v3.json` and `python312-donor-elf-dependencies-v3.json` for overlay planning. The earlier v1 inventories used outer archive encounter positions; v2/v3 corrected layer identity to use the ordered `manifest.json` `Layers` array and exact member-set checks. OCI whiteout and opaque-directory markers are included and applied in manifest order by the v3 dependency and overlay planners. Preserve earlier records as historical attempts; do not use them to construct an overlay.

The provided image contains the `/var/lang` directory but no entries beneath it. The Python donor's required interpreter and libraries are under its `/var/lang`. The dependency scan inspected 101 selected donor ELF files via bounded temporary copies (about 55.7 MiB, removed afterward). Their `DT_NEEDED` names have no unresolved entries against the target base plus the donor Python prefix. Base image library names satisfy libc, loader, OpenSSL, and most extension dependencies. The selected donor prefix supplies `libpython3.12.so.1.0`, `libcrypt.so.2`, `libgdbm.so.6`, and `libgdbm_compat.so.4`. This name-level match does not prove symbol-version or runtime compatibility.

`images/al2023-python-overlay-plan-v3.json` is the selected overlay manifest. It selects 599 regular files and 37 directories totaling 61,195,800 bytes (58.4 MiB): Python 3.12 executable, standard-library source and extension modules, `libpython`, and the three required donor support libraries. It excludes build configuration/object files, site packages, tests and development tools, bytecode caches, headers, donor `/lib64`, `/usr/lib64`, OpenSSL, CA files, and all other system trust material. The selected entries use manifest layer indices and enforce safe in-prefix link closure. The extracted overlay is at `images/python312-overlay-run001/`; `images/python312-overlay-run001-verification.json` independently verifies every file hash, size, mode, path set, and directory mode. The target runtime has not executed it.

`extract_python_overlay_v1.py` extracted only those exact regular files and directories, with archive, entry-count, individual-file, and total-byte caps, validating the recovery receipt, plan, layer order, exact source member set, final sizes, modes, and output hashes. It refuses overwrite and did not run Docker or extract the image root filesystem.

## Prepared sealed-VM smoke recipe

`guest_al2023_compat_preflight_v1.sh` is prepared for the existing sealed x86_64 qualification VM. The guarded work/output/seed/launch bundle is in `preflight-run001-work/`; its status is `PREPARED_NOT_LAUNCHED`. It loads the pinned base archive locally, verifies the image ID and archive SHA, rechecks every overlay file hash inside the container, checks the hashes of all six current candidate dynamic ELFs, and separately checks the diagnostic ELF (`77358a...`) without replacing any production artifact. It mounts the selected Python tree read-only at the existing empty `/var/lang`, sets `PYTHONHOME=/var/lang` and process-local `LD_LIBRARY_PATH=/var/lang/lib`, and runs offline with read-only root, existing CPU/memory/pid limits, dropped capabilities, and `--pull=never`. It imports the fixture modules, records Python, glibc, OpenSSL, SSL trust-path, CA-file hash and certificate count, then checks each ELF with `ldd -v` (or the exact AL2023 loader `--list` fallback). It does not run the worker, pressure fixture, or Lambda. No VM has been launched. The earlier Python-only `guest_al2023_python_smoke_v1.sh` remains available as a narrow diagnostic.

The target's CA bundle must be discovered from Python's `ssl.get_default_verify_paths()` inside this exact pinned base and recorded by path, bytes, SHA-256, certificate count, and OpenSSL version. The fixture must use the target's trust file and preserve certificate hostname validation and `SSL_CERT_FILE` behavior. Do not assume Debian's `/etc/ssl/certs/ca-certificates.crt` exists in AL2023, and do not overlay donor CA content.

## Runtime qualification sequence

After root review, use the prepared sealed no-NIC x86_64 VM to:

1. Review `images/python312-overlay-run001-verification.json` and the prepared launch receipt; the selected overlay is already extracted and independently hash-checked.
2. Run `guest_al2023_compat_preflight_v1.sh`; inspect import failures, `DT_NEEDED`, GLIBC/OpenSSL symbol versions, and the native CA path before any fixture change.
3. If and only if preflight passes, adapt the bounded full-truststore fixture to select the AL2023 CA file and exact overlay Python. Keep all existing memory, CPU, process, read-only, no-network, candidate identity, and archive verification guards.
4. Only after the compatibility preflight passes, compare the same fixture and inputs with the previous Debian baseline. Keep this as local AL2023 runtime-environment evidence; it cannot establish a Lambda success or replenish the exhausted Lambda invocation budget.

## Existing recovery helper

The original `evidence/qualification/readiness-failure-9f80/image-recovery/recover_pinned_image.py` remains unchanged and hard-pinned to the historical Python Bookworm image. `recover_ecr_lambda_image_v1.py` is the initial repository-restricted adaptation; `recover_ecr_lambda_image_v2.py` uses the verified local crane binary, pins its SHA-256, checks the build receipt, and bounds digest/manifest calls to 90 seconds and archive pull to 600 seconds. Neither helper invokes Docker or extracts image members.

## References

- [AWS Lambda AL2023 runtime guide](https://docs.aws.amazon.com/linux/al2023/ug/lambda.html)
- [AWS AL2023 minimal container image](https://docs.aws.amazon.com/linux/al2023/ug/minimal-container.html)
- [AWS Compute Blog: Amazon Linux 2023 runtime for Lambda](https://aws.amazon.com/blogs/compute/introducing-the-amazon-linux-2023-runtime-for-aws-lambda/)
