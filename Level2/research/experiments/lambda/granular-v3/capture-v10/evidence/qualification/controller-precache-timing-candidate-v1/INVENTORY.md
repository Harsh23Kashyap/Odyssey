# Inventory and source identity

Capture-v10 source files inspected; hashes below identify the exact inputs used.

| File | SHA-256 |
|---|---|
| `python/controller.py` (unchanged) | `9b75ca536d8f524139267d5e64b420710cbc41cb7ef39193a096e09a0b796c15` |
| `python/operations.py` (unchanged) | `c163a9c82294f011e5458ac0eb34e1f876a32d3988a0358a3f18afffdded713d` |
| `candidate.py` | `21c8ee2158829288f1bd1413f2a3390065e4fef777c2ab2e919e4d422efa31a0` |
| `test_candidate.py` | `344cb1ee43aef176812e0aca2c3bcbe1802eb27061a826cf9cbaac8b6b3b914a` |
| `README.md` | `c3504548e25c36f38a21f5a9d8efd4042e6ef15a57a2ff75834f423837c85553` |
| `BOUNDED-DIFF.md` | `87f2e0ad2e4a3dff95e33a65356f2ff59afb8a2a8ffe203792bb1950c9ba1767` |

Only the four packet files above were created in this candidate directory.
Installed controller/timing source, config, gates, ledgers, manifests and worker
files were not modified. No SDK, reserve inspection, archive/body read, native
validator, invocation, or deployment occurred. Qualification remains pending.
