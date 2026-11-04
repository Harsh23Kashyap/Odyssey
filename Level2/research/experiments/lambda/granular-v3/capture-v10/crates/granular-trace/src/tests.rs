use super::*;

#[allow(dead_code)]
enum OldMetadataKeyForTest {
    Fixed {
        len: u16,
        bytes: [u8; MAX_METADATA_KEY_BYTES],
    },
    Owned(String),
}

#[test]
fn arena_chunk_buffer_keeps_fixed_encoding_and_rejects_overflow() {
    let arena = Arc::new(TelemetryArena::new(MAGIC.len() + RECORD_BYTES).unwrap());
    let mut buffer = TraceChunkBuffer::new(&arena, MAGIC.len() + RECORD_BYTES).unwrap();
    assert_eq!(&buffer.as_slice()[..MAGIC.len()], MAGIC);
    let event = Event {
        sequence: 7,
        offset_ns: 11,
        thread_id: 13,
        span: 17,
        parent: 19,
        boundary: "test.boundary",
        kind: Kind::Instant,
        outcome: Outcome::Ok,
        ids: Ids::default(),
        value_a: 23,
        value_b: 29,
        cpu_ns: 31,
        duration_ns: 37,
    };
    buffer.append(event).unwrap();
    assert_eq!(buffer.len, MAGIC.len() + RECORD_BYTES);
    assert_eq!(buffer.as_slice()[..MAGIC.len()], *MAGIC);
    assert_eq!(
        u64::from_le_bytes(
            buffer.as_slice()[MAGIC.len()..MAGIC.len() + 8]
                .try_into()
                .unwrap()
        ),
        7
    );
    assert!(buffer.append(event).is_err());
    buffer.reset();
    assert_eq!(buffer.as_slice(), MAGIC);
    assert!(arena.used_bytes() <= arena.capacity());
}

#[test]
fn arena_chunk_indexes_are_fixed_capacity_and_round_trip_bounded_fields() {
    let arena = Arc::new(TelemetryArena::new(4096).unwrap());
    let mut index = ArenaArray::<ChunkIndexEntry>::new(&arena, 1).unwrap();
    let original = ChunkRecord {
        ordinal: 9,
        filename: "chunk-00000009.gtrace".to_owned(),
        bytes: 1234,
        sha256: "a".repeat(CHUNK_SHA256_BYTES),
        events: 7,
        first_sequence: 10,
        last_sequence: 16,
    };
    index
        .push(ChunkIndexEntry::from_record(&original).unwrap())
        .unwrap();
    assert_eq!(index.len(), 1);
    assert_eq!(
        index.as_slice()[0].to_record().unwrap().filename,
        original.filename
    );
    assert_eq!(
        index.as_slice()[0].to_record().unwrap().sha256,
        original.sha256
    );
    let entry = index.as_slice()[0];
    assert!(index.push(entry).is_err());
    assert!(arena.used_bytes() <= arena.capacity());
}

#[test]
fn capped_writer_never_writes_past_its_declared_serialization_limit() {
    let mut destination = Vec::new();
    let mut capped = CappedWriter {
        inner: &mut destination,
        remaining: 5,
    };
    capped.write_all(b"12345").unwrap();
    assert!(capped.write_all(b"6").is_err());
    assert_eq!(capped.remaining, 0);
    drop(capped);
    assert_eq!(destination, b"12345");
}

fn directory(name: &str) -> PathBuf {
    let path = std::env::temp_dir().join(format!(
        "granular-{name}-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&path).unwrap();
    path
}
fn config() -> TraceConfig {
    TraceConfig {
        invocation_id: "test".into(),
        memory_budget_bytes: 1 << 20,
        chunk_bytes: 2048,
        control_reserve_bytes: 32 << 10,
        sink_reserve_bytes: 2048,
        spool_cap_bytes: 1 << 20,
        total_cap_bytes: 1 << 20,
        flush_interval_ms: 10,
        producer_wait_ms: 100,
        ..Default::default()
    }
}

#[test]
fn recorder_indexes_are_preallocated_and_fail_closed_at_the_declared_bound() {
    let capacity = max_chunk_entries(&config(), false);
    assert!(capacity > 0 && capacity <= MAX_CHUNKS);
    let mut index = reserve_fixed::<u64>(capacity).unwrap();
    let reserved_capacity = index.capacity();
    for value in 0..capacity {
        ensure_capacity(index.len(), capacity, "test index").unwrap();
        index.push(value as u64);
    }
    assert_eq!(index.capacity(), reserved_capacity);
    assert!(ensure_capacity(index.len(), capacity, "test index").is_err());
}

#[test]
fn remote_chunk_index_capacity_accounts_for_upload_ack_control() {
    let mut cfg = TraceConfig {
        control_reserve_bytes: 12 * 1024 * 1024,
        sink_reserve_bytes: 64 * 1024,
        ..Default::default()
    };
    let live_budget = cfg.control_reserve_bytes / 3;
    let upload_descriptors = (upload_capacity(&cfg) + 2) * UPLOAD_DESCRIPTOR_RESERVE;
    let per_chunk_live =
        CHUNK_CONTROL_ENTRY_RESERVE + UPLOAD_AUDIT_RESERVE + UPLOAD_ACK_MAX_BYTES + 128;
    assert!(live_budget >= MAX_CHUNKS * per_chunk_live + upload_descriptors);
    assert_eq!(max_chunk_entries(&cfg, true), MAX_CHUNKS);

    cfg.control_reserve_bytes = 8 * 1024 * 1024;
    assert!(max_chunk_entries(&cfg, true) < MAX_CHUNKS);
}

#[test]
fn remote_writer_startup_allocates_full_production_index_and_ack_capacity() {
    let (ring_path, ring) = remote_ring("production-index-startup", 8);
    let output = directory("production-index-startup-output");
    let remote = directory("production-index-startup-remote");
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "3141592653589".into(),
        },
        256 * 1024,
        remote_producer_config("production-index-startup"),
    )
    .unwrap();
    let finalization = producer.seal().unwrap();
    let (tx, rx) = mpsc::channel();
    tx.send(finalization).unwrap();
    drop(tx);

    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "production-index-startup".into(),
            enabled: true,
            helper_arena_bytes: 10 * 1024 * 1024,
            chunk_bytes: 4 * 1024 * 1024,
            control_reserve_bytes: 12 * 1024 * 1024,
            sink_reserve_bytes: 64 * 1024,
            spool_cap_bytes: 512 * 1024 * 1024,
            total_cap_bytes: 16 * 1024 * 1024 * 1024,
            max_chunks: MAX_CHUNKS,
            flush_interval_ms: 1_000,
            drain_timeout_ms: 1_000,
            active_timeout_ms: 1_000,
            finalization_wait_ms: 1_000,
            thread_cpu: false,
        },
    )
    .unwrap();
    assert_eq!(writer.effective_chunk_capacity(true), MAX_CHUNKS);
    let summary = writer
        .run(
            rx,
            &output,
            Some(Box::new(InspectSink {
                remote: remote.clone(),
            })),
        )
        .unwrap();
    assert!(summary.complete, "{:?}", summary.failure_reasons);
    assert_eq!(summary.bounded_chunk_index_capacity, MAX_CHUNKS);
    assert!(summary.telemetry_arena_used_bytes <= 10 * 1024 * 1024);

    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}

#[test]
fn production_ten_mib_arena_preserves_multi_chunk_trace_and_full_index() {
    const EVENTS: u64 = 100_000;
    let (ring_path, ring) = remote_ring("production-bounded-arena-multichunk", 4096);
    let output = directory("production-bounded-arena-output");
    let remote = directory("production-bounded-arena-sink");
    let mut producer_config = remote_producer_config("production-bounded-arena");
    producer_config.producer_wait_ms = 100;
    producer_config.finalization_wait_ms = 20_000;
    let producer = RemoteProducer::new(ring.clone(), RemoteClockOrigin {
        monotonic: Instant::now(), unix_epoch_ns: "3141592653589".into(),
    }, 4 * 1024 * 1024, producer_config).unwrap();
    let writer = RemoteWriter::new(ring.clone(), RemoteWriterConfig {
        invocation_id: "production-bounded-arena".into(), enabled: true,
        helper_arena_bytes: 10 * 1024 * 1024, chunk_bytes: 4 * 1024 * 1024,
        control_reserve_bytes: 12 * 1024 * 1024, sink_reserve_bytes: 64 * 1024,
        spool_cap_bytes: 512 * 1024 * 1024, total_cap_bytes: 16 * 1024 * 1024 * 1024,
        max_chunks: MAX_CHUNKS, flush_interval_ms: 1_000,
        drain_timeout_ms: 20_000, active_timeout_ms: 30_000,
        finalization_wait_ms: 20_000, thread_cpu: false,
    }).unwrap();
    assert_eq!(writer.effective_chunk_capacity(true), MAX_CHUNKS);
    let (tx, rx) = mpsc::channel();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let sink_output = remote.clone();
    let handle = thread::spawn(move || writer.run_with_ready(
        rx, &writer_output, Some(Box::new(InspectSink { remote: sink_output })), ready_tx));
    ready_rx.recv_timeout(Duration::from_secs(5)).unwrap().unwrap();
    let context = producer.context();
    for i in 0..EVENTS {
        context.event("production.multichunk", Outcome::Ok, i, 1);
        // This checks allocation/layout and lossless chunking, not debug-build throughput.
        // Keep the real 100 ms timeout; release pressure is qualified separately.
        if i % 64 == 63 { thread::sleep(Duration::from_millis(1)); }
    }
    drop(context);
    tx.send(producer.seal().unwrap()).unwrap();
    drop(tx);
    let summary = handle.join().unwrap().unwrap();
    assert!(summary.complete, "{:?}", summary.failure_reasons);
    assert_eq!(summary.attempted_events, EVENTS);
    assert_eq!(summary.written_events, EVENTS);
    assert!(summary.chunks.len() >= 5);
    assert_eq!(summary.sink_acknowledgements.len(), summary.chunks.len());
    assert_eq!(summary.bounded_chunk_index_capacity, MAX_CHUNKS);
    assert!(summary.telemetry_arena_used_bytes <= 10 * 1024 * 1024);
    assert!(summary.chunks.iter().all(|c| c.bytes <= 4 * 1024 * 1024));
    assert_eq!(records(&remote, &summary).len(), EVENTS as usize);
    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}

#[test]
fn sink_index_capacity_respects_the_memory_budget_and_ack_bound() {
    let cfg = config();
    let with_sink = max_chunk_entries(&cfg, true);
    let without_sink = max_chunk_entries(&cfg, false);
    assert!(with_sink > 0);
    assert!(with_sink <= without_sink);
    assert!(with_sink <= MAX_CHUNKS);
    assert_eq!(UPLOAD_ACK_MAX_BYTES, 512);
}

