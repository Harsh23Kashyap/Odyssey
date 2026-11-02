"""Honest comparison with the last successful AWS helper archive shape.

This module reports byte/count deltas. It never pads, edits, uploads, or fabricates
helper artifacts. Constants are archive metadata copied from the local review
packet for e5b9d493; they are reference targets, not fixture output.
"""
OBSERVED = {
    "finalization.json": 12256,
    "trace-index.json": 17752,
    "chunks.jsonl": 0,
    "uploads.jsonl": 0,
    "collector-s3.jsonl": 0,
    "retained-chunks.jsonl": 0,
    "helper-trace-artifacts.json": 4743,
    "target-process.jsonl": 679486,
}
OBSERVED_SAMPLE_COUNT = 131
OBSERVED_SAMPLE_SPAN_NS = 13_000_063_942

def summarize_artifact_shape(verified_uploads, sample_count, sample_span_ns):
    by_name = {key.rsplit("/trace/", 1)[-1]: value["bytes"]
               for key, value in verified_uploads.items()
               if "/trace/" in key}
    expected_names = set(OBSERVED)
    if set(by_name) != expected_names:
        raise ValueError("helper archive artifact kind/count differs from eight-kind reference shape")
    if type(sample_count) is not int or sample_count <= 0:
        raise ValueError("sampler sample count is invalid")
    if type(sample_span_ns) is not int or sample_span_ns < 0:
        raise ValueError("sampler sample span is invalid")
    return {
        "reference_attempt_id": "e5b9d493-994b-4cee-9768-05be7c1de143",
        "classification": "OFFLINE_OBSERVED_SHAPE_COMPARISON_ONLY",
        "actual_upload_count": len(by_name),
        "expected_upload_count": len(OBSERVED),
        "artifact_bytes": {
            name: {"observed_reference": OBSERVED[name], "offline_actual": by_name[name],
                   "delta_bytes": by_name[name] - OBSERVED[name]}
            for name in sorted(OBSERVED)
        },
        "sampler": {
            "reference_samples": OBSERVED_SAMPLE_COUNT,
            "offline_actual_samples": sample_count,
            "reference_span_ns": OBSERVED_SAMPLE_SPAN_NS,
            "offline_actual_span_ns": sample_span_ns,
            "sample_count_is_timing_dependent": True,
        },
        "synthetic_bytes_created": False,
        "cloud_dispatch": False,
    }
