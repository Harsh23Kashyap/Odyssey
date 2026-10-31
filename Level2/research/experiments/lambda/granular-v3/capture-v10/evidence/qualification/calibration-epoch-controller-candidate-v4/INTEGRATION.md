# Native deployment-index successor

V4 makes one behavioral correction to frozen v3: request verification reads the worker package identity from the real native index's `generation.worker_package_sha256`. The earlier top-level lookup rejected valid native indexes, even with an empty suffix. All other v3 checks and provenance semantics remain.

The unchanged historical-source-map.json deliberately references the pinned independent original controller/config copies under calibration-epoch-controller-candidate-v3. These exact paths remain required by reconstruction; v4 does not claim the old source is newly generated. Native v2 source closure includes v4 code/map plus v3 original copies/map and the rest of the finite reconstruction dependencies.

Thirteen inherited adapter tests pass with the corrected native nested index fixture. The issuer protocol test additionally loads an actual archived native index, validates it using the actual native validate_generation_index, then passes that same object through request verification. Tampering with the nested package identity is rejected.