#[test]
fn metadata_retention_rejects_oversized_values_and_moves_index_at_finish() {
    let path = directory("metadata-bound");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    context.metadata(
        "oversized",
        serde_json::json!("x".repeat(MAX_METADATA_ENTRY_BYTES + 1)),
    );
    let summary = recorder.finish().unwrap();
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "METADATA_VALUE_CAP_EXCEEDED"));
    assert!(!summary.metadata.contains_key("oversized"));
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn borrowed_metadata_serializes_as_legacy_json_object_and_round_trips() {
    #[derive(Serialize)]
    struct Payload<'a> {
        count: u64,
        label: &'a str,
    }

    let path = directory("borrowed-metadata");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    let first = Payload {
        count: 7,
        label: "ready",
    };
    context.metadata_ref(format_args!("fixture/{}", 4), &first);
    let control_after_first = context.shared.metadata_bytes.load(Ordering::Relaxed);
    context.metadata_ref(format_args!("fixture/{}", 4), &first);
    assert_eq!(
        context.shared.metadata_bytes.load(Ordering::Relaxed),
        control_after_first
    );
    let replacement = Payload {
        count: 8,
        label: "ready",
    };
    context.metadata_ref("fixture/4", &replacement);

    let summary = recorder.finish().unwrap();
    let wire = serde_json::to_value(&summary).unwrap();
    assert_eq!(wire["metadata"]["fixture/4"]["count"], 8);
    assert_eq!(wire["metadata"]["fixture/4"]["label"], "ready");
    assert_eq!(summary.metadata.len(), 1);
    assert!(summary.metadata.contains_key("fixture/4"));

    let decoded: TraceSummary = serde_json::from_value(wire).unwrap();
    assert!(decoded.metadata.contains_key("fixture/4"));
    assert_eq!(
        serde_json::to_value(decoded).unwrap()["metadata"]["fixture/4"]["count"],
        8
    );
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn event_metadata_uses_serialized_charge_and_preserves_nested_wire_values() {
    // Mirrors the actual planning-rule event fields emitted by vendored
    // datafusion-optimizer/src/optimizer.rs: rule, pass, and plan_sha256. The
    // nested `test_detail` payload is added to exercise recursive JSON values;
    // it is not claimed to be a captured Q3 field. These unique sequence keys
    // cannot deduplicate. The old owned metadata path charged 256 bytes per
    // JSON node; with this finite control budget that estimate exceeds the cap
    // even though the exact serialized-byte charge fits.
    let mut cfg = config();
    cfg.control_reserve_bytes = 135 * 1024;
    let budget = cfg.control_reserve_bytes / 3;
    let fields: Vec<_> = (0..20)
        .map(|pass| {
            serde_json::json!({
                "rule": "simplify_expressions",
                "pass": pass,
                "plan_sha256": "a".repeat(64),
                "test_detail": {
                    "optimizer": {
                        "node_count": pass,
                        "fingerprint": "b".repeat(32),
                    }
                },
            })
        })
        .collect();
    let mut legacy_charge = 0usize;
    let mut serialized_charge = 0usize;
    for (sequence, value) in fields.iter().enumerate() {
        let key = format!("planning.logical_rule.before/{sequence}");
        let key = MetadataKey::inline_probe(key.as_bytes()).unwrap();
        legacy_charge += key.control_storage_bytes()
            + value_cost(value, MAX_METADATA_ENTRY_BYTES).unwrap()
            + METADATA_ENTRY_CONTROL_OVERHEAD;
        serialized_charge += key.control_storage_bytes()
            + serde_json::to_vec(value).unwrap().len()
            + METADATA_ENTRY_CONTROL_OVERHEAD;
    }
    assert!(
        legacy_charge > budget,
        "fixture must exceed legacy estimate"
    );
    assert!(
        serialized_charge <= budget,
        "fixture must fit byte accounting"
    );

    let path = directory("event-metadata-byte-charge");
    let recorder = Recorder::start(cfg, &path).unwrap();
    let context = recorder.context();
    {
        let _entered = context.enter();
        for value in fields {
            event("planning.logical_rule.before", value);
        }
    }
    assert!(
        context.shared.metadata_bytes.load(Ordering::Acquire) <= budget,
        "serialized event metadata must fit the live control allowance"
    );
    let summary = recorder.finish().unwrap();
    assert!(summary.complete, "{:?}", summary.failure_reasons);
    let wire = serde_json::to_value(&summary).unwrap();
    for pass in 0..20 {
        let key = format!("planning.logical_rule.before/{pass}");
        assert_eq!(wire["metadata"][&key]["rule"], "simplify_expressions");
        assert_eq!(wire["metadata"][&key]["pass"], pass);
        assert_eq!(wire["metadata"][&key]["plan_sha256"], "a".repeat(64));
        assert_eq!(
            wire["metadata"][&key]["test_detail"]["optimizer"]["node_count"],
            pass
        );
        assert_eq!(
            wire["metadata"][&key]["test_detail"]["optimizer"]["fingerprint"],
            "b".repeat(32)
        );
    }
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn event_metadata_control_cap_still_fails_closed() {
    let path = directory("event-metadata-real-cap");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    {
        let _entered = context.enter();
        event(
            "oversized_event",
            serde_json::json!({"detail": "x".repeat(16_000)}),
        );
    }
    let summary = recorder.finish().unwrap();
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "CONTROL_MEMORY_BUDGET_EXCEEDED"));
    assert!(!summary.metadata.contains_key("oversized_event/0"));
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn repeated_borrowed_metadata_uses_the_serialized_bytes_fast_path() {
    use serde::ser::SerializeStruct;
    use std::sync::atomic::AtomicUsize;

    struct Counted<'a> {
        calls: &'a AtomicUsize,
        value: u64,
    }
    impl Serialize for Counted<'_> {
        fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
            self.calls.fetch_add(1, Ordering::Relaxed);
            let mut state = serializer.serialize_struct("Counted", 1)?;
            state.serialize_field("value", &self.value)?;
            state.end()
        }
    }

    let path = directory("metadata-byte-fast-path");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    let calls = AtomicUsize::new(0);
    let value = Counted {
        calls: &calls,
        value: 7,
    };

    context.metadata_ref("same", &value);
    assert_eq!(calls.load(Ordering::Relaxed), 2); // Count, then retain.
    let retained_bytes = context.shared.metadata_bytes.load(Ordering::Relaxed);
    context.metadata_ref("same", &value);
    assert_eq!(calls.load(Ordering::Relaxed), 4); // Count, then byte compare.
    assert_eq!(
        context.shared.metadata_bytes.load(Ordering::Relaxed),
        retained_bytes
    );

    let summary = recorder.finish().unwrap();
    assert_eq!(summary.metadata.len(), 1);
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn borrowed_metadata_fallback_preserves_object_order_and_number_equality() {
    #[derive(Serialize)]
    struct Forward {
        first: u64,
        second: u64,
    }
    #[derive(Serialize)]
    struct Reverse {
        second: u64,
        first: u64,
    }

    let path = directory("metadata-semantic-fallback");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    context.metadata_ref(
        "ordered",
        &Forward {
            first: 1,
            second: 2,
        },
    );
    let retained_bytes = context.shared.metadata_bytes.load(Ordering::Relaxed);
    context.metadata_ref(
        "ordered",
        &Reverse {
            second: 2,
            first: 1,
        },
    );
    assert_eq!(
        context.shared.metadata_bytes.load(Ordering::Relaxed),
        retained_bytes,
        "reordered object fields must remain semantically equal"
    );

    let integer = serde_json::to_value(1_u64).unwrap();
    let float = serde_json::to_value(1.0_f64).unwrap();
    let equal_under_serde_json = integer == float;
    context.metadata_ref("numeric", &1_u64);
    context.metadata_ref("numeric", &1.0_f64);

    let summary = recorder.finish().unwrap();
    let wire = serde_json::to_value(summary).unwrap();
    assert_eq!(wire["metadata"]["ordered"]["first"], 1);
    assert_eq!(wire["metadata"]["ordered"]["second"], 2);
    assert_eq!(
        wire["metadata"]["numeric"],
        if equal_under_serde_json {
            integer
        } else {
            float
        },
        "numeric equality must follow serde_json::Value semantics"
    );
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn arena_metadata_registry_reports_capacity_and_keeps_lexical_wire_order() {
    let path = directory("metadata-arena-registry");
    let cfg = config();
    let min_entry_cost = std::mem::size_of::<MetadataKey>() + METADATA_ENTRY_CONTROL_OVERHEAD + 1;
    let expected_capacity = MAX_METADATA_ENTRIES.min(cfg.control_reserve_bytes / min_entry_cost);
    assert!(std::mem::size_of::<Option<(MetadataKey, MetadataValue)>>() <= min_entry_cost);
    let old_admissible_max =
        MAX_METADATA_ENTRIES.min((cfg.control_reserve_bytes / 3) / min_entry_cost);
    assert!(expected_capacity >= old_admissible_max);
    let recorder = Recorder::start(cfg, &path).unwrap();
    let context = recorder.context();
    context.metadata_ref("z-last", &1_u64);
    context.metadata_ref("a-first", &2_u64);
    let summary = recorder.finish().unwrap();
    assert_eq!(
        summary.bounded_metadata_registry_capacity,
        expected_capacity
    );
    assert!(summary.bounded_metadata_registry_capacity <= MAX_METADATA_ENTRIES);
    let wire = serde_json::to_string(&summary).unwrap();
    assert!(wire.find("a-first").unwrap() < wire.find("z-last").unwrap());
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn q9_captured_metadata_shape_fits_the_worker_control_budget() {
    // This is the exact 329-entry metadata object from the failed Q9 native
    // run's trace index (archive SHA-256 is embedded in the fixture). The
    // ownership split follows the current call sites: plan/ and parquet/
    // still use the owned compatibility API; the other entries use borrowed
    // serialization. It does not replay the Q9 query or its event timeline.
    let fixture: serde_json::Value =
        serde_json::from_str(include_str!("../tests/fixtures/q9-metadata-329.json")).unwrap();
    let entries = fixture["entries"].as_object().unwrap();
    assert_eq!(entries.len(), 329);
    assert!(entries
        .keys()
        .all(|key| key.len() <= INLINE_METADATA_KEY_BYTES));
    assert!(std::mem::size_of::<MetadataKey>() < 128);

    let (ring_path, ring) = remote_ring("q9-metadata-shape", 8);
    let mut config = remote_producer_config("q9-metadata-shape");
    config.control_reserve_bytes = 2 * 1024 * 1024;
    config.node_capacity = MAX_NODE_REGISTRY_ENTRIES;
    config.boundary_capacity = MAX_BOUNDARIES;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1792540931637311000".into(),
        },
        4 * 1024 * 1024,
        config,
    )
    .unwrap();
    let context = producer.context();
    let mut legacy_estimate = 0usize;
    for (key, value) in entries {
        if key.starts_with("plan/") || key.starts_with("parquet/") {
            legacy_estimate += std::mem::size_of::<OldMetadataKeyForTest>()
                + value_cost(value, MAX_METADATA_ENTRY_BYTES).unwrap()
                + METADATA_ENTRY_CONTROL_OVERHEAD;
            context.metadata(key.clone(), value.clone());
        } else {
            let serialized = serde_json::to_vec(value).unwrap();
            legacy_estimate += std::mem::size_of::<OldMetadataKeyForTest>()
                + serialized.len()
                + METADATA_ENTRY_CONTROL_OVERHEAD;
            context.metadata_ref(key.as_str(), value);
        }
    }

    let control_limit = 2 * 1024 * 1024 / 3;
    let compact_control = context.shared.metadata_bytes.load(Ordering::Acquire);
    assert!(compact_control <= control_limit);
    assert!(legacy_estimate <= control_limit);
    assert!(
        legacy_estimate - compact_control >= entries.len() * 400,
        "short-key compaction should reclaim at least 400 control bytes per entry"
    );
    assert!(context.shared.arena.used_bytes() <= 4 * 1024 * 1024);

    let finalization = producer.seal().unwrap();
    assert!(
        finalization.complete_at_seal,
        "{:?}",
        finalization.failure_reasons
    );
    assert_eq!(finalization.metadata.len(), entries.len());
    let wire = serde_json::to_value(finalization).unwrap();
    assert_eq!(wire["metadata"], fixture["entries"]);

    drop(context);
    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn live_long_utf8_metadata_key_is_bounded_deduplicated_and_ordered() {
    let (ring_path, ring) = remote_ring("long-utf8-metadata-key", 8);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1234567890123".into(),
        },
        256 * 1024,
        remote_producer_config("long-utf8-metadata-key"),
    )
    .unwrap();
    let context = producer.context();
    let long_key = "é".repeat(MAX_METADATA_KEY_BYTES / 2);
    assert_eq!(long_key.len(), MAX_METADATA_KEY_BYTES);
    context.metadata_ref("a-short", &1_u64);
    context.metadata_ref(long_key.as_str(), &serde_json::json!({"retained": true}));
    let after_first = context.shared.metadata_bytes.load(Ordering::Acquire);
    let arena_after_first = context.shared.arena.used_bytes();
    context.metadata_ref(long_key.as_str(), &serde_json::json!({"retained": true}));
    assert_eq!(
        context.shared.metadata_bytes.load(Ordering::Acquire),
        after_first
    );
    assert_eq!(context.shared.arena.used_bytes(), arena_after_first);

    let finalization = producer.seal().unwrap();
    assert!(
        finalization.complete_at_seal,
        "{:?}",
        finalization.failure_reasons
    );
    assert!(finalization.metadata.contains_key(&long_key));
    let wire = serde_json::to_string(&finalization).unwrap();
    assert!(wire.find("a-short").unwrap() < wire.find(&long_key).unwrap());
    drop(context);
    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn live_metadata_key_cap_and_arena_exhaustion_fail_closed() {
    let arena = Arc::new(TelemetryArena::new(32).unwrap());
    let too_large = "k".repeat(MAX_METADATA_KEY_BYTES + 1);
    assert!(MetadataKey::from_live_bytes(&arena, too_large.as_bytes())
        .unwrap()
        .is_none());
    assert!(MetadataKey::from_live_bytes(&arena, "é".repeat(40).as_bytes()).is_err());
    assert!(arena.is_failed());
}

#[test]
fn compact_metadata_key_forms_share_textual_equality_and_order() {
    let arena = Arc::new(TelemetryArena::new(1024).unwrap());

    let inline = MetadataKey::inline_probe(b"same-key").unwrap();
    let mut block = arena.allocate_block(8, 1).unwrap();
    block.as_mut_slice().copy_from_slice(b"same-key");
    let arena_key = MetadataKey::Arena(Arc::new(block));
    let historical = MetadataKey::from_historical_string("same-key".to_owned());
    assert!(matches!(&historical, MetadataKey::Inline { .. }));
    assert_eq!(inline, arena_key);
    assert_eq!(arena_key, historical);
    assert_eq!(inline.cmp(&historical), std::cmp::Ordering::Equal);

    // 65 bytes is the first arena-backed live-key size; a historical owned
    // representation with the same text must compare and sort identically.
    let key_65 = "k".repeat(INLINE_METADATA_KEY_BYTES + 1);
    let arena_key_65 = MetadataKey::from_live_bytes(&arena, key_65.as_bytes())
        .unwrap()
        .unwrap();
    assert!(matches!(&arena_key_65, MetadataKey::Arena(_)));
    let owned_65 = MetadataKey::Owned(key_65.clone());
    assert_eq!(arena_key_65, owned_65);
    assert_eq!(arena_key_65.cmp(&owned_65), std::cmp::Ordering::Equal);
    assert!(arena_key_65 < inline);

    let key_513 = "x".repeat(MAX_METADATA_KEY_BYTES + 1);
    assert!(MetadataKey::from_live_bytes(&arena, key_513.as_bytes())
        .unwrap()
        .is_none());
    let historical_513 = MetadataKey::from_historical_string(key_513.clone());
    assert_eq!(historical_513.as_str(), key_513);
    assert!(historical_513 > arena_key_65);
}

