# AL2023 local runtime follow-up

## Status and scope

This is a read-only preparation note for investigating the AWS Lambda `provided.al2023` runtime environment after the grouped allocation fix removed the 672 KiB failure but the live AWS allocation at 65,543 bytes still returned `ENOMEM` with about 14.2 MiB live and 40.89 MiB virtual size against a 40 MiB limit. It does not authorize another Lambda invocation, VM launch, registry lookup, image pull, Docker/container execution, reserve, or promotion. No AL2023 image digest has been resolved in this preparation, so there is no pinned image path or AL2023 runtime result yet.

AWS documentation identifies `public.ecr.aws/lambda/provided:al2023` as the Lambda OS-only base image. The tag is mutable, so any future experiment must resolve it to an immutable `public.ecr.aws/lambda/provided@sha256:<64 lowercase hex>` reference and record the root index digest, selected `linux/amd64` manifest digest, config digest, and verified archive hash. The registry digest query must be performed only after separate authorization. The historical Python Bookworm image receipt is not a substitute for this image identity.

## Local binary inspection

`local-elf-runtime-inventory-v1.json` records SHA-256, byte size, ELF dependencies, and maximum referenced GLIBC symbol version for the current run-002 binaries. The dynamic ELF artifacts inspected request `/lib64/ld-linux-x86-64.so.2` and reference at most GLIBC_2.28. The telemetry limit launcher is static. This is compatibility screening only: the current evidence does not prove that these artifacts execute successfully against AL2023's exact loader, glibc, OpenSSL, or libraries. Check all binaries with `ldd` and execute the existing non-destructive probe checks inside the exact pinned AL2023 image before making any runtime compatibility claim.

## Image and Python runtime path

Keep the official Lambda OS-only AL2023 image as the runtime base. Do not transplant Debian's loader, glibc, OpenSSL, or CA bundle into it. For the Python-driven fixture, recover a separately digest-pinned AWS Lambda Python image from `public.ecr.aws/lambda/python:3.12` as a donor and extract only the interpreter, Python standard library, and interpreter-specific support files needed by the fixture. Do not overlay donor `/lib64`, `/usr/lib64`, `/etc/ssl`, or `/etc/pki` onto the `provided.al2023` root. Prefer a Python 3.12 build that can load against the target's own AL2023 shared libraries; establish that in the target image with `ldd`, `python3 -VV`, `python3 -c 'import ssl; print(ssl.OPENSSL_VERSION); print(ssl.get_default_verify_paths())'`, and an import smoke for the exact fixture modules. If any required native dependency cannot be satisfied by the base image, stop and document it rather than copying a different distribution's glibc or OpenSSL.

Discover the target image's CA trust configuration from Python's `ssl.get_default_verify_paths()` and filesystem metadata inside the exact pinned base. Record the chosen CA file path, byte length, SHA-256, certificate count, and OpenSSL version. Adapt the fixture to use that exact CA file and append its mock CA only in its temporary fixture copy; preserve hostname verification and `SSL_CERT_FILE` behavior. Do not assume the Debian path `/etc/ssl/certs/ca-certificates.crt` exists in AL2023.

## Bounded preparation commands for a separately authorized follow-up

1. Resolve both image tags using the pinned `crane` version and record returned immutable references before any pull:

   ```sh
   crane digest public.ecr.aws/lambda/provided:al2023
   crane digest public.ecr.aws/lambda/python:3.12
   crane --platform linux/amd64 digest public.ecr.aws/lambda/provided:al2023
   crane --platform linux/amd64 digest public.ecr.aws/lambda/python:3.12
   ```

2. Substitute only the returned immutable digest references into the daemonless recovery helper. Recover each image into a new, non-existing output path under a dedicated `images/` directory. Enforce a 512 MiB per archive cap, verify config and all layer diff IDs, and record archive SHA-256. No Docker daemon is needed for archive recovery.

3. Inspect the pinned base and donor layer metadata without extracting unbounded files. Use a rootfs manifest with member count and expanded-byte caps. Produce a selected Python runtime overlay manifest that lists every included donor file, byte size, and SHA-256. Exclude the donor loader/glibc/OpenSSL/CA files by explicit path rules.

4. In an isolated no-network x86_64 guest/container, run the loader and import checks against the target AL2023 base. Record exact `ldd` output, `getconf GNU_LIBC_VERSION`, Python version/build, OpenSSL version, CA file identity, and fixture import result. Then run the existing bounded local fixture under the same CPU/memory/pid/read-only limits, changing only its Python executable and CA-file discovery. Preserve the previous Debian result as a separate environment-specific baseline.

5. Compare virtual address size and allocation outcomes on the exact same fixed inputs and limits. AL2023 results are a runtime-environment comparison only; they do not establish Lambda success or change the exhausted Lambda-cell budget.

## Existing local recovery capability

The existing `evidence/qualification/readiness-failure-9f80/image-recovery/recover_pinned_image.py` verifies a digest-pinned image's linux/amd64 Docker-load archive without a Docker daemon. It is hard-pinned to a Python Bookworm image. Preserve it unchanged. A future AL2023 adaptation should accept only the two explicit ECR Public repositories above with a full immutable SHA-256 digest, reuse the same archive/config/layer verification and caps, and record the image reference in the receipt. The archived Bookworm image is historical evidence and must not be presented as AL2023.

## References

- [AWS Lambda AL2023 runtime guide](https://docs.aws.amazon.com/linux/al2023/ug/lambda.html)
- [AWS AL2023 minimal container image](https://docs.aws.amazon.com/linux/al2023/ug/minimal-container.html)
- [AWS Compute Blog: Amazon Linux 2023 runtime for Lambda](https://aws.amazon.com/blogs/compute/introducing-the-amazon-linux-2023-runtime-for-aws-lambda/)
