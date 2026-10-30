# Accepted readiness to DuckDB reference crosscheck

This is a linked, read-only crosscheck of the accepted 40-cell readiness matrix against the 20 existing DuckDB query/scale reference files. It validates the current readiness ledger/provenance and gate receipt, current worker identity, dispatched request identities, local archived observation object hashes, query-relevant input hashes, reference identities, exact categorical/integer values, and the saved per-reference numeric tolerance for all result rows.

The script compares saved output only. It does not rerun DuckDB or DataFusion, access AWS, read current confirmation or reserve, or mutate raw/derived ledgers. `summary.json` contains per-cell and per-attempt linkage plus all 20 reference hashes. The historical `evidence/references/coverage.json` DataFusion crosscheck status remains `PENDING`; this package supplies separate evidence and does not rewrite that historical file.

Run with `python3 -B evidence/qualification/readiness-duckdb-reference-crosscheck-v1/crosscheck.py --root .` to create a new package directory. The action receipt for the recorded run binds its inputs and output hash.
