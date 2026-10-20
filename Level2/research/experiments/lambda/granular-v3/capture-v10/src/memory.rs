//! Additive observations around the unchanged DataFusion memory-pool policy.
//! Reservation reads are concurrent snapshots, not a global allocation timeline.
//! This covers DataFusion reservations, not every Rust/Arrow/SDK heap allocation.
use datafusion::{
    common::Result,
    execution::memory_pool::{
        GreedyMemoryPool, MemoryConsumer, MemoryLimit, MemoryPool, MemoryReservation,
    },
};
use granular_trace::{SpanGuard, TraceContext};
use serde::{Serialize, Serializer};
use std::fmt::{self, Write as _};
use std::sync::{
    atomic::{AtomicU64, Ordering},
    Arc,
};

#[derive(Debug)]
pub struct TracingMemoryPool {
    inner: Arc<dyn MemoryPool>,
    context: Option<TraceContext>,
    id: u64,
}
impl TracingMemoryPool {
    pub fn greedy(bytes: usize) -> Self {
        Self::new(
            Arc::new(GreedyMemoryPool::new(bytes)),
            granular_trace::current(),
        )
    }

    /// Build a DataFusion greedy pool whose policy state remains workload-owned
    /// while the outer tracing wrapper is allocated in the worker telemetry heap.
    pub fn greedy_shared(bytes: usize) -> Arc<Self> {
        // Keep the query memory policy and its Arc control block on the ordinary
        // workload allocator. Only the tracing wrapper belongs to telemetry.
        let inner: Arc<dyn MemoryPool> = Arc::new(GreedyMemoryPool::new(bytes));
        let context = granular_trace::current();
        crate::telemetry_allocations::with_scope(|| Arc::new(Self::new(inner, context)))
    }

    pub fn new(inner: Arc<dyn MemoryPool>, context: Option<TraceContext>) -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(1);
        let id = NEXT.fetch_add(1, Ordering::Relaxed);
        if let Some(context) = context.as_ref().filter(|c| c.enabled()) {
            let metadata = PoolMetadata {
                pool_id: id,
                scope: "DataFusion logical reservations, not whole-process allocated bytes",
                inner_policy: DebugText(&*inner),
                limit: limit(&inner.memory_limit()),
                counter_fields: CounterFields::default(),
                concurrency: "before/after reads can include concurrent reservations; do not infer an exclusive allocation delta",
            };
            context.metadata_ref(format_args!("memory/pool/{id}"), &metadata);
        }
        Self { inner, context, id }
    }
    fn context(&self) -> Option<TraceContext> {
        let saved = self.context.as_ref()?.clone();
        if !saved.enabled() {
            return None;
        }
        Some(
            granular_trace::current()
                .filter(|c| c.invocation_id() == saved.invocation_id())
                .unwrap_or(saved),
        )
    }
    fn begin(
        &self,
        name: &'static str,
        consumer: Option<&MemoryConsumer>,
        requested: usize,
    ) -> Option<SpanGuard> {
        let context = self.context()?;
        let mut span = context.span(name);
        if let Some(consumer) = consumer {
            span.values(consumer.id() as u64, requested as u64)
        } else {
            span.values(self.id, requested as u64)
        }
        Some(span)
    }
    fn before(&self, reservation: &MemoryReservation, active: bool) {
        if active {
            granular_trace::counter(
                "memory.reservation.size.before",
                reservation.consumer().id() as u64,
                reservation.size() as u64,
            );
            granular_trace::counter(
                "memory.pool.reserved.before",
                self.id,
                self.inner.reserved() as u64,
            );
        }
    }
    fn after(&self, active: bool) {
        if active {
            granular_trace::counter(
                "memory.pool.reserved.after",
                self.id,
                self.inner.reserved() as u64,
            )
        }
    }
}
#[derive(Serialize)]
struct MemoryLimitMetadata {
    kind: &'static str,
    bytes: Option<usize>,
}

fn limit(value: &MemoryLimit) -> MemoryLimitMetadata {
    match value {
        MemoryLimit::Finite(bytes) => MemoryLimitMetadata {
            kind: "finite",
            bytes: Some(*bytes),
        },
        MemoryLimit::Infinite => MemoryLimitMetadata {
            kind: "infinite",
            bytes: None,
        },
        MemoryLimit::Unknown => MemoryLimitMetadata {
            kind: "unknown",
            bytes: None,
        },
    }
}

