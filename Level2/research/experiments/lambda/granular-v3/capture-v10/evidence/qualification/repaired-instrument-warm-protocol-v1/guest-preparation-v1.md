# AL2023 warm protocol guest preparation

This namespace binds a no-NIC AL2023 guest preparation to the actual rebuilt probe and current frozen helper and launcher. `prepare_guest.py` validates executable identities and emits `guest-launch-plan-v1.json`; it does not stage the image or overlay, create a seed ISO or qcow overlay, execute Docker/QEMU, boot a VM, or access cloud services.

The matrix has eight independently guarded jobs: trace-on and trace-off warm 20-round jobs, two separate fresh-process one-round jobs in each mode, and separate fresh-process one-round fault teardown jobs for `trace_cap` and `collector_sink_failure`. Fault jobs specify their typed fault case and remain separate from ordinary measurement receipts. Each invocation uses the built current probe, current helper and launcher, and isolated pressure fixture. The plan retains the 48 GiB disk floor, 1800 second VM guard, 440 second warm-job budget, and 193 second one-round budget. Guest execution must capture OS release, glibc, and helper ELF dynamic-link metadata before tests.

The VM and container network are disabled. The supplied AL2023 image and Python 3.12 overlay identities are pinned. Trace-off is an explicit fixture argument with detailed-event suppression asserted by the fixture and audit. These jobs remain protocol diagnostics and do not establish campaign qualification.