#[test]
fn borrowed_and_legacy_metadata_keep_semantic_dedup_and_overwrite() {
    #[derive(Serialize)]
    struct Payload {
        value: u64,
    }

    let path = directory("metadata-compat");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    context.metadata_ref("same", &Payload { value: 1 });
    let first_control_bytes = context.shared.metadata_bytes.load(Ordering::Relaxed);
    context.metadata("same", serde_json::json!({"value": 1}));
    assert_eq!(
        context.shared.metadata_bytes.load(Ordering::Relaxed),
        first_control_bytes
    );
    context.metadata("same", serde_json::json!({"value": 2}));
    let summary = recorder.finish().unwrap();
    let wire = serde_json::to_value(summary).unwrap();
    assert_eq!(wire["metadata"]["same"]["value"], 2);
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn borrowed_metadata_equal_value_race_keeps_one_semantic_entry() {
    use std::sync::{atomic::AtomicBool, Barrier};

    struct SynchronizedValue {
        barrier: Arc<Barrier>,
        first_serialize: AtomicBool,
    }
    impl Serialize for SynchronizedValue {
        fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
            if !self.first_serialize.swap(true, Ordering::AcqRel) {
                self.barrier.wait();
            }
            serializer.serialize_u64(42)
        }
    }

    let path = directory("metadata-equal-race");
    let recorder = Recorder::start(config(), &path).unwrap();
    let context = recorder.context();
    let barrier = Arc::new(Barrier::new(2));
    let workers = (0..2)
        .map(|_| {
            let ctx = context.clone();
            let barrier = barrier.clone();
            thread::spawn(move || {
                let value = SynchronizedValue {
                    barrier,
                    first_serialize: AtomicBool::new(false),
                };
                ctx.metadata_ref("same", &value);
            })
        })
        .collect::<Vec<_>>();
    for worker in workers {
        worker.join().unwrap();
    }

    let summary = recorder.finish().unwrap();
    assert_eq!(summary.metadata.len(), 1);
    let wire = serde_json::to_value(&summary).unwrap();
    assert_eq!(wire["metadata"]["same"], 42);
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn metadata_map_deserializes_historical_json_object_shape() {
    let path = directory("metadata-historical-wire");
    let recorder = Recorder::start(config(), &path).unwrap();
    let mut wire = serde_json::to_value(recorder.finish().unwrap()).unwrap();
    wire["metadata"] = serde_json::json!({
        "old/key": {"attempt": 3, "ok": true},
        "old/scalar": "preserved"
    });

    let decoded: TraceSummary = serde_json::from_value(wire).unwrap();
    assert!(decoded.metadata.contains_key("old/key"));
    let encoded = serde_json::to_value(decoded).unwrap();
    assert_eq!(encoded["metadata"]["old/key"]["attempt"], 3);
    assert_eq!(encoded["metadata"]["old/key"]["ok"], true);
    assert_eq!(encoded["metadata"]["old/scalar"], "preserved");
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn metadata_map_preserves_historical_keys_longer_than_live_capture_limit() {
    let path = directory("metadata-historical-long-key");
    let recorder = Recorder::start(config(), &path).unwrap();
    let mut wire = serde_json::to_value(recorder.finish().unwrap()).unwrap();
    let long_key = format!("legacy/{}", "k".repeat(MAX_METADATA_KEY_BYTES + 7));
    wire["metadata"] = serde_json::json!({ long_key.clone(): "preserved" });

    let decoded: TraceSummary = serde_json::from_value(wire).unwrap();
    assert!(decoded.metadata.contains_key(&long_key));
    let encoded = serde_json::to_value(decoded).unwrap();
    assert_eq!(encoded["metadata"][long_key], "preserved");
    std::fs::remove_dir_all(path).unwrap();
}

fn records(path: &Path, summary: &TraceSummary) -> Vec<[u64; 22]> {
    let mut out = vec![];
    for c in &summary.chunks {
        let bytes = std::fs::read(path.join(&c.filename)).unwrap();
        assert_eq!(&bytes[..8], MAGIC);
        assert_eq!(format!("{:x}", Sha256::digest(&bytes)), c.sha256);
        for frame in bytes[8..].chunks_exact(RECORD_BYTES) {
            out.push(std::array::from_fn(|i| {
                u64::from_le_bytes(frame[i * 8..i * 8 + 8].try_into().unwrap())
            }));
        }
    }
    out
}
#[test]
fn fixed_records_hashes_nested_scopes_and_no_context_leak() {
    let path = directory("nested");
    let recorder = Recorder::start(config(), &path).unwrap();
    let ctx = recorder.context();
    {
        let _enter = ctx.enter();
        {
            let _outer = span("outer");
            {
                let mut inner = span("inner").unwrap();
                inner.values(3, 4);
                inner.error();
            }
        }
    }
    assert!(current().is_none());
    let summary = recorder.finish().unwrap();
    assert!(summary.complete, "{summary:?}");
    assert_eq!(summary.written_events, 4);
    let rows = records(&path, &summary);
    assert_eq!(rows.len(), 4);
    assert_eq!(rows[1][4], rows[0][3]);
    assert_eq!(rows[2][7], Outcome::Error as u64);
    assert_eq!(rows[2][16], 3);
    std::fs::remove_dir_all(path).unwrap();
}
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn futures_keep_context_per_poll_and_across_concurrency() {
    let a = directory("a");
    let b = directory("b");
    let mut ca = config();
    ca.invocation_id = "A".into();
    let mut cb = config();
    cb.invocation_id = "B".into();
    let ra = Recorder::start(ca, &a).unwrap();
    let rb = Recorder::start(cb, &b).unwrap();
    let xa = ra.context();
    let xb = rb.context();
    let fa = xa.instrument("task.A", async {
        for _ in 0..10 {
            assert_eq!(current().unwrap().invocation_id(), "A");
            tokio::task::yield_now().await;
        }
        5
    });
    let fb = xb.instrument("task.B", async {
        for _ in 0..10 {
            assert_eq!(current().unwrap().invocation_id(), "B");
            tokio::task::yield_now().await;
        }
        7
    });
    let (x, y) = tokio::join!(tokio::spawn(fa), tokio::spawn(fb));
    assert_eq!((x.unwrap(), y.unwrap()), (5, 7));
    assert!(current().is_none());
    let sa = ra.finish().unwrap();
    let sb = rb.finish().unwrap();
    assert!(sa.complete);
    assert!(sb.complete);
    assert!(!sa.boundaries.values().any(|x| x == "task.B"));
    assert!(!sb.boundaries.values().any(|x| x == "task.A"));
    for (path, summary) in [(&a, &sa), (&b, &sb)] {
        let mut ids = records(path, summary)
            .iter()
            .map(|r| r[0])
            .collect::<Vec<_>>();
        ids.sort_unstable();
        assert_eq!(ids, (0..summary.attempted_events).collect::<Vec<_>>());
        std::fs::remove_dir_all(path).unwrap();
    }
}
#[test]
fn unpolled_cancelled_future_has_a_closed_lifecycle() {
    let path = directory("cancel");
    let r = Recorder::start(config(), &path).unwrap();
    let c = r.context();
    let f = c.instrument("never_polled", std::future::pending::<()>());
    drop(f);
    let s = r.finish().unwrap();
    assert!(s.complete);
    let rows = records(&path, &s);
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[1][7], Outcome::Cancelled as u64);
    std::fs::remove_dir_all(path).unwrap();
}
#[test]
fn open_span_prevents_complete_capture() {
    let path = directory("open");
    let r = Recorder::start(config(), &path).unwrap();
    let c = r.context();
    let g = c.span("open");
    let s = r.finish().unwrap();
    assert!(!s.complete);
    assert!(s.failure_reasons.iter().any(|s| s == "OPEN_SPANS_AT_SEAL"));
    drop(g);
    std::fs::remove_dir_all(path).unwrap();
}
#[test]
fn disabled_capture_does_not_install_context_or_emit() {
    let path = directory("off");
    let mut cfg = config();
    cfg.enabled = false;
    let r = Recorder::start(cfg, &path).unwrap();
    let c = r.context();
    {
        let _enter = c.enter();
        assert!(current().is_none());
        assert!(span("disabled").is_none());
    }
    let s = r.finish().unwrap();
    assert!(s.complete);
    assert_eq!(s.attempted_events, 0);
    std::fs::remove_dir_all(path).unwrap();
}
#[test]
fn append_only_directory_rejects_reuse() {
    let path = directory("reuse");
    let r = Recorder::start(config(), &path).unwrap();
    assert!(Recorder::start(config(), &path).is_err());
    r.finish().unwrap();
    std::fs::remove_dir_all(path).unwrap();
}
#[test]
fn scoped_identities_are_unique_and_finer_ids_can_be_cleared() {
    let path = directory("identities");
    let r = Recorder::start(config(), &path).unwrap();
    let c = r.context();
    let ids = (0..4096)
        .map(|_| c.allocate_identity())
        .collect::<std::collections::HashSet<_>>();
    assert_eq!(ids.len(), 4096);
    let fine = c.with_ids(Ids {
        file: Some(3),
        row_group: Some(4),
        column: Some(5),
        page: Some(6),
        batch: Some(7),
        ..Default::default()
    });
    let broad = fine.with_exact_ids(Ids {
        file: Some(3),
        row_group: Some(4),
        batch: Some(8),
        ..Default::default()
    });
    assert_eq!(broad.ids().column, None);
    assert_eq!(broad.ids().page, None);
    assert_eq!(fine.ids().page, Some(6));
    broad.counter("broad", 0, 0);
    let s = r.finish().unwrap();
    assert!(s.complete);
    let rows = records(&path, &s);
    assert_eq!(rows[0][13], ABSENT);
    assert_eq!(rows[0][14], ABSENT);
    assert_eq!(rows[0][15], 8);
    std::fs::remove_dir_all(path).unwrap();
}
#[test]
fn storage_cap_is_incomplete_and_never_silently_truncates() {
    let path = directory("cap");
    let mut cfg = config();
    cfg.spool_cap_bytes = 8;
    let r = Recorder::start(cfg, &path).unwrap();
    r.context().event("one", Outcome::Ok, 1, 2);
    let s = r.finish().unwrap();
    assert!(!s.complete);
    assert_eq!(s.written_events, 0);
    assert!(s
        .failure_reasons
        .iter()
        .any(|x| x == "TRACE_STORAGE_CAP_EXCEEDED"));
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn recorder_lease_uses_shared_pool_class_and_releases_after_finish() {
    let path = directory("shared-pool-recorder");
    let pool = TelemetryMemoryPool::approved_v1().unwrap();
    let cfg = TraceConfig {
        invocation_id: "shared-pool-recorder".into(),
        memory_budget_bytes: RECORDER_BYTES,
        telemetry_pool: Some(pool.clone()),
        ..config()
    };
    let recorder = Recorder::start(cfg, &path).unwrap();
    assert_eq!(
        pool.snapshot().reserved_by_class["recorder"],
        RECORDER_BYTES
    );
    recorder.context().counter("pool-test", 1, 1);
    let summary = recorder.finish().unwrap();
    assert!(summary.complete);
    assert_eq!(
        summary.telemetry_pool.as_ref().unwrap().total_limit_bytes,
        TOTAL_BYTES
    );
    assert_eq!(pool.snapshot().reserved_bytes, 0);
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn consecutive_recorders_share_the_pool_but_get_fresh_non_accumulating_arenas() {
    let pool = TelemetryMemoryPool::approved_v1().unwrap();
    let mut arena_usage = Vec::new();
    for invocation in 0..3 {
        let path = directory(&format!("fresh-arena-{invocation}"));
        let cfg = TraceConfig {
            invocation_id: format!("fresh-arena-{invocation}"),
            memory_budget_bytes: 1 << 20,
            telemetry_pool: Some(pool.clone()),
            ..config()
        };
        let recorder = Recorder::start(cfg, &path).unwrap();
        recorder.context().counter("fresh-arena", invocation, 1);
        let summary = recorder.finish().unwrap();
        assert!(summary.complete);
        assert_eq!(summary.telemetry_arena_capacity_bytes, 1 << 20);
        assert!(summary.telemetry_arena_used_bytes > 0);
        arena_usage.push(summary.telemetry_arena_used_bytes);
        assert_eq!(pool.snapshot().reserved_bytes, 0);
        std::fs::remove_dir_all(path).unwrap();
    }
    assert!(arena_usage.windows(2).all(|pair| pair[0] == pair[1]));
    assert_eq!(pool.snapshot().peak_reserved_bytes, 1 << 20);
}

struct InspectSink {
    remote: PathBuf,
}
impl ChunkSink for InspectSink {
    fn persist(&mut self, path: &Path, c: &ChunkRecord) -> io::Result<String> {
        assert!(
            current().is_none(),
            "export must not recursively trace itself"
        );
        let target = self.remote.join(&c.filename);
        std::fs::copy(path, &target)?;
        Ok(target.to_string_lossy().into())
    }
}
#[test]
fn dedicated_sink_acknowledges_before_local_delete() {
    let path = directory("sink");
    let remote = directory("remote");
    let r = Recorder::start_with_sink(
        config(),
        &path,
        Some(Box::new(InspectSink {
            remote: remote.clone(),
        })),
    )
    .unwrap();
    r.context().event("record", Outcome::Ok, 0, 0);
    let s = r.finish().unwrap();
    assert!(s.complete);
    assert_eq!(s.sink_acknowledgements.len(), 1);
    assert!(!path.join(&s.chunks[0].filename).exists());
    assert!(remote.join(&s.chunks[0].filename).exists());
    std::fs::remove_dir_all(path).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}
#[test]
fn sync_result_error_does_not_claim_success() {
    let path = directory("error");
    let r = Recorder::start(config(), &path).unwrap();
    {
        let c = r.context();
        let _enter = c.enter();
        let result: Result<(), &str> = measure("failed", || Err("expected"));
        assert!(result.is_err());
    }
    let s = r.finish().unwrap();
    assert!(s.complete);
    assert_eq!(records(&path, &s)[1][7], Outcome::Error as u64);
    std::fs::remove_dir_all(path).unwrap();
}
struct FailingSink;
impl ChunkSink for FailingSink {
    fn persist(&mut self, _: &Path, _: &ChunkRecord) -> io::Result<String> {
        Err(io::Error::other("injected sink failure"))
    }
}
#[test]
fn sink_failure_preserves_local_chunk_and_explicit_failure() {
    let path = directory("sinkfail");
    let r = Recorder::start_with_sink(config(), &path, Some(Box::new(FailingSink))).unwrap();
    r.context().event("saved", Outcome::Ok, 0, 0);
    let s = r.finish().unwrap();
    assert!(!s.complete);
    assert!(s.failure_reasons.iter().any(|s| s == "TRACE_SINK_FAILED"));
    assert_eq!(s.chunks.len(), 1);
    assert!(path.join(&s.chunks[0].filename).exists());
    std::fs::remove_dir_all(path).unwrap();
}
struct SlowSink;
impl ChunkSink for SlowSink {
    fn persist(&mut self, _: &Path, _: &ChunkRecord) -> io::Result<String> {
        std::thread::sleep(Duration::from_millis(120));
        Ok("durable-test-sink".into())
    }
}
#[test]
fn bounded_backpressure_fails_capture_without_deadlocking_worker() {
    let path = directory("backpressure");
    let mut cfg = config();
    cfg.chunk_bytes = RECORD_BYTES + 8;
    cfg.producer_wait_ms = 0;
    cfg.memory_budget_bytes = cfg.chunk_bytes
        + cfg.control_reserve_bytes
        + cfg.sink_reserve_bytes
        + (std::mem::size_of::<Event>() + 64) * 2;
    let r = Recorder::start_with_sink(cfg, &path, Some(Box::new(SlowSink))).unwrap();
    let c = r.context();
    let start = Instant::now();
    for _ in 0..100 {
        c.event("burst", Outcome::Returned, 0, 0);
    }
    assert!(start.elapsed() < Duration::from_secs(1));
    let s = r.finish().unwrap();
    assert!(!s.complete);
    assert!(s.rejected_events > 0);
    assert!(s
        .failure_reasons
        .iter()
        .any(|s| s == "PRODUCER_BACKPRESSURE_TIMEOUT"));
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn producer_wait_above_approved_maximum_is_rejected() {
    let path = directory("producerwait");
    let mut cfg = config();
    cfg.producer_wait_ms = 101;
    let error = match Recorder::start_with_sink(cfg, &path, None) {
        Ok(_) => panic!("producer wait above 100 ms must be rejected"),
        Err(error) => error,
    };
    assert_eq!(error.kind(), io::ErrorKind::InvalidInput);
    assert!(error
        .to_string()
        .contains("producer_wait_ms must be <= 100"));
    let _ = std::fs::remove_dir_all(path);
}

#[tokio::test]
async fn stream_context_and_disabled_future_do_not_inherit_other_invocation() {
    use futures::StreamExt;
    let pa = directory("stream-owner");
    let pb = directory("stream-caller");
    let pd = directory("nested-disabled");
    let mut a = config();
    a.invocation_id = "owner".into();
    let mut b = config();
    b.invocation_id = "caller".into();
    let mut d = config();
    d.invocation_id = "disabled".into();
    d.enabled = false;
    let a = Recorder::start(a, &pa).unwrap();
    let b = Recorder::start(b, &pb).unwrap();
    let d = Recorder::start(d, &pd).unwrap();
    let ca = a.context();
    let cb = b.context();
    let cd = d.context();
    let mut stream = {
        let _e = ca.enter();
        contextual_stream("owned.stream", futures::stream::iter([1]))
    };
    cb.instrument("caller.future", async {
        assert_eq!(stream.next().await, Some(1));
        cd.instrument("disabled.future", async {
            assert!(current().is_none());
            assert!(span("must_not_emit").is_none());
        })
        .await;
        assert_eq!(current().unwrap().invocation_id(), "caller");
    })
    .await;
    drop(stream);
    let sa = a.finish().unwrap();
    let sb = b.finish().unwrap();
    let sd = d.finish().unwrap();
    assert!(sa.complete && sb.complete && sd.complete);
    assert!(sa.boundaries.values().any(|v| v == "owned.stream"));
    assert!(!sb
        .boundaries
        .values()
        .any(|v| v == "owned.stream" || v == "must_not_emit"));
    assert_eq!(sd.attempted_events, 0);
    for path in [pa, pb, pd] {
        std::fs::remove_dir_all(path).unwrap()
    }
}

struct GatedSink {
    remote: PathBuf,
    started: mpsc::SyncSender<()>,
    release: mpsc::Receiver<()>,
    calls: Arc<AtomicUsize>,
    fail: bool,
}
impl ChunkSink for GatedSink {
    fn persist(&mut self, path: &Path, chunk: &ChunkRecord) -> io::Result<String> {
        assert!(current().is_none());
        assert_eq!(thread::current().name(), Some("granular-trace-uploader"));
        let call = self.calls.fetch_add(1, Ordering::SeqCst);
        // The sealed chunk and its durable index must exist before publication.
        let index = std::fs::read_to_string(path.parent().unwrap().join("chunks.jsonl"))?;
        assert!(index
            .lines()
            .map(|line| serde_json::from_str::<ChunkRecord>(line).unwrap())
            .any(|value| value.ordinal == chunk.ordinal && value.sha256 == chunk.sha256));
        if call == 0 {
            self.started.send(()).unwrap();
            self.release
                .recv_timeout(Duration::from_secs(5))
                .map_err(io::Error::other)?;
        }
        if self.fail {
            return Err(io::Error::other("injected bounded upload failure"));
        }
        let target = self.remote.join(&chunk.filename);
        std::fs::copy(path, &target)?;
        Ok(target.to_string_lossy().into_owned())
    }
}
fn burst_config() -> TraceConfig {
    let mut cfg = config();
    cfg.chunk_bytes = 64 * RECORD_BYTES + 8;
    cfg.control_reserve_bytes = 2 << 20;
    cfg.flush_interval_ms = 60_000;
    cfg.memory_budget_bytes = cfg.chunk_bytes
        + cfg.control_reserve_bytes
        + cfg.sink_reserve_bytes
        + (std::mem::size_of::<Event>() + 64) * 64;
    cfg
}
fn wait_for_sealed_events(path: &Path, expected: u64) {
    let limit = Instant::now() + Duration::from_secs(3);
    loop {
        let count = std::fs::read_to_string(path.join("chunks.jsonl"))
            .unwrap_or_default()
            .lines()
            .filter_map(|line| serde_json::from_str::<ChunkRecord>(line).ok())
            .map(|c| c.events)
            .sum::<u64>();
        if count >= expected {
            return;
        }
        assert!(
            Instant::now() < limit,
            "writer did not drain while uploader was held: {count} of {expected}"
        );
        thread::sleep(Duration::from_millis(1));
    }
}
#[test]
fn slow_upload_cannot_block_event_writer_or_force_sampling() {
    let path = directory("slow-upload-burst");
    let remote = directory("slow-upload-remote");
    let (started_tx, started_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let calls = Arc::new(AtomicUsize::new(0));
    let r = Recorder::start_with_sink(
        burst_config(),
        &path,
        Some(Box::new(GatedSink {
            remote: remote.clone(),
            started: started_tx,
            release: release_rx,
            calls: calls.clone(),
            fail: false,
        })),
    )
    .unwrap();
    let ctx = r.context();
    for i in 0..65 {
        ctx.counter("burst.counter", i, 0);
    }
    started_rx.recv_timeout(Duration::from_secs(3)).unwrap();
    // Keep the uploader blocked throughout a burst much larger than the 64-slot queue.
    // A writer that calls persist itself necessarily times out after 100 ms here.
    for i in 65..2048 {
        ctx.counter("burst.counter", i, 0);
    }
    wait_for_sealed_events(&path, 1984);
    assert!(!ctx.shared.failed.load(Ordering::Acquire));
    assert!(ctx.shared.spool_high.load(Ordering::Relaxed) > 2 * burst_config().chunk_bytes as u64);
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    release_tx.send(()).unwrap();
    let summary = r.finish().unwrap();
    assert!(summary.complete, "{summary:?}");
    assert_eq!(summary.attempted_events, 2048);
    assert_eq!(summary.written_events, 2048);
    assert_eq!(summary.rejected_events, 0);
    assert_eq!(summary.queue_capacity, 64);
    assert_eq!(summary.local_spool_remaining_bytes, 0);
    assert_eq!(calls.load(Ordering::SeqCst), summary.chunks.len());
    assert_eq!(summary.sink_uploads.len(), summary.chunks.len());
    let rows = records(&remote, &summary);
    assert_eq!(
        rows.iter().map(|r| r[0]).collect::<Vec<_>>(),
        (0..2048).collect::<Vec<_>>()
    );
    for upload in &summary.sink_uploads {
        assert!(upload.start_offset_ns >= upload.queued_offset_ns);
        assert!(upload.persist_end_offset_ns >= upload.start_offset_ns);
        assert!(upload.ack_durable_offset_ns.unwrap() >= upload.persist_end_offset_ns);
        assert!(upload.delete_end_offset_ns.unwrap() >= upload.ack_durable_offset_ns.unwrap());
    }
    let journal = std::fs::read_to_string(path.join("uploads.jsonl")).unwrap();
    let acknowledgements = journal
        .lines()
        .map(|l| serde_json::from_str::<serde_json::Value>(l).unwrap())
        .filter(|v| v["outcome"] == "ACKNOWLEDGED")
        .count();
    assert_eq!(acknowledgements, summary.chunks.len());
    assert!(summary.control_reserved_bytes <= burst_config().control_reserve_bytes / 3);
    std::fs::remove_dir_all(path).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}
#[test]
fn failed_upload_stops_backlog_and_retains_every_unacknowledged_file() {
    let path = directory("failed-upload-backlog");
    let remote = directory("failed-upload-remote");
    let (started_tx, started_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let calls = Arc::new(AtomicUsize::new(0));
    let r = Recorder::start_with_sink(
        burst_config(),
        &path,
        Some(Box::new(GatedSink {
            remote: remote.clone(),
            started: started_tx,
            release: release_rx,
            calls: calls.clone(),
            fail: true,
        })),
    )
    .unwrap();
    let ctx = r.context();
    for i in 0..65 {
        ctx.counter("burst", i, 0);
    }
    started_rx.recv_timeout(Duration::from_secs(3)).unwrap();
    for i in 65..1024 {
        ctx.counter("burst", i, 0);
    }
    wait_for_sealed_events(&path, 960);
    release_tx.send(()).unwrap();
    let summary = r.finish().unwrap();
    assert!(!summary.complete);
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    assert_eq!(summary.sink_uploads.len(), 1);
    assert_eq!(summary.sink_uploads[0].outcome, "SINK_FAILED");
    assert_eq!(summary.sink_acknowledgements.len(), 0);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|v| v == "UNACKNOWLEDGED_TRACE_CHUNKS"));
    assert_eq!(
        summary.local_spool_remaining_bytes,
        summary.chunks.iter().map(|c| c.bytes).sum::<u64>()
    );
    assert_eq!(
        records(&path, &summary).len(),
        summary.written_events as usize
    );
    std::fs::remove_dir_all(path).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}
#[test]
fn in_flight_upload_retains_spool_reservation_until_ack_and_delete() {
    let path = directory("inflight-cap");
    let remote = directory("inflight-remote");
    let (started_tx, started_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let calls = Arc::new(AtomicUsize::new(0));
    let mut cfg = burst_config();
    // Isolate the spool boundary: the entire input burst fits the event queue even
    // if concurrent filesystem activity delays fsync beyond the producer deadline.
    cfg.memory_budget_bytes += (512 - 64) * (std::mem::size_of::<Event>() + 64);
    cfg.spool_cap_bytes = 3 * cfg.chunk_bytes as u64;
    let cap = cfg.spool_cap_bytes;
    let r = Recorder::start_with_sink(
        cfg,
        &path,
        Some(Box::new(GatedSink {
            remote: remote.clone(),
            started: started_tx,
            release: release_rx,
            calls,
            fail: false,
        })),
    )
    .unwrap();
    let ctx = r.context();
    for i in 0..65 {
        ctx.counter("burst", i, 0);
    }
    started_rx.recv_timeout(Duration::from_secs(3)).unwrap();
    for i in 65..512 {
        ctx.counter("burst", i, 0);
    }
    let limit = Instant::now() + Duration::from_secs(3);
    let storage_cap_observed = loop {
        let reasons = ctx.shared.reasons.lock().unwrap();
        if reasons
            .iter()
            .any(|reason| reason == "TRACE_STORAGE_CAP_EXCEEDED")
        {
            break true;
        }
        let unexpected_failure = !reasons.is_empty();
        drop(reasons);
        if unexpected_failure || Instant::now() >= limit {
            break false;
        }
        thread::sleep(Duration::from_millis(1));
    };
    // Release the sink and finish before asserting, retaining a meaningful failure
    // summary instead of introducing a second timeout during panic unwinding.
    let released = release_tx.send(());
    let summary = r.finish().unwrap();
    assert!(released.is_ok(), "{summary:?}");
    assert!(storage_cap_observed, "{summary:?}");
    assert_eq!(summary.queue_capacity, 512);
    assert_eq!(summary.local_spool_high_water_bytes, cap);
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|v| v == "TRACE_STORAGE_CAP_EXCEEDED"));
    assert!(summary.local_spool_high_water_bytes <= cap);
    std::fs::remove_dir_all(path).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}
#[test]
fn dropped_recorder_cancels_upload_backlog_after_current_call() {
    let path = directory("drop-upload");
    let remote = directory("drop-upload-remote");
    let (started_tx, started_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let calls = Arc::new(AtomicUsize::new(0));
    let r = Recorder::start_with_sink(
        burst_config(),
        &path,
        Some(Box::new(GatedSink {
            remote: remote.clone(),
            started: started_tx,
            release: release_rx,
            calls: calls.clone(),
            fail: false,
        })),
    )
    .unwrap();
    let ctx = r.context();
    for i in 0..65 {
        ctx.counter("burst", i, 0);
    }
    started_rx.recv_timeout(Duration::from_secs(3)).unwrap();
    for i in 65..256 {
        ctx.counter("burst", i, 0);
    }
    wait_for_sealed_events(&path, 192);
    let dropper = thread::spawn(move || drop(r));
    let limit = Instant::now() + Duration::from_secs(3);
    while !ctx.shared.upload_cancelled.load(Ordering::Acquire) {
        assert!(Instant::now() < limit);
        thread::yield_now();
    }
    release_tx.send(()).unwrap();
    dropper.join().unwrap();
    let summary: TraceSummary =
        serde_json::from_slice(&std::fs::read(path.join("trace-index.json")).unwrap()).unwrap();
    assert!(!summary.complete);
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|v| v == "RECORDER_DROPPED_WITHOUT_FINISH"));
    assert!(summary.local_spool_remaining_bytes > 0);
    std::fs::remove_dir_all(path).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}
struct PanicSink;
impl ChunkSink for PanicSink {
    fn persist(&mut self, _: &Path, _: &ChunkRecord) -> io::Result<String> {
        panic!("injected upload panic")
    }
}
#[test]
fn uploader_panic_preserves_chunk_and_produces_typed_partial_summary() {
    let path = directory("panic-sink");
    let r = Recorder::start_with_sink(config(), &path, Some(Box::new(PanicSink))).unwrap();
    r.context().counter("one", 0, 0);
    let summary = r.finish().unwrap();
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|v| v == "TRACE_SINK_PANICKED"));
    assert_eq!(summary.sink_uploads[0].outcome, "SINK_PANICKED");
    assert!(path.join(&summary.chunks[0].filename).exists());
    std::fs::remove_dir_all(path).unwrap();
}
#[test]
fn upload_control_memory_reservations_cover_slots_audits_and_bounded_errors() {
    assert!(UPLOAD_DESCRIPTOR_RESERVE >= std::mem::size_of::<UploadJob>() + 64 + 32 + 64);
    assert!(UPLOAD_AUDIT_RESERVE >= std::mem::size_of::<UploadRecord>() * 2 + 64);
    let path = directory("control-memory");
    let r = Recorder::start(config(), &path).unwrap();
    let ctx = r.context();
    struct HugeError;
    impl std::fmt::Display for HugeError {
        fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            for _ in 0..10000 {
                f.write_str("large error ")?;
            }
            Ok(())
        }
    }
    let before = ctx.shared.metadata_bytes.load(Ordering::Acquire);
    let text = bounded_error(&ctx.shared, HugeError);
    assert!(text.len() <= 1024);
    assert!(text.capacity() <= 1024);
    assert_eq!(
        ctx.shared.metadata_bytes.load(Ordering::Acquire) - before,
        1088
    );
    let summary = r.finish().unwrap();
    assert!(summary.complete);
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn upload_descriptor_queue_exhaustion_is_explicit_and_bounded() {
    let path = directory("descriptor-cap");
    let remote = directory("descriptor-cap-remote");
    let (started_tx, started_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let calls = Arc::new(AtomicUsize::new(0));
    let mut cfg = config();
    cfg.chunk_bytes = 64 * RECORD_BYTES + 8;
    cfg.flush_interval_ms = 60_000;
    // The ACK-aware index budget must outlive the descriptor queue, otherwise
    // this scenario tests index exhaustion instead of queue backpressure.
    cfg.control_reserve_bytes = 128 * 1024;
    assert_eq!(upload_capacity(&cfg), 16);
    assert!(max_chunk_entries(&cfg, true) > upload_capacity(&cfg) + 2);
    let r = Recorder::start_with_sink(
        cfg,
        &path,
        Some(Box::new(GatedSink {
            remote: remote.clone(),
            started: started_tx,
            release: release_rx,
            calls: calls.clone(),
            fail: false,
        })),
    )
    .unwrap();
    let ctx = r.context();
    for i in 0..65 {
        ctx.counter("burst", i, 0);
    }
    started_rx.recv_timeout(Duration::from_secs(3)).unwrap();
    for i in 65..(64 * (16 + 3) + 1) {
        ctx.counter("burst", i, 0);
    }
    let deadline = Instant::now() + Duration::from_secs(3);
    while !ctx.shared.failed.load(Ordering::Acquire) {
        assert!(Instant::now() < deadline);
        thread::yield_now();
    }
    release_tx.send(()).unwrap();
    let summary = r.finish().unwrap();
    assert!(!summary.complete);
    assert_eq!(summary.upload_queue_capacity, 16);
    assert_eq!(calls.load(Ordering::SeqCst), 1);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|v| v == "TRACE_UPLOAD_QUEUE_FULL"));
    assert!(summary.local_spool_remaining_bytes > 0);
    std::fs::remove_dir_all(path).unwrap();
    std::fs::remove_dir_all(remote).unwrap();
}
struct LargeAckSink;
impl ChunkSink for LargeAckSink {
    fn persist(&mut self, _: &Path, _: &ChunkRecord) -> io::Result<String> {
        Ok("x".repeat(16 << 10))
    }
}
#[test]
fn oversize_acknowledgement_fails_closed_and_retains_local_evidence() {
    let path = directory("ack-budget");
    let mut cfg = config();
    cfg.sink_reserve_bytes = 64 << 10;
    let r = Recorder::start_with_sink(cfg, &path, Some(Box::new(LargeAckSink))).unwrap();
    r.context().counter("one", 0, 0);
    let summary = r.finish().unwrap();
    assert!(!summary.complete);
    assert!(summary.sink_acknowledgements.is_empty());
    assert_eq!(summary.sink_uploads[0].outcome, "ACK_TOO_LARGE");
    assert!(summary
        .failure_reasons
        .iter()
        .any(|v| v == "TRACE_UPLOAD_ACK_TOO_LARGE"));
    assert!(path.join(&summary.chunks[0].filename).exists());
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn collector_costs_cover_every_chunk_without_recording_themselves() {
    let path = directory("collector-costs");
    let mut cfg = config();
    cfg.control_reserve_bytes = 128 << 10;
    let recorder = Recorder::start(cfg, &path).unwrap();
    for i in 0..100 {
        recorder.context().counter("work", i, 0);
    }
    let summary = recorder.finish().unwrap();
    assert!(summary.complete, "{summary:?}");
    assert_eq!(summary.written_events, 100);
    assert_eq!(summary.collector_costs.chunks.len(), summary.chunks.len());
    assert_eq!(
        summary
            .collector_costs
            .chunks
            .iter()
            .map(|c| c.event_encoding_calls)
            .sum::<u64>(),
        100
    );
    for (chunk, cost) in summary.chunks.iter().zip(&summary.collector_costs.chunks) {
        assert_eq!(chunk.ordinal, cost.ordinal);
        assert_eq!(chunk.events, cost.event_encoding_calls);
        assert!(cost.first_buffered_offset_ns <= cost.seal_start_offset_ns);
        assert!(cost.seal_start_offset_ns <= cost.durable_offset_ns);
        assert_eq!(
            cost.actual_buffer_age_ns,
            cost.seal_start_offset_ns - cost.first_buffered_offset_ns
        );
        assert!(cost.event_encoding_ns >= cost.max_event_encoding_ns);
    }
    assert!(summary
        .collector_costs
        .accounting
        .starts_with("NONRECURSIVE"));
    assert!(
        summary.collector_costs.writer_elapsed_ns >= summary.collector_costs.final_uploader_join_ns
    );
    assert!(summary.boundaries.values().all(|name| name == "work"));
    std::fs::remove_dir_all(path).unwrap();
}

fn gated_writer_config() -> (TraceConfig, mpsc::Receiver<()>, mpsc::SyncSender<()>) {
    let (entered_tx, entered_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let mut cfg = burst_config();
    cfg.producer_wait_ms = TraceConfig::default().producer_wait_ms;
    cfg.test_seal_gate = Some(Arc::new(TestSealGate {
        ordinal: 0,
        entered: Mutex::new(Some(entered_tx)),
        release: Mutex::new(release_rx),
    }));
    (cfg, entered_rx, release_tx)
}
fn wait_for_condition(limit: Duration, condition: impl Fn() -> bool) -> bool {
    let start = Instant::now();
    loop {
        if condition() {
            return true;
        }
        if start.elapsed() >= limit {
            return false;
        }
        thread::sleep(Duration::from_millis(1));
    }
}
fn writer_pause_fixture_directory(name: &str) -> PathBuf {
    match std::env::var_os("CAPTURE_FIXTURE_EVIDENCE_DIR") {
        Some(root) => {
            let path = PathBuf::from(root).join(format!("{name}-{}", std::process::id()));
            std::fs::create_dir_all(path.parent().unwrap()).unwrap();
            std::fs::create_dir(&path).unwrap();
            path
        }
        None => directory(name),
    }
}
fn finish_writer_pause_fixture(path: PathBuf, checks: serde_json::Value) {
    if std::env::var_os("CAPTURE_FIXTURE_EVIDENCE_DIR").is_some() {
        std::fs::write(
            path.join("scenario-checks.json"),
            serde_json::to_vec_pretty(&checks).unwrap(),
        )
        .unwrap();
        std::fs::write(path.join("fixture-passed.json"), b"{\"passed\":true,\"scope\":\"local deterministic writer barrier, not AWS storage latency\"}\n").unwrap();
        println!("RETAINED_FIXTURE {}", path.display());
    } else {
        std::fs::remove_dir_all(path).unwrap();
    }
}
#[test]
fn writer_seal_pause_above_old_budget_retains_concurrent_burst() {
    let path = writer_pause_fixture_directory("writer-seal-within-budget");
    let (cfg, entered, release) = gated_writer_config();
    assert_eq!(cfg.producer_wait_ms, 100);
    assert_eq!(TraceConfig::default().memory_budget_bytes, 32 << 20);
    assert_eq!(TraceConfig::default().spool_cap_bytes, 512 << 20);
    let recorder = Recorder::start(cfg, &path).unwrap();
    let ctx = recorder.context();
    for i in 0..65 {
        ctx.counter("writer-pause.prefix", i, 0);
    }
    let writer_entered = entered.recv_timeout(Duration::from_secs(3)).is_ok();
    let start = Arc::new(std::sync::Barrier::new(3));
    let producers = (0..2)
        .map(|producer| {
            let ctx = ctx.clone();
            let start = start.clone();
            thread::spawn(move || {
                start.wait();
                for i in 0..2048 {
                    ctx.counter("writer-pause.concurrent", producer, i);
                }
            })
        })
        .collect::<Vec<_>>();
    start.wait();
    let queue_filled = wait_for_condition(Duration::from_secs(3), || {
        (64..=66).contains(&ctx.shared.queued.load(Ordering::Acquire))
            && ctx.shared.sequence.load(Ordering::Acquire) >= 131
    });
    if queue_filled {
        thread::sleep(Duration::from_millis(20));
    }
    let failed_while_held = ctx.shared.failed.load(Ordering::Acquire);
    // Always release/join/finish before assertions so a failure cannot strand the writer.
    let released = release.send(()).is_ok();
    let joined = producers.into_iter().all(|p| p.join().is_ok());
    let summary = recorder.finish().unwrap();
    assert!(writer_entered && queue_filled && released && joined);
    assert!(!failed_while_held);
    assert!(summary.complete, "{summary:?}");
    assert_eq!(summary.queue_capacity, 64);
    // The queue stores exactly64 events. Two producers may each hold one
    // reservation; one popped event may still await the writer's decrement.
    // This diagnostic is therefore bounded by64 +2 +1, not stored occupancy.
    assert!((64..=67).contains(&summary.queue_high_water_events));
    assert_eq!(
        summary.queue_high_water_includes_inflight_reservations,
        Some(true)
    );
    assert_eq!(summary.configured_producer_wait_ms, Some(100));
    let mut legacy = serde_json::to_value(&summary).unwrap();
    legacy
        .as_object_mut()
        .unwrap()
        .remove("configured_producer_wait_ms");
    legacy
        .as_object_mut()
        .unwrap()
        .remove("queue_high_water_includes_inflight_reservations");
    let legacy: TraceSummary = serde_json::from_value(legacy).unwrap();
    assert_eq!(legacy.configured_producer_wait_ms, None);
    assert_eq!(legacy.queue_high_water_includes_inflight_reservations, None);
    assert_eq!(summary.attempted_events, 4161);
    assert_eq!(summary.written_events, 4161);
    assert_eq!(summary.rejected_events, 0);
    assert!(summary.producer_wait_count >= 2);
    assert!(summary.producer_max_wait_ns >= 10_000_000);
    assert!(summary.producer_max_wait_ns < 100_000_000);
    let mut rows = records(&path, &summary);
    rows.sort_by_key(|r| r[0]);
    assert_eq!(
        rows.iter().map(|r| r[0]).collect::<Vec<_>>(),
        (0..4161).collect::<Vec<_>>()
    );
    let first = &summary.collector_costs.chunks[0];
    assert!(first.durable_offset_ns - first.seal_start_offset_ns >= 10_000_000);
    finish_writer_pause_fixture(
        path,
        serde_json::json!({"writer_actual_seal_paused":true,
        "pause_within_approved_100ms_budget":true,"finite_100ms_policy":true,"concurrent_producers":2,
        "queue_capacity":64,"reservation_high_water":summary.queue_high_water_events,
        "reservation_counter_is_not_exact_channel_occupancy":true,"attempted_events":4161,"written_events":4161,"rejected_events":0,
        "complete_retention_and_sequence_hash_check":true,"production_default_buffers_unchanged":true,
        "producer_max_wait_ns":summary.producer_max_wait_ns,"seal_duration_ns":first.durable_offset_ns-first.seal_start_offset_ns}),
    );
}
#[test]
fn writer_seal_pause_beyond_budget_is_typed_incomplete() {
    let path = writer_pause_fixture_directory("writer-seal-over-budget");
    let (cfg, entered, release) = gated_writer_config();
    assert_eq!(cfg.producer_wait_ms, 100);
    let recorder = Recorder::start(cfg, &path).unwrap();
    let ctx = recorder.context();
    for i in 0..65 {
        ctx.counter("writer-pause.prefix", i, 0);
    }
    let writer_entered = entered.recv_timeout(Duration::from_secs(3)).is_ok();
    let producer_ctx = ctx.clone();
    let producer = thread::spawn(move || {
        for i in 0..65 {
            producer_ctx.counter("writer-pause.over-budget", i, 0);
        }
    });
    let failed_before_release = wait_for_condition(Duration::from_secs(3), || {
        ctx.shared.failed.load(Ordering::Acquire)
    });
    let released = release.send(()).is_ok();
    let joined = producer.join().is_ok();
    let summary = recorder.finish().unwrap();
    assert!(writer_entered && failed_before_release && released && joined);
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|r| r == "PRODUCER_BACKPRESSURE_TIMEOUT"));
    assert!(summary
        .failure_reasons
        .iter()
        .any(|r| r == "EVENT_COUNT_MISMATCH"));
    assert_eq!(summary.queue_capacity, 64);
    // One producer reservation and one popped event awaiting decrement may
    // accompany the queue's64 stored events in this diagnostic counter.
    assert!((64..=66).contains(&summary.queue_high_water_events));
    assert_eq!(
        summary.queue_high_water_includes_inflight_reservations,
        Some(true)
    );
    assert_eq!(summary.configured_producer_wait_ms, Some(100));
    assert_eq!(summary.attempted_events, 130);
    assert_eq!(summary.written_events, 129);
    assert_eq!(summary.rejected_events, 1);
    assert!(summary.producer_max_wait_ns >= 100_000_000);
    assert!(summary.producer_max_wait_ns < 200_000_000);
    let rows = records(&path, &summary);
    assert_eq!(
        rows.iter().map(|r| r[0]).collect::<Vec<_>>(),
        (0..129).collect::<Vec<_>>()
    );
    assert!(summary
        .chunks
        .iter()
        .all(|c| path.join(&c.filename).exists()));
    finish_writer_pause_fixture(
        path,
        serde_json::json!({"writer_actual_seal_paused":true,
        "pause_exceeds_approved_100ms_budget":true,"finite_100ms_policy":true,"typed_timeout":true,
        "complete":false,"queue_capacity":64,"attempted_events":130,"written_events":129,"rejected_events":1,
        "durable_partial_evidence_and_hashes_preserved":true,"producer_max_wait_ns":summary.producer_max_wait_ns}),
    );
}

