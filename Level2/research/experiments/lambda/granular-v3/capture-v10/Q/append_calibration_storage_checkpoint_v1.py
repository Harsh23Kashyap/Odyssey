"""Append a receipt-backed calibration checkpoint without changing campaign state."""
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
journal = root.parent / 'ENGINEERING-JOURNAL.md'
marker = '### Calibration settled-outcome and storage checkpoint, 2026-11-08'
terminal = json.loads((root / 'evidence/actions/602d8e934bcb4b838f032a96e43369e4/terminal.json').read_text())
verified = json.loads((root / 'evidence/actions/fa6881520fa6472fb4389adc625f7141/terminal.json').read_text())
assert verified['status'] == 'SUCCEEDED'
assert terminal['result']['state'] == 'PAUSED_LOCAL_ARCHIVE_CACHE'
assert terminal['result']['new_attempts'] == 2
assert marker not in journal.read_text()
note = f'''\n\n{marker}

Readiness action `b1470431765e45eda78a46406ac29f4f` verified all 40 cells with zero new attempts. The native-epoch metadata refresh was installed and checked by action `9fb4afe430a64b2084b90c983a514d28`; this changed metadata bindings, not the frozen worker or controller source.

Calibration action `602d8e934bcb4b838f032a96e43369e4` settled two new attempts, then returned `PAUSED_LOCAL_ARCHIVE_CACHE`. Attempts `b56a27cc-cf06-441e-bb79-d17c7fd5e7ff` and `e34e05ea-6e9e-4e05-9a37-65ae383d4c43`, together with the preceding `f13d8683-3a7c-43f6-8d3b-11e91ea9c775`, each have true correctness, trace-completeness, archive-completeness and benchmark-eligibility flags. Read-only verification action `fa6881520fa6472fb4389adc625f7141` checked the actual ledger and pause receipt. A successful wrapper exit does not establish completion of the calibration block.

The latest attempt's remote-cache manifest has no local raw or pinned file entries; its raw object references record full-object SHA-256 verification. The approved 48 GiB local floor remains unchanged. Two older encoded qualification archives are being audited as recoverable local cache copies. No settled query is retried as part of this recovery. The reserve remains unopened. Discovery, model fitting, confirmation and final archive/reproduction acceptance are not established by these calibration results.
'''
with journal.open('a') as stream:
    stream.write(note)
    stream.flush()
    os.fsync(stream.fileno())
print(json.dumps({'status': 'JOURNAL_CHECKPOINT_APPENDED', 'marker': marker, 'dispatch_performed': False}))