#[derive(Serialize)]
struct PoolMetadata<'a> {
    pool_id: u64,
    scope: &'static str,
    inner_policy: DebugText<'a>,
    limit: MemoryLimitMetadata,
    counter_fields: CounterFields,
    concurrency: &'static str,
}

#[derive(Serialize)]
struct CounterFields {
    #[serde(rename = "memory.pool.reserved.before/after")]
    pool_reserved: [&'static str; 2],
    #[serde(rename = "memory.reservation.size.before")]
    reservation_size: [&'static str; 2],
    #[serde(rename = "grow/shrink/try_grow span_end")]
    grow_shrink: [&'static str; 2],
    #[serde(rename = "memory.consumer.register/unregister span_end")]
    consumer_lifecycle: [&'static str; 2],
}
impl Default for CounterFields {
    fn default() -> Self {
        Self {
            pool_reserved: ["pool_id", "reserved_bytes"],
            reservation_size: ["consumer_id", "reservation_bytes_before_callback"],
            grow_shrink: ["consumer_id", "requested_bytes"],
            consumer_lifecycle: ["consumer_id", "can_spill_0_or_1"],
        }
    }
}

#[derive(Serialize)]
struct ConsumerMetadata<'a> {
    pool_id: u64,
    consumer_id: usize,
    name: &'a str,
    can_spill: bool,
    registration_context: granular_trace::Ids,
}

struct DebugText<'a>(&'a dyn std::fmt::Debug);
impl Serialize for DebugText<'_> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        const CAP: usize = 1024;
        struct Buffer {
            bytes: [u8; CAP],
            len: usize,
        }
        impl fmt::Write for Buffer {
            fn write_str(&mut self, value: &str) -> fmt::Result {
                let end = self.len.checked_add(value.len()).ok_or(fmt::Error)?;
                if end > self.bytes.len() {
                    return Err(fmt::Error);
                }
                self.bytes[self.len..end].copy_from_slice(value.as_bytes());
                self.len = end;
                Ok(())
            }
        }
        let mut buffer = Buffer {
            bytes: [0; CAP],
            len: 0,
        };
        write!(&mut buffer, "{:?}", self.0).map_err(serde::ser::Error::custom)?;
        let text =
            std::str::from_utf8(&buffer.bytes[..buffer.len]).map_err(serde::ser::Error::custom)?;
        serializer.serialize_str(text)
    }
}

