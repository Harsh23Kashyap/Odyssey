"""Staged conservative reference estimator; not imported by production."""
import hashlib
import json
import math


def positive(value):
    if type(value) not in (int, float):
        raise ValueError("INVALID_COST_VALUE")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ValueError("INVALID_COST_VALUE") from None
    if not math.isfinite(result) or result <= 0:
        raise ValueError("INVALID_COST_VALUE")
    return result


class CostReference:
    def __init__(self, raw_reference, expected_sha256, auditor):
        if hashlib.sha256(raw_reference).hexdigest() != expected_sha256:
            raise ValueError("COST_REFERENCE_DIGEST_MISMATCH")
        reference = json.loads(raw_reference)
        if reference.get("schema") != "auditor-cost-reference-v2":
            raise ValueError("COST_REFERENCE_SCHEMA")
        if reference.get("auditor") != auditor or set(auditor) != {
                "code_sha256", "source_sha256", "trace_reader_sha256", "function_arn", "version"}:
            raise ValueError("COST_REFERENCE_AUDITOR_MISMATCH")
        expected_policy = {'schema': 'auditor-cost-reference-v2', 'evidence_sha256': '0b2898309cc649764cf8147c1211aed3aa9fc9df855aafa9f3c698952c7d6f67', 'sample_count': 880, 'formula': 'sum-v2: 1+bytes/reference_bytes+objects/reference_objects', 'domain': 'positive byte and object totals each no larger than the verified maxima; reject outside domain', 'cold_estimate': 'max(600,ceil(2*upper*scale))', 'warm_estimate': 'ceil(2*upper*scale)', 'online_upper_scope': 'single locked SessionClient only, never described as globally durable', 'historical_fit_is_not_future_guarantee': True, 'production_installed': False}
        if {key: value for key, value in reference.items() if key not in {"auditor", "reference_bytes", "reference_objects", "upper_seconds"}} != expected_policy:
            raise ValueError("COST_REFERENCE_POLICY_MISMATCH")
        self.bytes = positive(reference["reference_bytes"])
        self.objects = positive(reference["reference_objects"])
        self.upper = positive(reference["upper_seconds"])
        self.has_sample = False

    def scale(self, byte_count, object_count):
        if type(byte_count) is not int or type(object_count) is not int:
            raise ValueError("COST_DIMENSIONS_NOT_INTEGER")
        byte_count, object_count = positive(byte_count), positive(object_count)
        if byte_count > self.bytes or object_count > self.objects:
            raise ValueError("COST_REFERENCE_DOMAIN_EXCEEDED")
        return 1.0 + byte_count / self.bytes + object_count / self.objects

    def estimate(self, byte_count, object_count):
        work = math.ceil(2.0 * self.upper * self.scale(byte_count, object_count))
        return work if self.has_sample else max(600, work)

    def accepted_sample(self, elapsed, byte_count, object_count):
        # Caller must hold its existing audit lock and validate the whole proof.
        elapsed = positive(elapsed)
        scale = self.scale(byte_count, object_count)
        self.upper = max(self.upper, elapsed)
        self.has_sample = True


REFERENCE_SHA256 = 'abe6ca2572ecb5db3d5b8930115ac194071710e6d36528f026aaf047f9b6dbcb'
REFERENCE_AUDITOR_CODE_SHA256 = 'd4565f00e98f95e80cab5c7cbe627030cdeaed3bf60ebbc579bfa2a0958c0639'

def load_reference(root, binding):
    """Require the source-pinned reference for this exact deployed auditor."""
    if binding.get("code_sha256") != REFERENCE_AUDITOR_CODE_SHA256:
        return None
    from pathlib import Path
    root = Path(root).resolve()
    path = root / "python/auditor_job_cost_reference.json"
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError("COST_REFERENCE_PATH_INVALID")
    auditor = {key: binding.get(key) for key in ("function_arn", "version", "code_sha256", "source_sha256", "trace_reader_sha256")}
    return CostReference(path.read_bytes(), REFERENCE_SHA256, auditor)