#[test]
fn failure_reason_table_is_bounded_deduplicated_and_marks_overflow() {
    let arena = Arc::new(TelemetryArena::new(4096).unwrap());
    let table = Mutex::new(FailureReasonTable::with_capacity(&arena, 3).unwrap());
    {
        let mut table = table.lock().unwrap();
        table.record("FIRST").unwrap();
        table.record("FIRST").unwrap();
        table.record("SECOND").unwrap();
        table.record("THIRD").unwrap();
    }
    let values = table.lock().unwrap().to_strings().unwrap();
    assert_eq!(
        values,
        ["FIRST", "SECOND", "FAILURE_REASON_INDEX_CAP_EXCEEDED"]
    );
    assert!(arena.used_bytes() <= arena.capacity());
}

#[test]
fn failure_reason_concurrent_recording_stays_with_fixed_capacity() {
    let arena = Arc::new(TelemetryArena::new(16 * 1024).unwrap());
    let table = Arc::new(Mutex::new(FailureReasonTable::new(&arena).unwrap()));
    let threads: Vec<_> = (0..8)
        .map(|worker| {
            let table = table.clone();
            thread::spawn(move || {
                for item in 0..16 {
                    table
                        .lock()
                        .unwrap()
                        .record(&format!("worker-{worker}-{item}"))
                        .unwrap();
                }
            })
        })
        .collect();
    for thread in threads {
        thread.join().unwrap();
    }
    let table = table.lock().unwrap();
    assert_eq!(table.entries.len(), MAX_FAILURE_REASONS);
    assert!(table.overflowed);
    assert!(table
        .to_strings()
        .unwrap()
        .iter()
        .any(|reason| reason == "FAILURE_REASON_INDEX_CAP_EXCEEDED"));
    assert!(arena.used_bytes() <= arena.capacity());
}