impl MemoryPool for TracingMemoryPool {
    fn register(&self, consumer: &MemoryConsumer) {
        let mut span = self.begin(
            "memory.consumer.register",
            Some(consumer),
            consumer.can_spill() as usize,
        );
        if let Some(context) = self.context() {
            let metadata = ConsumerMetadata {
                pool_id: self.id,
                consumer_id: consumer.id(),
                name: consumer.name(),
                can_spill: consumer.can_spill(),
                registration_context: context.ids(),
            };
            context.metadata_ref(format_args!("memory/consumer/{}", consumer.id()), &metadata);
        }
        self.inner.register(consumer);
        if let Some(span) = span.as_mut() {
            span.outcome(granular_trace::Outcome::Ok)
        }
    }
    fn unregister(&self, consumer: &MemoryConsumer) {
        let _span = self.begin(
            "memory.consumer.unregister",
            Some(consumer),
            consumer.can_spill() as usize,
        );
        self.inner.unregister(consumer);
    }
    fn grow(&self, reservation: &MemoryReservation, additional: usize) {
        let span = self.begin("memory.pool.grow", Some(reservation.consumer()), additional);
        self.before(reservation, span.is_some());
        self.inner.grow(reservation, additional);
        self.after(span.is_some());
    }
    fn shrink(&self, reservation: &MemoryReservation, shrink: usize) {
        let span = self.begin("memory.pool.shrink", Some(reservation.consumer()), shrink);
        self.before(reservation, span.is_some());
        self.inner.shrink(reservation, shrink);
        self.after(span.is_some());
    }
    fn try_grow(&self, reservation: &MemoryReservation, additional: usize) -> Result<()> {
        let mut span = self.begin(
            "memory.pool.try_grow",
            Some(reservation.consumer()),
            additional,
        );
        self.before(reservation, span.is_some());
        let result = self.inner.try_grow(reservation, additional);
        self.after(span.is_some());
        if let Some(span) = span.as_mut() {
            if result.is_err() {
                span.error()
            } else {
                span.outcome(granular_trace::Outcome::Ok)
            }
        }
        result
    }
    fn reserved(&self) -> usize {
        let mut span = self.begin("memory.pool.reserved", None, 0);
        let value = self.inner.reserved();
        if let Some(span) = span.as_mut() {
            span.values(self.id, value as u64)
        }
        value
    }
    fn memory_limit(&self) -> MemoryLimit {
        let _span = self.begin("memory.pool.memory_limit", None, 0);
        let value = self.inner.memory_limit();
        if self.context().is_some() {
            match value {
                MemoryLimit::Finite(bytes) => {
                    granular_trace::counter("memory.pool.limit.finite", self.id, bytes as u64)
                }
                MemoryLimit::Infinite => {
                    granular_trace::counter("memory.pool.limit.infinite", self.id, 0)
                }
                MemoryLimit::Unknown => {
                    granular_trace::counter("memory.pool.limit.unknown", self.id, 0)
                }
            }
        }
        value
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn operation_sequence(pool: Arc<dyn MemoryPool>) -> (Vec<usize>, String) {
        let mut reservation = MemoryConsumer::new("parity")
            .with_can_spill(true)
            .register(&pool);
        let mut sizes = vec![pool.reserved()];
        reservation.try_grow(8).unwrap();
        sizes.push(pool.reserved());
        let error = reservation.try_grow(4).unwrap_err().to_string();
        sizes.push(pool.reserved());
        reservation.shrink(3);
        sizes.push(pool.reserved());
        reservation.grow(20);
        sizes.push(pool.reserved());
        drop(reservation);
        sizes.push(pool.reserved());
        assert!(matches!(pool.memory_limit(), MemoryLimit::Finite(10)));
        (sizes, error)
    }
    #[test]
    fn native_policy_failure_and_drop_are_unchanged() {
        let native = operation_sequence(Arc::new(GreedyMemoryPool::new(10)));
        let wrapped = operation_sequence(Arc::new(TracingMemoryPool::new(
            Arc::new(GreedyMemoryPool::new(10)),
            None,
        )));
        assert_eq!(native, wrapped);
        assert_eq!(wrapped.0, vec![0, 8, 8, 5, 25, 0]);
    }
    #[tokio::test]
    async fn failed_reservations_and_drop_stay_with_pool_invocation() {
        use granular_trace::{Recorder, TraceConfig};
        let root = std::env::temp_dir().join(format!("v3-memory-{}", uuid::Uuid::new_v4()));
        let a = Recorder::start(
            TraceConfig {
                invocation_id: "memory-owner".into(),
                ..Default::default()
            },
            root.join("a"),
        )
        .unwrap();
        let b = Recorder::start(
            TraceConfig {
                invocation_id: "other".into(),
                ..Default::default()
            },
            root.join("b"),
        )
        .unwrap();
        let ca = a.context();
        let cb = b.context();
        let pool: Arc<dyn MemoryPool> = Arc::new(TracingMemoryPool::new(
            Arc::new(GreedyMemoryPool::new(10)),
            Some(ca),
        ));
        cb.instrument("unrelated.outer", async {
            operation_sequence(pool);
        })
        .await;
        let a = a.finish().unwrap();
        let b = b.finish().unwrap();
        assert!(a.complete && b.complete);
        assert!(a.boundaries.values().any(|n| n == "memory.pool.try_grow"));
        assert!(a
            .boundaries
            .values()
            .any(|n| n == "memory.consumer.unregister"));
        assert!(!b.boundaries.values().any(|n| n.starts_with("memory.")));
        let try_id = granular_trace::boundary_id("memory.pool.try_grow");
        let mut failures = 0;
        for chunk in &a.chunks {
            let bytes = std::fs::read(root.join("a").join(&chunk.filename)).unwrap();
            for record in bytes[8..].chunks_exact(granular_trace::RECORD_BYTES) {
                let at =
                    |i: usize| u64::from_le_bytes(record[i * 8..i * 8 + 8].try_into().unwrap());
                if at(5) == try_id && at(6) == 2 && at(7) == granular_trace::Outcome::Error as u64 {
                    failures += 1;
                    assert_eq!(at(17), 4)
                }
            }
        }
        assert_eq!(failures, 1);
        std::fs::remove_dir_all(root).unwrap();
    }
}
