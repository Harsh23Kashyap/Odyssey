from pathlib import Path
import hashlib,json
p=Path('src/bin/telemetry_extension.rs')
s=p.read_text(); old=s
start=s.index('    let mut groups = Vec::<GroupedEvent')
end=s.index('    let mut unjoined',start)
s=s[:start]+'''    let mut groups = grouping_storage(events.0.len())?;
'''+s[end:]
pos=s.index('struct RawEventList')
s=s[:pos]+'''// Keep the admission ceiling, but reserve only for events actually received.
// The borrowed input cannot grow while grouping, so one slot per event suffices.
fn grouping_storage<'a>(event_count: usize) -> Result<Vec<GroupedEvent<'a>>> {
    if event_count > EVENT_COUNT_CAP {
        bail!("platform grouping event count exceeds subscription bound")
    }
    if GROUPED_EVENT_STORAGE_CAP_BYTES > PARSER_BYTES {
        bail!("fixed platform grouping table exceeds parser memory allocation")
    }
    let mut groups = Vec::new();
    groups.try_reserve_exact(event_count)?;
    if groups.capacity() > EVENT_COUNT_CAP {
        bail!("platform grouping allocation exceeded its fixed capacity")
    }
    Ok(groups)
}

'''+s[pos:]
pos=s.index('    #[test]\n    fn bounded_json_reserves')
s=s[:pos]+'''    #[test]
    fn grouping_storage_reserves_actual_count_without_reducing_coverage() {
        assert_eq!(std::mem::size_of::<GroupedEvent<'static>>(), 672);
        for count in [0, 1, 3, EVENT_COUNT_CAP] {
            let groups = grouping_storage(count).unwrap();
            assert_eq!(groups.capacity(), count);
            assert!(groups.is_empty());
        }
        assert!(grouping_storage(EVENT_COUNT_CAP + 1).is_err());
    }

'''+s[pos:]
p.write_text(s)
print(json.dumps({'before_sha256':hashlib.sha256(old.encode()).hexdigest(),'after_sha256':hashlib.sha256(s.encode()).hexdigest(),'scope':'actual-length platform grouping allocation; same event and memory ceilings'}))
