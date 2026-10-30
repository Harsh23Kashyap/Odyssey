# Operator auxiliary static descriptors v1

Status: staged package only. The actual 112-cell output has not been generated;
root will run the CLI under the standard `record_command` receipt to a fresh
filename after review.

## Pinned selection

The package reuses the frozen static descriptor parser byte-for-byte from
`operator-static-descriptors-v2/extract_descriptors.py` (SHA-256
`bfadd3664082a3838dd5f666006c41c5dda6200c975fe06fd0fbe47fc03f915e`). It pins
the full input `config/auxiliary-preinvoke-catalog.json` to SHA-256
`9d354cbd1cbb665194192941d2a8cb7a1d3da000354d19425c6c76d1dae774a3`, and
`config/workloads.json` to SHA-256
`74fb35a643f77f79411c88e1f2e81087713c872d80f426bc922e1d1da96a64fa`.

The selected T-cell ID set is frozen as the 14 T01–T14 templates crossed with
the two scale factors, two memory settings, and two target partition settings
(`n=1` and `n=2`). The `n` dimension is not a repeat count. It has 112 unique
IDs and ID-set SHA-256
`b99be9a14cba28c8bf98a12375c110ea5579a192ec36e09e13bd6adaaeba677d`.
The pinned catalog must contain exactly those 112 T cells plus 12 W cells; W
cells are listed as excluded IDs and are never passed to the node descriptor
parser. Wrong catalog counts, missing/foreign T IDs, workload ID drift, and
input hash mismatch fail before node parsing. Both input paths are checked
against their exact configured paths and protected-name aliases are rejected
before file reads. Both input hashes are checked before either JSON document is
parsed.

## Output and provenance

The CLI requires an output filename, creates it atomically inside this package,
and refuses existing, symlinked, protected-name, or outside paths. The output
retains the full original input SHA and labels it as the full 124-cell source
byte serialization. It does not call any filtered serialization hash the
source SHA. It preserves all selected T per-cell identities, plan fingerprints,
and plan hashes, plus the parser hash, selection-code hash, workloads hash, and
excluded W IDs.

## Limits

This descriptor availability is not deployed T qualification, target admission,
or evidence that any T cell is eligible for measurement. It does not read timing
outcomes, generate runtime plans, fit/select models, or call AWS. Positive
`C_Raux` weighting still requires later integration and eligible measured-T
evidence. Existing parser limitations remain: no build/probe side guessing and
no expression/debug-schema parsing.

The later capture design's two conditioning settings and three retained
settings are separate dimensions from this catalog's target-partition `n`
dimension. Do not treat `n=1/2` as replicate runs or substitute it for those
later capture dimensions.

## Tests and run

Run tests in this directory using `python3 -m unittest -v`. Tests use synthetic
fixtures and traps only; they do not generate the actual catalog or access
reserve data. Once reviewed, the standard receipt workflow should run:

```sh
python3 evidence/qualification/operator-auxiliary-static-descriptors-v1/auxiliary_descriptors.py \
  --output auxiliary-static-descriptors.json
```

