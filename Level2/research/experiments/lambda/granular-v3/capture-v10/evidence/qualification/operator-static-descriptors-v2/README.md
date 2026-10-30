# Operator static descriptors v2

Status: hardened staged extractor. v1 is preserved unchanged. The v2 CLI has
not been run against the 160-cell catalog in this step; root will run it under
the repository's standard `record_command` action receipt after final review,
using a fresh output filename.

## CLI input boundary

Before reading input contents, the CLI rejects lexical or resolved path
components containing `reserve` or `sealed`, resolves the candidate, and
requires it to equal the exact capture-v10 `config/preinvoke-catalog.json`
path. Other paths and aliases to other locations are rejected. After reading
that one approved file, its bytes must match the pinned SHA-256
`447ee53f35f3a9ce2c23cbdb1b26691c2000703fc5cb1d399b1466378d882ffd`.
The source path is emitted dynamically from the resolved repository-relative
path in both catalog and per-node provenance.

## Output boundary

The CLI requires an explicit output name and atomically creates it only inside
this package directory. Symlinked parents/targets, existing outputs, and paths
outside the package are rejected. The write uses exclusive temporary creation,
fsync, a no-overwrite hard link, and directory fsync. The package does not
create its own action receipt; execute it through the project's standard
`record_command` workflow so command start, exit, inputs, and artifact hashes
are recorded in the standard action evidence.

## Descriptor validation

Pure parsing/description functions remain usable with synthetic fixtures. The
catalog path adds strict checks for nonempty names/families, positive integer
node and static partition counts, and equality between those partition counts.
Node graphs must be nonempty, acyclic, and have exactly one root; forest input
is explicitly unsupported. Shared nodes remain supported and are tested.
Unknown or malformed precision remains `UNSUPPORTED` with a null numeric value.
Exact zero remains a present exact value; absent remains unavailable.

## Scope and limits

The parser still reads only archived static node precision, name/family,
partition count, parent IDs, and static estimate fields. It does not read timing
outcomes, assign build/probe sides, parse expressions/debug schema widths, fit
models, select features, generate plans, or integrate into runtime. No AWS or
reserve access is part of this artifact.

## Tests

Run from this directory with `python3 -m unittest -v`. Synthetic boundary tests
cover wrong input paths, a symlink alias into a synthetic protected-name trap,
output no-overwrite and symlink rejection, malformed precision, graph cycles,
shared nodes, unsupported forests, invalid metadata, and static estimate
mismatches. They do not open or read any reserve source.