#[test]
fn node_registry_is_bounded_and_concurrent_duplicate_registration_is_stable() {
    let arena = Arc::new(TelemetryArena::new(4096).unwrap());
    let registry = Arc::new(Mutex::new(NodeRegistry::with_capacity(&arena, 2).unwrap()));
    let threads: Vec<_> = (0..8)
        .map(|_| {
            let registry = registry.clone();
            thread::spawn(move || {
                for _ in 0..20 {
                    registry.lock().unwrap().insert(0x1234, 77).unwrap();
                }
            })
        })
        .collect();
    for thread in threads {
        thread.join().unwrap();
    }
    let mut registry = registry.lock().unwrap();
    assert_eq!(registry.len, 1);
    assert_eq!(registry.get(0x1234), Some(77));
    registry.insert(0x5678, 88).unwrap();
    assert!(registry.insert(0x9abc, 99).is_err());
    assert_eq!(registry.get(0x5678), Some(88));
    assert!(arena.used_bytes() <= arena.capacity());
}

#[test]
fn node_registry_overflow_marks_finished_trace_incomplete() {
    let path = directory("node-registry-overflow");
    let mut cfg = config();
    cfg.control_reserve_bytes = 18 * 1024;
    let recorder = Recorder::start(cfg, &path).unwrap();
    let ctx = recorder.context();
    for address in 0..128 {
        let _ = ctx.node_for(address + 1);
    }
    let summary = recorder.finish().unwrap();
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "NODE_REGISTRY_CAP_EXCEEDED"));
    std::fs::remove_dir_all(path).unwrap();
}

#[test]
fn boundary_registry_preserves_names_and_fails_closed_at_capacity() {
    let arena = Arc::new(TelemetryArena::new(4096).unwrap());
    let mut boundaries = BoundaryTable::with_capacity(&arena, 2).unwrap();
    boundaries.insert_or_check(1, "one").unwrap();
    boundaries.insert_or_check(1, "one").unwrap();
    assert_eq!(
        boundaries.insert_or_check(1, "different"),
        Err(BoundaryInsertError::Collision)
    );
    boundaries.insert_or_check(2, "two").unwrap();
    assert_eq!(
        boundaries.insert_or_check(3, "three"),
        Err(BoundaryInsertError::Full)
    );
    assert_eq!(boundaries.to_map().get(&1).map(String::as_str), Some("one"));
    assert_eq!(boundaries.to_map().get(&2).map(String::as_str), Some("two"));
    assert!(arena.used_bytes() <= arena.capacity());
}

fn remote_producer_config(invocation_id: &str) -> RemoteProducerConfig {
    RemoteProducerConfig {
        invocation_id: invocation_id.to_owned(),
        enabled: true,
        control_reserve_bytes: 64 * 1024,
        node_capacity: 16,
        boundary_capacity: 16,
        producer_wait_ms: 0,
        finalization_wait_ms: 500,
        thread_cpu: false,
        test_admission_gate: None,
    }
}

