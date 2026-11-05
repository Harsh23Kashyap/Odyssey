"""Fail-closed Phase B trace-index and memory evidence checks."""
from __future__ import annotations

from helper_process_observer import DEFAULT_ADDRESS_SPACE_CAP, ProcessObservationError, validate_summary

RECORD_BYTES = 176
CHUNK_BYTES = 4 * 1024 * 1024
HELPER_ARENA_BYTES = 10 * 1024 * 1024
CHUNK_BUFFER_BYTES = 2 * CHUNK_BYTES


def _int_field(document: dict, name: str) -> int:
    value = document.get(name)
    if type(value) is not int or value < 0:
        raise ValueError(f"TRACE_INDEX_INTEGER_REQUIRED:{name}")
    return value


def validate_remote_trace_index(index: dict, *, expected_attempted_events: int,
                                expected_complete: bool,
                                require_multichunk: bool = False) -> dict:
    if not isinstance(index, dict) or type(index.get("schema_version")) is not int:
        raise ValueError("TRACE_INDEX_SCHEMA")
    if index["schema_version"] != 3:
        raise ValueError("TRACE_INDEX_SCHEMA_VERSION")
    if type(index.get("complete")) is not bool or index["complete"] is not expected_complete:
        raise ValueError("TRACE_INDEX_COMPLETENESS")
    if index.get("writer_pipeline_schema_version") != 2:
        raise ValueError("TRACE_WRITER_PIPELINE_SCHEMA")
    if index.get("written_events_scope") != "DURABLE_COMMITTED_CHUNK_PREFIX":
        raise ValueError("TRACE_WRITTEN_EVENT_SCOPE")
    attempted = _int_field(index, "attempted_events")
    encoded = _int_field(index, "encoded_events")
    durable = _int_field(index, "written_events")
    rejected = _int_field(index, "rejected_events")
    if attempted != expected_attempted_events:
        raise ValueError("TRACE_ATTEMPTED_EVENT_COUNT")
    if encoded > attempted or durable > encoded or rejected > attempted:
        raise ValueError("TRACE_EVENT_COUNTER_ORDER")
    chunks = index.get("chunks")
    if type(chunks) is not list:
        raise ValueError("TRACE_CHUNKS_SHAPE")
    committed_bytes = 0
    committed_events = 0
    for chunk in chunks:
        if not isinstance(chunk, dict):
            raise ValueError("TRACE_CHUNK_ROW_SHAPE")
        size = _int_field(chunk, "bytes")
        if size <= 0 or size > CHUNK_BYTES:
            raise ValueError("TRACE_CHUNK_BYTES")
        committed_bytes += size
        committed_events += _int_field(chunk, "events")
    if committed_events != durable:
        raise ValueError("TRACE_DURABLE_CHUNK_EVENT_ACCOUNTING")
    costs = index.get("collector_costs")
    if not isinstance(costs, dict):
        raise ValueError("TRACE_COLLECTOR_COSTS")
    if costs.get("writer_pipeline_schema_version", 2) != 2:
        raise ValueError("TRACE_COLLECTOR_PIPELINE_SCHEMA")
    committer = costs.get("chunk_committer")
    if not isinstance(committer, dict):
        raise ValueError("TRACE_COMMITTER_METRICS_MISSING")
    fixed = {
        "request_channel_capacity": 0,
        "in_flight_commit_limit": 1,
        "result_channel_capacity": 1,
        "chunk_buffer_count": 2,
        "chunk_buffer_capacity_bytes": CHUNK_BUFFER_BYTES,
    }
    for name, expected in fixed.items():
        if type(committer.get(name)) is not int or committer[name] != expected:
            raise ValueError(f"TRACE_COMMITTER_FIXED_BOUND:{name}")
    high_water = _int_field(committer, "in_flight_commit_high_water")
    committed_chunks = _int_field(committer, "committed_chunks")
    if high_water > 1 or committed_chunks != len(chunks):
        raise ValueError("TRACE_COMMITTER_CHUNK_ACCOUNTING")
    for name in ("writer_wait_count", "writer_wait_ns", "writer_wait_max_ns",
                 "thread_elapsed_ns"):
        _int_field(committer, name)
    thread_cpu = committer.get("thread_cpu_ns")
    if thread_cpu is not None and (type(thread_cpu) is not int or thread_cpu < 0):
        raise ValueError("TRACE_COMMITTER_THREAD_CPU")
    if index.get("configured_producer_wait_ms") != 100:
        raise ValueError("TRACE_PRODUCER_WAIT_POLICY")
    if index.get("record_bytes") != RECORD_BYTES:
        raise ValueError("TRACE_RECORD_BYTES")
    if expected_complete:
        if (attempted != encoded or encoded != durable or rejected != 0
                or committed_bytes < expected_attempted_events * RECORD_BYTES):
            raise ValueError("TRACE_COMPLETE_DURABLE_ACCOUNTING")
    else:
        if durable <= 0 or durable >= attempted or encoded <= durable:
            raise ValueError("TRACE_FAILURE_DURABLE_PREFIX_REQUIRED")
        if committed_bytes < durable * RECORD_BYTES:
            raise ValueError("TRACE_FAILURE_COMMITTED_PREFIX_BYTES")
    if require_multichunk and len(chunks) < 3:
        raise ValueError("TRACE_MULTICHUNK_PRESSURE_NOT_REACHED")
    return {
        "status": "PHASE_B_TRACE_INDEX_VALIDATED",
        "attempted_events": attempted,
        "encoded_events": encoded,
        "durable_events": durable,
        "rejected_events": rejected,
        "committed_chunks": committed_chunks,
        "committed_bytes": committed_bytes,
        "chunk_committer": committer,
    }


def validate_helper_process_summary(summary: dict, *, required_rounds: tuple[int, ...] = (1, 2),
                                    require_expected_exit: bool = False) -> dict:
    validate_summary(summary, DEFAULT_ADDRESS_SPACE_CAP, required_rounds=required_rounds,
                     require_expected_exit=require_expected_exit)
    peaks = summary["max_status_bytes"]
    if peaks.get("VmPeak", 0) <= 0 or peaks["VmPeak"] > DEFAULT_ADDRESS_SPACE_CAP:
        raise ProcessObservationError("HELPER_VMPeAK_OUTSIDE_RLIMIT")
    if peaks.get("VmHWM", 0) <= 0 or peaks.get("VmRSS", 0) <= 0:
        raise ProcessObservationError("HELPER_RSS_SAMPLING_MISSING")
    return {
        "status": "PHASE_B_HELPER_MEMORY_OBSERVATION_VALIDATED",
        "pid": summary["pid"],
        "start_ticks": summary["start_ticks"],
        "rlimit_as_bytes": DEFAULT_ADDRESS_SPACE_CAP,
        "max_vm_peak_bytes": peaks["VmPeak"],
        "max_vmhwm_bytes": peaks["VmHWM"],
        "max_vmrss_bytes": peaks["VmRSS"],
        "sample_count": summary["sample_count"],
        "markers": summary["markers"],
        "terminal_availability": summary.get("terminal_availability"),
        "sampling_coverage_endpoint": ("EXPECTED_SHUTDOWN_EXIT" if require_expected_exit
                                       else "SAMPLER_STOP"),
    }
