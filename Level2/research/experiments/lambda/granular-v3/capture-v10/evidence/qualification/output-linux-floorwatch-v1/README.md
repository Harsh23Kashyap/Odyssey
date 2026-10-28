# Disk-headroom monitor for the prepared output Linux fixture

This separate wrapper preserves the prepared guest scripts and existing deadline/QMP guard. It pins their actual preparation/root-review receipts and seven generated files before launch. Default mode is a read-only preflight; --apply launches only the already prepared guard in a new owned process session.

The VM's 16 GiB overlay means host writes cannot be proven to fit the approximately 2.3 GB initial margin. This monitor polls host free space every 100 ms and requests QMP quit below 48 GiB plus a 1 GiB safety margin. After at most one second waiting for QMP and one second waiting for the guard, it kills and reaps only the process group it created. An abort leaves original guard/guest evidence untouched and produces a separate typed watcher outcome. It never discovers and signals an unrelated PID.

Polling and bounded shutdown do not guarantee zero overshoot or control unrelated filesystem writers. The original deadline guard remains unchanged. A normal wrapper exit is only an owned-process lifecycle outcome; guest results require separate inspection.

```sh
python3 evidence/qualification/output-linux-floorwatch-v1/watch_floor.py --script-sha 0464ac8f82a198b1aa079364be3b737856ce1ec0f7a26064026141012b4d5a00
```

Root may append --apply after reviewing this exact source. Existing floorwatch-r1 outputs refuse reuse. Four offline mocked-process tests passed. Actual local preflight passed with 53,734,674,432 free bytes against a 52,613,349,376-byte stop threshold. Neither author action started a VM, called AWS, or invoked Lambda.