fn remote_ring(name: &str, capacity: u32) -> (PathBuf, Ring) {
    let path = std::env::temp_dir().join(format!(
        "granular-remote-{name}-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    let ring = unsafe { Ring::create(&path, capacity) }.unwrap();
    (path, ring)
}

#[test]
fn remote_producer_preserves_event_bytes_span_ids_and_terminal_control() {
    use telemetry_shared_ring::Pop;

    let (path, ring) = remote_ring("bytes-terminal", 8);
    let origin = Instant::now();
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: origin,
            unix_epoch_ns: "1234567890123".to_owned(),
        },
        256 * 1024,
        remote_producer_config("remote-test"),
    )
    .unwrap();
    let ctx = producer.context().with_ids(Ids {
        node: Some(41),
        partition: Some(42),
        ..Ids::default()
    });
    ctx.metadata_ref("remote.meta", &serde_json::json!({"kept": 1}));
    let span = ctx.span("remote.scope");
    let span_id = span.id;
    let child = current().unwrap().child_task();
    child.event("remote.event", Outcome::Ok, 7, 9);
    drop(span);

    let finalized = producer.seal().unwrap();
    assert!(finalized.admissions_closed);
    assert!(finalized.active_producers_drained_at_seal);
    assert!(finalized.complete_at_seal);
    assert!(finalized.helper_processing_pending);
    assert_eq!(finalized.clock_origin_unix_ns, "1234567890123");
    assert_eq!(finalized.configured_producer_arena_bytes, 256 * 1024);
    assert_eq!(finalized.shared_ring_mapping_bytes, ring.mapped_bytes());
    assert_eq!(
        finalized
            .boundaries
            .get(&boundary_id("remote.scope"))
            .unwrap(),
        "remote.scope"
    );
    assert_eq!(
        finalized
            .boundaries
            .get(&boundary_id("remote.event"))
            .unwrap(),
        "remote.event"
    );
    assert!(finalized.metadata.contains_key("remote.meta"));
    assert_eq!(finalized.attempted_events, 3);
    assert_eq!(finalized.committed_events, 3);
    assert!(serde_json::to_vec(&finalized).is_ok());

    let mut consumer = ring.claim_consumer().unwrap();
    let mut records = Vec::new();
    loop {
        match consumer.try_pop() {
            Pop::Record(bytes) => records.push(wire::EventRecord::decode(&bytes)),
            Pop::Drained => break,
            other => panic!("unexpected ring state: {other:?}"),
        }
    }
    assert_eq!(records.len(), 3);
    assert_eq!(
        (records[0].sequence, records[0].span, records[0].kind),
        (0, span_id, Kind::Begin as u64)
    );
    assert_eq!(records[0].ids[..2], [41, 42]);
    assert_eq!(records[1].sequence, 1);
    assert_eq!(records[1].parent, span_id);
    assert_eq!(records[1].ids[2], 2);
    assert_eq!(records[1].boundary_id, boundary_id("remote.event"));
    assert_eq!(records[2].sequence, 2);
    assert_eq!(records[2].span, span_id);
    assert_eq!(records[2].kind, Kind::End as u64);
    assert!(records
        .iter()
        .all(|record| record.offset_ns <= ns(origin.elapsed())));

    drop(ctx);
    drop(ring);
    drop(consumer);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn remote_admission_gate_makes_seal_linearizable_and_current_incomplete_sticky() {
    let (path, ring) = remote_ring("admission-race", 8);
    let (entered_tx, entered_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    let gate = Arc::new(TestAdmissionGate {
        entered: Mutex::new(Some(entered_tx)),
        release: Mutex::new(release_rx),
    });
    let mut producer_config = remote_producer_config("remote-admission-race");
    producer_config.test_admission_gate = Some(gate);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "99112233".into(),
        },
        256 * 1024,
        producer_config,
    )
    .unwrap();
    let ctx = producer.context();
    let emitter = thread::spawn(move || ctx.event("late.race", Outcome::Ok, 1, 2));
    entered_rx.recv_timeout(Duration::from_secs(2)).unwrap();

    // The emitter has loaded the open gate but has not yet won its CAS. Seal
    // closes the gate; the stale CAS must fail and cannot publish afterward.
    let finalization = producer.seal().unwrap();
    assert!(finalization.active_producers_drained_at_seal);
    assert!(finalization.complete_at_seal);
    release_tx.send(()).unwrap();
    emitter.join().unwrap();
    let current = ring.snapshot();
    assert!(current.incomplete);
    assert_eq!(current.committed, 0);

    let output = directory("remote-admission-race-writer");
    let (control_tx, control_rx) = mpsc::channel();
    control_tx.send(finalization).unwrap();
    drop(control_tx);
    let summary = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "remote-admission-race".into(),
            enabled: true,
            helper_arena_bytes: 4 * 1024 * 1024,
            chunk_bytes: 4096,
            control_reserve_bytes: 64 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 1024 * 1024,
            total_cap_bytes: 1024 * 1024,
            max_chunks: 16,
            flush_interval_ms: 10,
            drain_timeout_ms: 1000,
            active_timeout_ms: 1000,
            finalization_wait_ms: 1000,
            thread_cpu: false,
        },
    )
    .unwrap()
    .run(control_rx, &output, None)
    .unwrap();
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "REMOTE_PRODUCER_INCOMPLETE"));
    std::fs::remove_dir_all(output).unwrap();
    drop(ring);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn remote_writer_drains_wire_records_and_uses_worker_finalization_metadata() {
    let (ring_path, ring) = remote_ring("writer-drain", 8);
    let output = std::env::temp_dir().join(format!(
        "granular-remote-writer-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "3141592653589".to_owned(),
        },
        256 * 1024,
        remote_producer_config("remote-writer-test"),
    )
    .unwrap();
    let ctx = producer.context();
    ctx.metadata_ref("producer.meta", &serde_json::json!({"retained": 7}));
    ctx.event("writer.boundary", Outcome::Ok, 17, 19);
    let control = producer.seal().unwrap();
    let (tx, rx) = mpsc::channel();
    tx.send(control.clone()).unwrap();
    drop(tx);

    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "remote-writer-test".to_owned(),
            enabled: true,
            helper_arena_bytes: 4 * 1024 * 1024,
            chunk_bytes: 4096,
            control_reserve_bytes: 64 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 1024 * 1024,
            total_cap_bytes: 1024 * 1024,
            max_chunks: 16,
            flush_interval_ms: 10,
            drain_timeout_ms: 1000,
            active_timeout_ms: 1000,
            finalization_wait_ms: 1000,
            thread_cpu: false,
        },
    )
    .unwrap();
    let summary = writer.run(rx, &output, None).unwrap();
    assert!(summary.complete, "{:?}", summary.failure_reasons);
    assert_eq!(summary.attempted_events, 1);
    assert_eq!(summary.written_events, 1);
    assert_eq!(summary.clock_origin_unix_ns, "3141592653589");
    assert!(summary.event_clock_origin_available);
    assert_eq!(summary.configured_producer_wait_ms, Some(0));
    assert_eq!(
        summary.collector_costs.clock_domain,
        "helper:remote-writer-test"
    );
    assert_eq!(summary.boundaries, control.boundaries);
    assert_eq!(
        serde_json::to_value(&summary.metadata).unwrap(),
        serde_json::to_value(&control.metadata).unwrap()
    );
    assert_eq!(
        summary.collector_costs.chunks[0].max_observed_event_queue_age_ns,
        0
    );
    assert_eq!(
        summary.collector_costs.chunks[0].max_observed_event_queue_age_available,
        Some(false)
    );
    let chunk = std::fs::read(output.join(&summary.chunks[0].filename)).unwrap();
    assert_eq!(&chunk[..MAGIC.len()], MAGIC);
    // Decode and re-encode the persisted raw event; the helper must preserve
    // every worker word, including its timestamp and identifiers.
    let persisted: [u8; RECORD_BYTES] = chunk[MAGIC.len()..MAGIC.len() + RECORD_BYTES]
        .try_into()
        .unwrap();
    let record = wire::EventRecord::decode(&persisted);
    assert_eq!(record.boundary_id, boundary_id("writer.boundary"));
    assert_eq!(record.value_a, 17);
    assert_eq!(record.value_b, 19);
    let mut reencoded = [0u8; RECORD_BYTES];
    record.encode_into(&mut reencoded);
    assert_eq!(persisted, reencoded);

    drop(ctx);
    drop(ring);
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_file(ring_path).unwrap();
}

fn remote_drain_writer_config(
    invocation_id: &str,
    helper_arena_bytes: usize,
) -> RemoteWriterConfig {
    RemoteWriterConfig {
        invocation_id: invocation_id.to_owned(),
        enabled: true,
        helper_arena_bytes,
        chunk_bytes: 8192,
        control_reserve_bytes: 4 * 1024 * 1024,
        sink_reserve_bytes: 0,
        spool_cap_bytes: 32 * 1024 * 1024,
        total_cap_bytes: 32 * 1024 * 1024,
        max_chunks: 512,
        flush_interval_ms: 10,
        drain_timeout_ms: 2000,
        active_timeout_ms: 5000,
        finalization_wait_ms: 2000,
        thread_cpu: false,
    }
}

fn test_seal_gate(ordinal: u64) -> (Arc<TestSealGate>, mpsc::Receiver<()>, mpsc::SyncSender<()>) {
    let (entered_tx, entered_rx) = mpsc::sync_channel(1);
    let (release_tx, release_rx) = mpsc::sync_channel(1);
    (
        Arc::new(TestSealGate {
            ordinal,
            entered: Mutex::new(Some(entered_tx)),
            release: Mutex::new(release_rx),
        }),
        entered_rx,
        release_tx,
    )
}

#[test]
fn remote_drain_fifo_cancel_wakes_full_producer_and_records_wait_cost() {
    let arena = Arc::new(TelemetryArena::new(4096).unwrap());
    let queue = Arc::new(RemoteDrainQueue::new(&arena, 1).unwrap());
    let first = [0x11; RECORD_BYTES];
    let second = [0x22; RECORD_BYTES];
    queue.push_record(&first, || None).unwrap();

    let (started_tx, started_rx) = mpsc::sync_channel(1);
    let blocked_queue = queue.clone();
    let producer = thread::spawn(move || {
        started_tx.send(()).unwrap();
        blocked_queue.push_record(&second, || None)
    });
    started_rx.recv_timeout(Duration::from_secs(1)).unwrap();
    thread::sleep(Duration::from_millis(30));
    queue.cancel();

    assert!(producer.join().unwrap().is_err());
    let costs = queue.costs();
    assert_eq!(costs.full_wait_count, 1);
    assert!(costs.full_wait_ns > 0);
    assert!(costs.full_wait_max_ns > 0);
    match queue.pop_timeout(Duration::from_millis(1)) {
        RemoteDrainPop::Record(record) => assert_eq!(record, first),
        _ => panic!("cancellation must not discard an already queued record"),
    }
}

#[test]
fn remote_drain_costs_report_lifecycle_and_partial_measurements() {
    let arena = Arc::new(TelemetryArena::new(16 * 1024).unwrap());
    let queue = RemoteDrainQueue::new(&arena, 1).unwrap();
    let not_started = queue.costs();
    assert_eq!(not_started.status, "NOT_STARTED");
    assert!(!not_started.partial);
    assert_eq!(not_started.drain_thread_elapsed_ns, 0);
    assert_eq!(not_started.drain_thread_cpu_ns, None);

    queue.mark_started();
    thread::sleep(Duration::from_millis(1));
    let running = queue.costs();
    assert_eq!(running.status, "IN_PROGRESS");
    assert!(running.partial);
    assert!(running.drain_thread_elapsed_ns > 0);
    assert_eq!(running.drain_thread_cpu_ns, None);

    queue.cancel();
    let requested = queue.costs();
    assert_eq!(requested.status, "CANCELLATION_REQUESTED");
    assert!(requested.partial);
    queue.finish_cancelled(running.drain_thread_elapsed_ns, None);
    let cancelled = queue.costs();
    assert_eq!(cancelled.status, "CANCELLED");
    assert!(cancelled.partial);
    assert_eq!(cancelled.drain_thread_cpu_ns, None);

    let complete_queue = RemoteDrainQueue::new(&arena, 1).unwrap();
    complete_queue.mark_started();
    complete_queue.finish(RemoteDrainTerminal::Drained, 123, Some(45));
    let complete = complete_queue.costs();
    assert_eq!(complete.status, "COMPLETE");
    assert!(!complete.partial);
    assert_eq!(complete.drain_thread_elapsed_ns, 123);
    assert_eq!(complete.drain_thread_cpu_ns, Some(45));
}

#[test]
fn bounded_committer_overlaps_180ms_sync_stall_with_producer_and_drain() {
    const EVENTS: u64 = 50_000;
    let (ring_path, ring) = remote_ring("bounded-commit-sync-stall", 4096);
    let output = directory("bounded-commit-sync-stall-output");
    let mut producer_config = remote_producer_config("bounded-commit-sync-stall");
    producer_config.producer_wait_ms = 100;
    producer_config.finalization_wait_ms = 20_000;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1732050807568".into(),
        },
        4 * 1024 * 1024,
        producer_config,
    )
    .unwrap();
    let context = producer.context();
    let (gate, entered, release) = test_seal_gate(0);
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "bounded-commit-sync-stall".into(),
            enabled: true,
            helper_arena_bytes: 10 * 1024 * 1024,
            chunk_bytes: 4 * 1024 * 1024,
            control_reserve_bytes: 12 * 1024 * 1024,
            sink_reserve_bytes: 64 * 1024,
            spool_cap_bytes: 512 * 1024 * 1024,
            total_cap_bytes: 16 * 1024 * 1024 * 1024,
            max_chunks: MAX_CHUNKS,
            flush_interval_ms: 1_000,
            drain_timeout_ms: 20_000,
            active_timeout_ms: 30_000,
            finalization_wait_ms: 20_000,
            thread_cpu: true,
        },
    )
    .unwrap()
    .with_test_seal_gate(gate);
    let (control_tx, control_rx) = mpsc::channel();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let writer_thread = thread::spawn(move || {
        writer.run_with_ready(control_rx, &writer_output, None, ready_tx)
    });
    ready_rx.recv_timeout(Duration::from_secs(5)).unwrap().unwrap();

    let publisher = thread::spawn(move || {
        for sequence in 0..EVENTS {
            context.event("bounded.commit.stall", Outcome::Ok, sequence, 1);
        }
    });
    entered.recv_timeout(Duration::from_secs(10)).unwrap();
    let timer = thread::spawn(move || {
        thread::sleep(Duration::from_millis(180));
        release.send(()).unwrap();
    });
    publisher.join().unwrap();
    timer.join().unwrap();

    let finalization = producer.seal().unwrap();
    control_tx.send(finalization).unwrap();
    drop(control_tx);
    let summary = writer_thread.join().unwrap().unwrap();

    assert!(summary.complete, "{summary:?}");
    assert_eq!(summary.attempted_events, EVENTS);
    assert_eq!(summary.encoded_events, EVENTS);
    assert_eq!(summary.written_events, EVENTS);
    assert_eq!(summary.writer_pipeline_schema_version, 2);
    assert_eq!(summary.written_events_scope, "DURABLE_COMMITTED_CHUNK_PREFIX");
    assert_eq!(summary.rejected_events, 0);
    assert!(summary.producer_max_wait_ns <= 100_000_000);
    let committer = summary.collector_costs.chunk_committer.as_ref().unwrap();
    assert_eq!(committer.request_channel_capacity, 0);
    assert_eq!(committer.in_flight_commit_limit, 1);
    assert_eq!(committer.result_channel_capacity, 1);
    assert_eq!(committer.in_flight_commit_high_water, 1);
    assert_eq!(committer.chunk_buffer_count, 2);
    assert_eq!(committer.chunk_buffer_capacity_bytes, 8 * 1024 * 1024);
    assert_eq!(committer.committed_chunks, summary.chunks.len() as u64);
    assert!(committer.thread_elapsed_ns > 0);
    assert!(committer.thread_cpu_ns.is_some());
    assert!(committer.scope.contains("two arena-owned chunk buffers"));
    let rows = records(&output, &summary);
    assert_eq!(
        rows.iter().map(|row| row[0]).collect::<Vec<_>>(),
        (0..EVENTS).collect::<Vec<_>>()
    );

    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
    std::fs::remove_dir_all(output).unwrap();
}

