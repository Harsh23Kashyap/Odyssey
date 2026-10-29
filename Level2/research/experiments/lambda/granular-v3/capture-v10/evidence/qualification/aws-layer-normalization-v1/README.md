# Explicit AWS layer comparison boundary

Evidence-only source candidate. Frozen a796 worker_roles.py remains unchanged. layers.py and identical layer_boundary.py project a real AWS Layers list of exactly one dictionary to its exact ARN, requiring equality to the expected one-layer ARN list. Empty, malformed, duplicated, extra or wrong layers fail. Only the Layers field changes in a deep copy; original metadata remains untouched.

candidate_worker_roles.py retains the original strict verifier body under a private name and calls it through this explicit comparison boundary. Its runtime invoke_selected caller therefore checks real SDK metadata with the same canonical semantics as controller.validate_function's layer-ARN comparison. Non-layer configuration fields still pass through the original exact verifier. Main-role behavior is unchanged. The layer_boundary module origin must match the installed source sibling.

Three tests pass, including the actual candidate runtime invocation boundary with a fake SDK, raw metadata preservation, raw persisted expected metadata, wrong layers and other-field mismatch rejection. Installing this controller module requires fresh controller source closure/canonical qualification; no source activation occurred.
