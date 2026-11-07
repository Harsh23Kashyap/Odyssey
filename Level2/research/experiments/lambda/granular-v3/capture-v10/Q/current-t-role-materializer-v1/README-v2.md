# T112 materializer v2

This successor preserves v1 and pins both staged modules by exact SHA-256 and resolved path. It compiles the pinned source bytes directly, rejects a cached module loaded from any other origin, and replaces same-origin cached module objects with freshly loaded pinned code. The emitted T receipt is still derived from the fixed legacy witness and accepted current T01 evidence only after strict W validation. Final output remains isolated under a new Q directory.

The 5-test local suite exercises the actual accepted T proof bytes with synthetic W only; it does not qualify W or authorize execution. No AWS, Lambda, canonical role, or campaign admission is involved.