#[test]
fn bounded_committer_index_cap_does_not_write_an_unindexed_extra_chunk() {
    const EVENTS: u64 = 50_000;
    let (ring_path, ring) = remote_ring("bounded-commit-index-cap", 4096);
    let output = directory("bounded-commit-index-cap-output");
    let mut producer_config = remote_producer_config("bounded-commit-index-cap");
    producer_config.producer_wait_ms = 100;
    producer_config.finalization_wait_ms = 20_000;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "2449489742783".into(),
        },
        4 * 1024 * 1024,
        producer_config,
    )
    .unwrap();
    let context = producer.context();
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "bounded-commit-index-cap".into(),
            enabled: true,
            helper_arena_bytes: 10 * 1024 * 1024,
            chunk_bytes: 4 * 1024 * 1024,
            control_reserve_bytes: 12 * 1024 * 1024,
            sink_reserve_bytes: 64 * 1024,
            spool_cap_bytes: 512 * 1024 * 1024,
            total_cap_bytes: 16 * 1024 * 1024 * 1024,
            max_chunks: 1,
            flush_interval_ms: 1_000,
            drain_timeout_ms: 20_000,
            active_timeout_ms: 30_000,
            finalization_wait_ms: 20_000,
            thread_cpu: false,
        },
    )
    .unwrap();
    let (control_tx, control_rx) = mpsc::channel();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let writer_thread =
        thread::spawn(move || writer.run_with_ready(control_rx, &writer_output, None, ready_tx));
    ready_rx.recv_timeout(Duration::from_secs(5)).unwrap().unwrap();

    for sequence in 0..EVENTS {
        context.event("bounded.commit.index.cap", Outcome::Ok, sequence, 1);
    }
    drop(context);
    control_tx.send(producer.seal().unwrap()).unwrap();
    drop(control_tx);
    let summary = writer_thread.join().unwrap().unwrap();

    assert!(!summary.complete);
    assert_eq!(summary.chunks.len(), 1);
    assert_eq!(summary.written_events, summary.chunks[0].events);
    assert!(summary.failure_reasons.iter().any(|reason| reason == "TRACE_CHUNK_INDEX_CAP_EXCEEDED"));
    let journal = std::fs::read_to_string(output.join("chunks.jsonl")).unwrap();
    assert_eq!(journal.lines().count(), 1);
    let chunk_files = std::fs::read_dir(&output)
        .unwrap()
        .filter_map(Result::ok)
        .filter(|entry| entry.file_name().to_string_lossy().starts_with("chunk-"))
        .count();
    assert_eq!(chunk_files, 1);

    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
    std::fs::remove_dir_all(output).unwrap();
}

#[test]
fn bounded_committer_failure_keeps_only_durable_prefix_and_finishes_drain() {
    const EVENTS: u64 = 50_000;
    let (ring_path, ring) = remote_ring("bounded-commit-failure", 4096);
    let output = directory("bounded-commit-failure-output");
    let mut producer_config = remote_producer_config("bounded-commit-failure");
    producer_config.producer_wait_ms = 100;
    producer_config.finalization_wait_ms = 20_000;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "2236067977499".into(),
        },
        4 * 1024 * 1024,
        producer_config,
    )
    .unwrap();
    let context = producer.context();
    let (gate, entered, release) = test_seal_gate(1);
    drop(entered);
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "bounded-commit-failure".into(),
            enabled: true,
            helper_arena_bytes: 10 * 1024 * 1024,
            chunk_bytes: 4 * 1024 * 1024,
            control_reserve_bytes: 12 * 1024 * 1024,
            sink_reserve_bytes: 64 * 1024,
            spool_cap_bytes: 512 * 1024 * 1024,
            total_cap_bytes: 16 * 1024 * 1024 * 1024,
            max_chunks: MAX_CHUNKS,
            flush_interval_ms: 1_000,
            drain_timeout_ms: 20_000,
            active_timeout_ms: 30_000,
            finalization_wait_ms: 20_000,
            thread_cpu: true,
        },
    )
    .unwrap()
    .with_test_seal_gate(gate);
    let (control_tx, control_rx) = mpsc::channel();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let writer_thread = thread::spawn(move || {
        writer.run_with_ready(control_rx, &writer_output, None, ready_tx)
    });
    ready_rx.recv_timeout(Duration::from_secs(5)).unwrap().unwrap();

    for sequence in 0..EVENTS {
        context.event("bounded.commit.failure", Outcome::Ok, sequence, 1);
    }
    drop(context);
    let finalization = producer.seal().unwrap();
    control_tx.send(finalization).unwrap();
    drop(control_tx);
    let summary = writer_thread.join().unwrap().unwrap();

    assert!(!summary.complete);
    assert_eq!(summary.attempted_events, EVENTS);
    assert_eq!(summary.encoded_events, EVENTS);
    assert_eq!(summary.writer_pipeline_schema_version, 2);
    assert_eq!(summary.written_events_scope, "DURABLE_COMMITTED_CHUNK_PREFIX");
    assert_eq!(summary.rejected_events, 0);
    assert_eq!(summary.chunks.len(), 1);
    assert_eq!(summary.written_events, summary.chunks[0].events);
    assert!(summary.written_events < summary.attempted_events);
    assert!(summary.failure_reasons.iter().any(|reason| reason == "TRACE_WRITE_FAILED"));
    let journal = std::fs::read_to_string(output.join("chunks.jsonl")).unwrap();
    assert_eq!(journal.lines().count(), 1);
    assert_eq!(
        records(&output, &summary)
            .iter()
            .map(|row| row[0])
            .collect::<Vec<_>>(),
        (0..summary.written_events).collect::<Vec<_>>()
    );
    let _ = release;

    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
    std::fs::remove_dir_all(output).unwrap();
}

#[test]
fn remote_drain_fifo_keeps_full_sequence_during_writer_seal_stall() {
    const EVENTS: u64 = 8192;
    let (ring_path, ring) = remote_ring("bounded-drain-stall", 4096);
    let output = directory("bounded-drain-stall-output");
    let mut producer_config = remote_producer_config("bounded-drain-stall");
    producer_config.producer_wait_ms = 100;
    producer_config.finalization_wait_ms = 10_000;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "2718281828459".into(),
        },
        256 * 1024,
        producer_config,
    )
    .unwrap();
    let ctx = producer.context();
    let (gate, entered, release) = test_seal_gate(0);
    let mut writer_config = remote_drain_writer_config("bounded-drain-stall", 12 * 1024 * 1024);
    // Let the writer's timer seal a single partially filled 1 MiB chunk before
    // the deterministic barrier. The 150 ms barrier remains the actual stall
    // under test; smaller fixture chunks would add hundreds of fsyncs here.
    writer_config.chunk_bytes = 1024 * 1024;
    writer_config.flush_interval_ms = 10;
    writer_config.drain_timeout_ms = 10_000;
    writer_config.active_timeout_ms = 10_000;
    writer_config.finalization_wait_ms = 10_000;
    let writer = RemoteWriter::new(ring.clone(), writer_config)
        .unwrap()
        .with_test_drain_capacity(16_384)
        .with_test_seal_gate(gate);
    let (final_tx, final_rx) = mpsc::channel();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let writer_thread =
        thread::spawn(move || writer.run_with_ready(final_rx, &writer_output, None, ready_tx));
    ready_rx
        .recv_timeout(Duration::from_secs(3))
        .unwrap()
        .unwrap();

    for ordinal in 0..47 {
        ctx.counter("remote-drain.stall", ordinal, 0);
    }
    let writer_entered = entered.recv_timeout(Duration::from_secs(5)).is_ok();
    for ordinal in 47..EVENTS {
        ctx.counter("remote-drain.stall", ordinal, 0);
    }
    let finalization = producer.seal().unwrap();
    final_tx.send(finalization).unwrap();
    drop(final_tx);
    let ring_drained_to_fifo = wait_for_condition(Duration::from_secs(5), || {
        let snapshot = ring.snapshot();
        snapshot.producer_closed && snapshot.consumed == snapshot.committed
    });
    // The deterministic seal barrier exceeds the producer's100ms budget. The
    // helper drain actor must absorb the burst in its fixed FIFO while the
    // writer performs no chunk/index disk work.
    thread::sleep(Duration::from_millis(150));
    let released = release.send(()).is_ok();
    let summary = writer_thread.join().unwrap().unwrap();

    assert!(writer_entered && ring_drained_to_fifo && released, "writer_entered={writer_entered} ring_drained_to_fifo={ring_drained_to_fifo} released={released}");
    assert!(summary.complete, "{:?}", summary.failure_reasons);
    assert_eq!(summary.attempted_events, EVENTS);
    assert_eq!(summary.written_events, EVENTS);
    assert_eq!(summary.rejected_events, 0);
    assert_eq!(summary.configured_producer_wait_ms, Some(100));
    assert_eq!(summary.queue_kind, "helper_internal_remote_drain_fifo");
    assert_eq!(summary.queue_capacity, 16_384);
    assert_eq!(
        summary.queue_high_water_includes_inflight_reservations,
        Some(false)
    );
    assert!(summary.queue_high_water_events > 0);
    assert!(summary.queue_high_water_events <= 16_384);
    assert_eq!(summary.rejected_events, 0);
    assert!(summary.producer_max_wait_ns <= 100_000_000);
    let drain = summary.collector_costs.remote_drain_queue.as_ref().unwrap();
    assert_eq!(drain.capacity, 16_384);
    assert_eq!(drain.high_water, summary.queue_high_water_events);
    assert!(drain.drain_thread_elapsed_ns > 0);
    let mut rows = records(&output, &summary);
    rows.sort_by_key(|row| row[0]);
    assert_eq!(
        rows.iter().map(|row| row[0]).collect::<Vec<_>>(),
        (0..EVENTS).collect::<Vec<_>>()
    );

    drop(ctx);
    drop(ring);
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn remote_drain_fifo_exhaustion_backpressures_and_stays_incomplete() {
    let (ring_path, ring) = remote_ring("bounded-drain-exhaustion", 16);
    let output = directory("bounded-drain-exhaustion-output");
    let mut producer_config = remote_producer_config("bounded-drain-exhaustion");
    producer_config.producer_wait_ms = 100;
    producer_config.finalization_wait_ms = 2000;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1618033988749".into(),
        },
        256 * 1024,
        producer_config,
    )
    .unwrap();
    let ctx = producer.context();
    let (gate, entered, release) = test_seal_gate(0);
    let writer = RemoteWriter::new(
        ring.clone(),
        remote_drain_writer_config("bounded-drain-exhaustion", 4 * 1024 * 1024),
    )
    .unwrap()
    .with_test_seal_gate(gate)
    .with_test_drain_capacity(4);
    let (final_tx, final_rx) = mpsc::channel();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let writer_thread =
        thread::spawn(move || writer.run_with_ready(final_rx, &writer_output, None, ready_tx));
    ready_rx
        .recv_timeout(Duration::from_secs(3))
        .unwrap()
        .unwrap();

    for ordinal in 0..47 {
        ctx.counter("remote-drain.exhaustion", ordinal, 0);
    }
    let writer_entered = entered.recv_timeout(Duration::from_secs(3)).is_ok();
    for ordinal in 47..200 {
        ctx.counter("remote-drain.exhaustion", ordinal, 0);
    }
    let finalization = producer.seal().unwrap();
    final_tx.send(finalization).unwrap();
    drop(final_tx);
    let released = release.send(()).is_ok();
    let summary = writer_thread.join().unwrap().unwrap();

    assert!(writer_entered && released);
    assert!(
        !summary.complete,
        "bounded FIFO exhaustion must never look complete"
    );
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "PRODUCER_BACKPRESSURE_TIMEOUT"));
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "REMOTE_PRODUCER_INCOMPLETE"));
    let drain = summary.collector_costs.remote_drain_queue.as_ref().unwrap();
    assert_eq!(drain.capacity, 4);
    assert_eq!(drain.high_water, 4);
    assert_eq!(summary.queue_high_water_events, 4);
    assert_eq!(
        summary.queue_high_water_includes_inflight_reservations,
        Some(false)
    );
    assert_eq!(summary.attempted_events, 200);
    assert!(summary.written_events < summary.attempted_events);

    drop(ctx);
    drop(ring);
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn remote_writer_rejects_mismatched_enabled_finalization_flag() {
    let output = directory("remote-enabled-flag-mismatch");
    let ring_path = output.join("ring.bin");
    let ring = unsafe { Ring::create(&ring_path, 8) }.unwrap();
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "3141592653589".into(),
        },
        256 * 1024,
        RemoteProducerConfig {
            enabled: false,
            ..remote_producer_config("remote-enabled-mismatch")
        },
    )
    .unwrap();
    let finalization = producer.seal().unwrap();
    assert!(!finalization.enabled);
    let (tx, rx) = mpsc::channel();
    tx.send(finalization).unwrap();
    drop(tx);
    let summary = RemoteWriter::new(
        ring,
        RemoteWriterConfig {
            invocation_id: "remote-enabled-mismatch".into(),
            enabled: true,
            helper_arena_bytes: 4 * 1024 * 1024,
            chunk_bytes: 4096,
            control_reserve_bytes: 64 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 1024 * 1024,
            total_cap_bytes: 1024 * 1024,
            max_chunks: 16,
            flush_interval_ms: 10,
            drain_timeout_ms: 1000,
            active_timeout_ms: 1000,
            finalization_wait_ms: 1000,
            thread_cpu: false,
        },
    )
    .unwrap()
    .run(rx, &output, None)
    .unwrap();
    assert!(!summary.complete);
    assert!(summary
        .failure_reasons
        .contains(&"REMOTE_FINALIZATION_ENABLED_MISMATCH".to_owned()));
}

