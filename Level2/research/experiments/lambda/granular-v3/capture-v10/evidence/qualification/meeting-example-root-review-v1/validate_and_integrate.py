"""Cross-check meeting explanations against archived records before integration."""
import argparse
import hashlib
import itertools
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/"
EXAMPLE = BASE + "meeting-example-v4/meeting-example-v4.json"
NOTE = BASE + "meeting-example-v4/meeting-example-v4.md"
PINS = {
    EXAMPLE: "6c799564b1d569caa620d8d51bb41a28e99d2765f216e0a3aee83b7e67de4bcb",
    NOTE: "516d6eaf8de772b6d74ecf962a8dba6a57d27002b47ecbcc4909157ea9cf0adf",
}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for part in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def checked(relative, expected=None):
    path = Path(relative)
    need(not path.is_absolute() and ".." not in path.parts, "UNSAFE_REFERENCE")
    current = ROOT
    for part in path.parts:
        current = current / part
        need(not current.is_symlink(), "SYMLINK_REFERENCE")
    need(current.is_file(), "MISSING_REFERENCE:" + relative)
    if expected:
        need(digest(current) == expected, "REFERENCE_HASH:" + relative)
    return current


def verify():
    for relative, sha in PINS.items():
        checked(relative, sha)
    document = json.loads(checked(EXAMPLE).read_text())
    current = document["current_hosted_local_mock"]
    page = current["page"]
    artifact = current["artifact"]
    archive = checked(artifact["path"], artifact["sha256"])
    index_ref = current["trace_index"]
    with zipfile.ZipFile(archive) as source_zip:
        index_bytes = source_zip.read(index_ref["zip_member"])
    need(len(index_bytes) == index_ref["bytes"] and
         hashlib.sha256(index_bytes).hexdigest() == index_ref["sha256"], "TRACE_INDEX_BYTES")
    metadata = json.loads(index_bytes)["metadata"]
    file_metadata = metadata["parquet/file/" + page["file_id"]]
    column_metadata = metadata[page["column_catalog_key"]]
    need(str(file_metadata["id"]) == page["file_id"] and
         file_metadata["location"] == page["file_location"], "FILE_CATALOG")
    need(column_metadata == {key: page[key] for key in ("codec", "column_path", "physical_type")},
         "COLUMN_CATALOG")
    expected_range = "Some(FileRange { start: %d, end: %d })" % (
        page["file_range"]["start_byte"], page["file_range"]["end_byte"])
    need(file_metadata["range"] == expected_range, "FILE_RANGE_METADATA")
    reference = current["diagnostic"]
    diagnostic = json.loads(checked(reference["path"], reference["sha256"]).read_text())
    original = diagnostic["parquet_page_example"]
    for field in ("file_id", "column_id"):
        need(type(page[field]) is str and page[field] == str(original[field]), "EXACT_U64:" + field)
    need(page["page_entity_id"] == str(original["page_id"]), "PAGE_ENTITY")
    need(page["row_group"] == original["row_group_id"], "ROW_GROUP")
    records = original["metadata_records"]
    ordinal = next(r for r in records if r["boundary"] == "parquet.page.reader_ordinal")
    sizes = next(r for r in records if r["boundary"] == "parquet.page.sizes")
    need(page["reader_id"] == str(ordinal["value_a"]), "READER_ID_SLOT")
    need(page["page_ordinal"] == ordinal["value_b"] == 0, "PAGE_ORDINAL_SLOT")
    need((page["compressed_page_bytes"], page["uncompressed_page_bytes"]) ==
         (sizes["value_a"], sizes["value_b"]), "PAGE_BYTES")
    for boundary, field in (("parquet.page.decode_setup", "page_decode_setup_ns"),
                            ("parquet.codec.decompress", "nested_codec_decompress_ns")):
        record = next(r for r in original["records"] if r["boundary"] == boundary and r["kind"] == 2)
        need(page["spans"][field] == record["duration_ns"], "RECORDED_DURATION:" + boundary)
    for source in current["id_derivation_sources"]:
        checked(source["path"], source["sha256"])
    source = checked("vendor/parquet-56.2.1/src/file/serialized_reader.rs").read_text()
    need('context.counter("parquet.page.reader_ordinal", reader_id.unwrap_or(u64::MAX), *ordinal);'
         in source, "COUNTER_SLOT_SOURCE")
    need(current["campaign_admission"] is False and
         current["fixture_reported_external_effects"] == diagnostic["external_effects"] and
         current["fixture_reported_external_effects"]["lambda_invoked"] is False,
         "FIXTURE_CLASSIFICATION")
    proof_ref = current["full_readback_proof"]
    proof = json.loads(checked(proof_ref["path"], proof_ref["sha256"]).read_text())
    need(proof["full_get"]["sha256"] == current["artifact"]["sha256"], "ARTIFACT_READBACK")

    historical = document["historical_v2_lambda"]
    raw_ref = historical["provenance"]["raw_ledger"]
    ledger = checked(raw_ref["path"], raw_ref["sha256"])
    with ledger.open("rb") as handle:
        line = next(itertools.islice(handle, raw_ref["record_line"] - 1, raw_ref["record_line"]))
    need(hashlib.sha256(line).hexdigest() == raw_ref["line_sha256_including_newline"], "HISTORICAL_LINE")
    record = json.loads(line)
    observation = record["observation"]
    need(record["cell_id"] == historical["cell"] and
         observation["request_id"] == historical["request_id"], "HISTORICAL_IDENTITY")
    nodes = {n["node_id"]: n for n in observation["payload"]["operator_metrics"]}
    aliases = {"elapsed_compute_ns": "elapsed_compute", "join_time_ns": "join_time",
               "build_time_ns": "build_time", "build_mem_used_bytes": "build_mem_used"}
    for join in historical["hash_joins"]:
        node = nodes[join["node_id"]]
        need(node["name"] == "HashJoinExec" and node["parent_id"] == join["parent_id"], "JOIN_NODE")
        for partition in join["partition_metrics"]:
            values = {m["name"]: m["value"] for m in node["metrics"]
                      if m["partition"] == partition["partition"] and not m["labels"]}
            for name, value in partition.items():
                if name != "partition":
                    need(values[aliases.get(name, name)] == value, "JOIN_METRIC:" + name)
    for exchange in historical["repartitions"]:
        node = nodes[exchange["node_id"]]
        need(node["name"] == "RepartitionExec", "EXCHANGE_NODE")
        for partition, value in exchange["partition_ns"].items():
            matches = [m for m in node["metrics"] if m["name"] == "repartition_time"
                       and m["partition"] == int(partition) and not m["labels"]]
            need(len(matches) == 1 and matches[0]["value"] == value, "EXCHANGE_METRIC")
    return document


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--append-journal", action="store_true")
    args = parser.parse_args()
    document = verify()
    if args.append_journal:
        journal = ROOT.parent / "ENGINEERING-JOURNAL.md"
        marker = "### Source-verified meeting examples, 6 November 2026"
        need(marker not in journal.read_text(), "ALREADY_INTEGRATED")
        note = checked(NOTE).read_text()
        note = note.replace("# Meeting example v3: page trace and historical join", marker)
        note = note.replace("\n## ", "\n#### ")
        note = note.replace("meeting-example-v3.json", "meeting-example-v4.json")
        note += ("\nThe companion is [the exact v4 evidence record](capture-v10/" + EXAMPLE +
                 "). Earlier drafts are retained: v1 rounded large IDs, v2 mislabeled the reader ID, "
                 "and v3 did not clearly distinguish fixture effects from artifact archival. "
                 "The corrected explanation was checked against the raw diagnostic, source hook, "
                 "full-readback receipt and historical ledger metrics. Nanosecond storage does not "
                 "establish nanosecond accuracy. The page setup timer does not measure all value "
                 "decoding or Arrow construction. A current Lambda walkthrough and a prediction "
                 "using newly fitted coefficients remain pending.\n")
        with journal.open("a") as handle:
            handle.write("\n\n" + note)
    print(json.dumps({"status": "CROSS_SOURCE_MEETING_EXAMPLE_VERIFIED",
                      "journal_appended": args.append_journal,
                      "fixture_lambda_invoked": False,
                      "historical_cell": document["historical_v2_lambda"]["cell"],
                      "real_model_fit": False, "reserve_access": False}, sort_keys=True))


if __name__ == "__main__":
    main()
