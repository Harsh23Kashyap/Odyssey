# AL2023 current-build full-bootstrap adapter

This is an isolated sibling of the Debian-based v1 packet. It binds the current source freeze and x86 build manifest but stages no canonical input and runs no VM or container by default.

## Source-only check

From the capture-v10 root, run:

    python3 -B evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-v2/prepare.py
    python3 -B -m unittest discover -s evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-v2 -p 'test_*.py' -v

After independent disk-headroom review, prepare.py --stage materializes the canonical fixture and current binary bundle. It keeps the 48 GiB floor and staging headroom gates.

The existing base image archive and Python overlay are bound by exact SHA values from source-identity.json. vm_prepare.py requires their paths and pins, a sealed parent disk, fixture and bundle manifest pins, and an existing reviewed host guard. It prepares a no-NIC QEMU overlay only; it does not launch QEMU. It checks the parent disk filesystem has floor plus 3 GiB and rejects work/output paths on a different filesystem. The generated launch-storage-guard.sh is the intended launch entrypoint after separate approval; it wraps the 100 ms floor guard around the 1800 second QEMU lifecycle guard.

The guest verifies the fixture and bundle manifests again, loads the pinned AL2023 image, checks the exact Docker image ID, copies and verifies the Python overlay, validates a disposable outer-guest TLS pair, and runs target OS/glibc/Python/OpenSSL and current ELF preflight before the full Q6 local-mock fixture. The current binaries run only in the pinned AL2023 container with the Python overlay mounted at /var/lang. Test TLS private key material is removed before any result archive is assembled.

## Qualification limits

All runtime work is pending. This adapter alone proves no execution, Linux compatibility, 64 MiB whole-process memory result, producer-wait result, warm-on/off matrix, fresh controls, fault teardown, or admission. Container memory is an execution bound, not a Lambda memory prediction. Worker fixed heap remains 16 MiB, helper address-space limit remains 40 MiB, total telemetry budget remains 64 MiB, and the producer wait remains 100 ms.