#[test]
fn remote_writer_keeps_durable_prefix_when_reservation_never_resolves() {
    let (ring_path, ring) = remote_ring("writer-pending", 4);
    let output = std::env::temp_dir().join(format!(
        "granular-remote-pending-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    let event = wire::EventRecord {
        sequence: 0,
        offset_ns: 77,
        thread_id: 5,
        span: 0,
        parent: 0,
        boundary_id: boundary_id("pending.prefix"),
        kind: Kind::Instant as u64,
        outcome: Outcome::Ok as u64,
        ids: [ABSENT; 8],
        value_a: 1,
        value_b: 2,
        cpu_ns: 0,
        duration_ns: 0,
        reserved: [0; 2],
    };
    let mut bytes = [0u8; RECORD_BYTES];
    event.encode_into(&mut bytes);
    ring.try_reserve().unwrap().commit(&bytes);
    let _held = ring.try_reserve().unwrap();
    ring.close_producers();

    let (_tx, rx) = mpsc::channel();
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "remote-pending-test".to_owned(),
            enabled: true,
            helper_arena_bytes: 4 * 1024 * 1024,
            chunk_bytes: 4096,
            control_reserve_bytes: 64 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 1024 * 1024,
            total_cap_bytes: 1024 * 1024,
            max_chunks: 16,
            flush_interval_ms: 10,
            drain_timeout_ms: 20,
            active_timeout_ms: 1000,
            finalization_wait_ms: 20,
            thread_cpu: false,
        },
    )
    .unwrap();
    let summary = writer.run(rx, &output, None).unwrap();
    assert!(!summary.complete);
    assert!(summary.clock_origin_unix_ns.is_empty());
    assert!(!summary.event_clock_origin_available);
    assert_eq!(summary.configured_producer_wait_ms, None);
    assert_eq!(summary.shared_ring_mapping_bytes, Some(ring.mapped_bytes()));
    assert_eq!(summary.written_events, 1);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "REMOTE_RING_PENDING_RESERVATION"));
    assert_eq!(summary.chunks.len(), 1);
    assert!(output.join(&summary.chunks[0].filename).exists());

    drop(_held);
    drop(ring);
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn remote_writer_waits_for_long_lived_producer_before_starting_drain_deadline() {
    let (ring_path, ring) = remote_ring("writer-busy-deadline", 4096);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "123456789".into(),
        },
        256 * 1024,
        remote_producer_config("remote-busy-deadline"),
    )
    .unwrap();
    let ctx = producer.context();
    let keep_running = Arc::new(AtomicBool::new(true));
    let producer_running = keep_running.clone();
    let worker = thread::spawn(move || {
        while producer_running.load(Ordering::Acquire) {
            ctx.event("busy.stream", Outcome::Ok, 1, 2);
            thread::sleep(Duration::from_millis(1));
        }
    });

    let output = directory("remote-busy-writer");
    let (control_tx, control_rx) = mpsc::channel();
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "remote-busy-deadline".into(),
            enabled: true,
            helper_arena_bytes: 8 * 1024 * 1024,
            chunk_bytes: 8192,
            control_reserve_bytes: 4 * 1024 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 64 * 1024 * 1024,
            total_cap_bytes: 64 * 1024 * 1024,
            max_chunks: 512,
            flush_interval_ms: 1,
            drain_timeout_ms: 50,
            active_timeout_ms: 1000,
            finalization_wait_ms: 1000,
            thread_cpu: false,
        },
    )
    .unwrap();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let writer_thread =
        thread::spawn(move || writer.run_with_ready(control_rx, &writer_output, None, ready_tx));
    ready_rx
        .recv_timeout(Duration::from_secs(2))
        .unwrap()
        .unwrap();
    thread::sleep(Duration::from_millis(100));
    keep_running.store(false, Ordering::Release);
    worker.join().unwrap();
    let finalization = producer.seal().unwrap();
    control_tx.send(finalization).unwrap();
    drop(control_tx);
    let summary = writer_thread.join().unwrap().unwrap();

    assert!(summary.complete, "{:?}", summary.failure_reasons);
    assert!(
        summary.written_events > 0,
        "prefix should be durably flushed"
    );
    std::fs::remove_dir_all(output).unwrap();
    drop(ring);
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn remote_writer_active_deadline_bounds_continuously_publishing_unclosed_producer() {
    let (ring_path, ring) = remote_ring("active-timeout-open", 4096);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "123456789".into(),
        },
        256 * 1024,
        remote_producer_config("active-timeout-open"),
    )
    .unwrap();
    let ctx = producer.context();
    let keep_running = Arc::new(AtomicBool::new(true));
    let producer_running = keep_running.clone();
    let publisher = thread::spawn(move || {
        while producer_running.load(Ordering::Acquire) {
            ctx.event("busy.unsealed", Outcome::Ok, 1, 2);
            thread::sleep(Duration::from_millis(1));
        }
    });

    let output = directory("remote-active-timeout-open");
    let (_control_tx, control_rx) = mpsc::channel();
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "active-timeout-open".into(),
            enabled: true,
            helper_arena_bytes: 8 * 1024 * 1024,
            chunk_bytes: 8192,
            control_reserve_bytes: 4 * 1024 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 64 * 1024 * 1024,
            total_cap_bytes: 64 * 1024 * 1024,
            max_chunks: 512,
            flush_interval_ms: 1,
            drain_timeout_ms: 25,
            active_timeout_ms: 100,
            finalization_wait_ms: 100,
            thread_cpu: false,
        },
    )
    .unwrap();
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    let writer_output = output.clone();
    let started = Instant::now();
    let writer_thread =
        thread::spawn(move || writer.run_with_ready(control_rx, &writer_output, None, ready_tx));
    ready_rx
        .recv_timeout(Duration::from_secs(2))
        .unwrap()
        .unwrap();
    let summary = writer_thread.join().unwrap().unwrap();
    keep_running.store(false, Ordering::Release);
    publisher.join().unwrap();

    assert!(started.elapsed() < Duration::from_secs(2));
    assert!(
        !summary.complete,
        "open producer must never report complete"
    );
    assert!(
        summary.written_events > 0,
        "durable prefix should be retained"
    );
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "REMOTE_RING_ACTIVE_TIMEOUT"));
    assert!(summary
        .chunks
        .iter()
        .all(|chunk| output.join(&chunk.filename).is_file()));

    ring.mark_incomplete();
    ring.close_producers();
    drop(producer);
    drop(ring);
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn runtime_done_style_close_keeps_unsealed_producer_prefix_incomplete() {
    let (ring_path, ring) = remote_ring("runtime-done-unsealed", 4096);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "123456789".into(),
        },
        256 * 1024,
        remote_producer_config("runtime-done-unsealed"),
    )
    .unwrap();
    let ctx = producer.context();
    for index in 0..8 {
        ctx.event("runtime.done.prefix", Outcome::Ok, index, 1);
    }

    // Models the extension receiving runtimeDone for a worker that exited
    // without sealing. The sticky incomplete bit and close preserve committed
    // slots while allowing the writer to finish without fabricating control.
    ring.mark_incomplete();
    ring.close_producers();
    let output = directory("runtime-done-unsealed");
    let (final_tx, final_rx) = mpsc::channel();
    drop(final_tx);
    let writer = RemoteWriter::new(
        ring.clone(),
        RemoteWriterConfig {
            invocation_id: "runtime-done-unsealed".into(),
            enabled: true,
            helper_arena_bytes: 8 * 1024 * 1024,
            chunk_bytes: 8192,
            control_reserve_bytes: 4 * 1024 * 1024,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 64 * 1024 * 1024,
            total_cap_bytes: 64 * 1024 * 1024,
            max_chunks: 512,
            flush_interval_ms: 1,
            drain_timeout_ms: 100,
            active_timeout_ms: 1000,
            finalization_wait_ms: 100,
            thread_cpu: false,
        },
    )
    .unwrap();
    let summary = writer.run(final_rx, &output, None).unwrap();
    assert!(!summary.complete);
    assert_eq!(summary.written_events, 8);
    assert!(summary
        .failure_reasons
        .iter()
        .any(|reason| reason == "REMOTE_FINALIZATION_MISSING"));
    assert!(summary
        .chunks
        .iter()
        .all(|chunk| output.join(&chunk.filename).is_file()));

    drop(producer);
    drop(ring);
    std::fs::remove_dir_all(output).unwrap();
    std::fs::remove_file(ring_path).unwrap();
}

#[test]
fn remote_producer_overflow_and_late_context_events_are_explicit() {
    let (path, ring) = remote_ring("overflow-late", 2);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1".to_owned(),
        },
        256 * 1024,
        remote_producer_config("remote-overflow"),
    )
    .unwrap();
    let ctx = producer.context();
    ctx.event("one", Outcome::Ok, 1, 0);
    ctx.event("two", Outcome::Ok, 2, 0);
    ctx.event("three", Outcome::Ok, 3, 0);
    let finalized = producer.seal().unwrap();
    assert!(!finalized.complete_at_seal);
    assert!(finalized.ring_overflow);
    assert_eq!(finalized.committed_events, 2);
    assert_eq!(finalized.rejected_events, 1);
    assert!(finalized
        .failure_reasons
        .iter()
        .any(|reason| reason == "PRODUCER_BACKPRESSURE_TIMEOUT"));

    let consumer = ring.claim_consumer().unwrap();
    let before = ring.snapshot().committed;
    ctx.event("late", Outcome::Ok, 4, 0);
    assert!(!ctx.enabled());
    assert_eq!(ring.snapshot().committed, before);
    assert!(ctx
        .shared
        .reasons
        .lock()
        .unwrap()
        .iter()
        .any(|reason| reason == "EVENT_AFTER_SEAL"));
    drop(consumer);
    drop(ctx);
    drop(ring);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn remote_contexts_do_not_leak_between_invocations() {
    let (path_a, ring_a) = remote_ring("invocation-a", 4);
    let (path_b, ring_b) = remote_ring("invocation-b", 4);
    let a = RemoteProducer::new(
        ring_a.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "100".into(),
        },
        256 * 1024,
        remote_producer_config("invocation-a"),
    )
    .unwrap();
    let b = RemoteProducer::new(
        ring_b.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "200".into(),
        },
        256 * 1024,
        remote_producer_config("invocation-b"),
    )
    .unwrap();
    assert!(current().is_none());
    {
        let _guard = a.context().enter();
        assert_eq!(current().unwrap().invocation_id(), "invocation-a");
    }
    assert!(current().is_none());
    {
        let _guard = b.context().enter();
        assert_eq!(current().unwrap().invocation_id(), "invocation-b");
    }
    assert!(current().is_none());
    let _ = a.seal().unwrap();
    let _ = b.seal().unwrap();
    drop(ring_a);
    drop(ring_b);
    std::fs::remove_file(path_a).unwrap();
    std::fs::remove_file(path_b).unwrap();
}

#[test]
fn remote_producer_rejects_events_when_ring_was_closed() {
    let (path, ring) = remote_ring("externally-closed", 4);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1".to_owned(),
        },
        256 * 1024,
        remote_producer_config("remote-closed"),
    )
    .unwrap();
    let ctx = producer.context();
    ring.close_producers();
    ctx.event("closed", Outcome::Ok, 1, 0);
    let finalized = producer.seal().unwrap();
    assert!(finalized.admissions_closed);
    assert!(!finalized.complete_at_seal);
    assert_eq!(finalized.attempted_events, 1);
    assert_eq!(finalized.committed_events, 0);
    assert_eq!(finalized.rejected_events, 1);
    assert!(finalized
        .failure_reasons
        .iter()
        .any(|reason| reason == "WRITER_DISCONNECTED"));
    drop(ctx);
    drop(ring);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn remote_metadata_after_seal_fails_without_changing_returned_control() {
    let (path, ring) = remote_ring("metadata-after-seal", 4);
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1000".to_owned(),
        },
        256 * 1024,
        remote_producer_config("remote-metadata-seal"),
    )
    .unwrap();
    let ctx = producer.context();
    ctx.metadata_ref("before", &serde_json::json!({"ok": true}));
    let finalization = producer.seal().unwrap();
    assert!(finalization.metadata.contains_key("before"));
    assert!(!finalization.metadata.contains_key("after"));

    ctx.metadata_ref("after", &serde_json::json!({"late": true}));
    ctx.register_node(0x1234, 9);
    assert_eq!(ctx.node_for(0x5678), ABSENT);
    assert!(ctx.shared.failed.load(Ordering::Acquire));
    assert!(ctx
        .shared
        .reasons
        .try_lock()
        .unwrap()
        .iter()
        .any(|reason| reason == "METADATA_AFTER_SEAL"));
    assert!(!finalization.metadata.contains_key("after"));
    drop(ctx);
    drop(ring);
    std::fs::remove_file(path).unwrap();
}

struct BlockingMetadataValue {
    gate: Arc<(Mutex<bool>, std::sync::Condvar)>,
    entered: Arc<Mutex<Option<std::sync::mpsc::Sender<()>>>>,
}

impl Serialize for BlockingMetadataValue {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        if let Some(entered) = self.entered.lock().unwrap().take() {
            let _ = entered.send(());
        }
        let (released, changed) = &*self.gate;
        let mut released = released.lock().unwrap();
        while !*released {
            released = changed.wait(released).unwrap();
        }
        serializer.serialize_u64(7)
    }
}

#[test]
fn blocked_remote_metadata_makes_seal_return_timed_out_without_waiting_on_maps() {
    let (path, ring) = remote_ring("blocked-metadata", 4);
    let mut config = remote_producer_config("remote-blocked-metadata");
    config.finalization_wait_ms = 20;
    let producer = RemoteProducer::new(
        ring.clone(),
        RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: "1000".to_owned(),
        },
        256 * 1024,
        config,
    )
    .unwrap();
    let ctx = producer.context();
    let gate = Arc::new((Mutex::new(false), std::sync::Condvar::new()));
    let (entered_tx, entered_rx) = std::sync::mpsc::channel();
    let entered = Arc::new(Mutex::new(Some(entered_tx)));
    let worker_ctx = ctx.clone();
    let worker_gate = gate.clone();
    let worker_entered = entered.clone();
    let metadata_thread = thread::spawn(move || {
        worker_ctx.metadata_ref(
            "blocked",
            &BlockingMetadataValue {
                gate: worker_gate,
                entered: worker_entered,
            },
        );
    });
    entered_rx
        .recv_timeout(Duration::from_secs(1))
        .expect("metadata serializer entered barrier");

    let started = Instant::now();
    let seal_result = producer.seal();
    assert_eq!(seal_result.unwrap_err().kind(), io::ErrorKind::TimedOut);
    assert!(started.elapsed() < Duration::from_millis(500));
    assert!(ring.snapshot().producer_closed);
    assert!(ring.snapshot().incomplete);

    let (released, changed) = &*gate;
    *released.lock().unwrap() = true;
    changed.notify_all();
    metadata_thread.join().unwrap();
    assert!(ctx.shared.failed.load(Ordering::Acquire));
    assert!(!ctx
        .shared
        .metadata
        .lock()
        .unwrap()
        .contains_key(&MetadataKey::inline_probe(b"blocked").unwrap()));
    drop(ctx);
    drop(ring);
    std::fs::remove_file(path).unwrap();
}
