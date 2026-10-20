//! Fixed trace-event wire record shared by the recorder and bounded transports.
//!
//! Version 3 is exactly 22 little-endian `u64` words (176 bytes). Kind,
//! outcome, optional-ID sentinels, and reserved words stay raw so decode then
//! encode preserves unknown values byte-for-byte.

use std::mem::size_of;

pub const EVENT_RECORD_BYTES: usize = 176;
pub const EVENT_RECORD_WORDS: usize = 22;

/// Allocation-free representation of the existing 176-byte event record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EventRecord {
    pub sequence: u64,
    pub offset_ns: u64,
    pub thread_id: u64,
    pub span: u64,
    pub parent: u64,
    pub boundary_id: u64,
    /// Raw wire value. Unknown values are preserved by decode/encode.
    pub kind: u64,
    /// Raw wire value. Unknown values are preserved by decode/encode.
    pub outcome: u64,
    /// Raw IDs; `u64::MAX` is the existing ABSENT sentinel.
    pub ids: [u64; 8],
    pub value_a: u64,
    pub value_b: u64,
    pub cpu_ns: u64,
    pub duration_ns: u64,
    /// Reserved wire words are passed through unchanged.
    pub reserved: [u64; 2],
}

const _: () = assert!(EVENT_RECORD_WORDS * size_of::<u64>() == EVENT_RECORD_BYTES);

impl EventRecord {
    /// Encode this event as exactly 176 little-endian bytes.
    pub fn encode_into(&self, output: &mut [u8; EVENT_RECORD_BYTES]) {
        let words = [
            self.sequence,
            self.offset_ns,
            self.thread_id,
            self.span,
            self.parent,
            self.boundary_id,
            self.kind,
            self.outcome,
            self.ids[0],
            self.ids[1],
            self.ids[2],
            self.ids[3],
            self.ids[4],
            self.ids[5],
            self.ids[6],
            self.ids[7],
            self.value_a,
            self.value_b,
            self.cpu_ns,
            self.duration_ns,
            self.reserved[0],
            self.reserved[1],
        ];
        for (index, word) in words.into_iter().enumerate() {
            let start = index * size_of::<u64>();
            output[start..start + size_of::<u64>()].copy_from_slice(&word.to_le_bytes());
        }
    }

    /// Decode exactly 176 bytes without validating or normalizing raw words.
    pub fn decode(input: &[u8; EVENT_RECORD_BYTES]) -> Self {
        let mut words = [0u64; EVENT_RECORD_WORDS];
        for (index, word) in words.iter_mut().enumerate() {
            let start = index * size_of::<u64>();
            *word = u64::from_le_bytes(input[start..start + size_of::<u64>()].try_into().unwrap());
        }
        Self {
            sequence: words[0],
            offset_ns: words[1],
            thread_id: words[2],
            span: words[3],
            parent: words[4],
            boundary_id: words[5],
            kind: words[6],
            outcome: words[7],
            ids: words[8..16].try_into().unwrap(),
            value_a: words[16],
            value_b: words[17],
            cpu_ns: words[18],
            duration_ns: words[19],
            reserved: [words[20], words[21]],
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture() -> EventRecord {
        EventRecord {
            sequence: 1,
            offset_ns: 2,
            thread_id: 3,
            span: 4,
            parent: 5,
            boundary_id: 6,
            kind: u64::MAX - 1,
            outcome: u64::MAX - 2,
            ids: [u64::MAX, 9, 10, 11, 12, 13, 14, 15],
            value_a: 17,
            value_b: 18,
            cpu_ns: 19,
            duration_ns: 20,
            reserved: [0x2122_2324_2526_2728, 0x3132_3334_3536_3738],
        }
    }

    #[test]
    fn literal_independent_word_layout_is_exact() {
        let event = fixture();
        let mut encoded = [0u8; EVENT_RECORD_BYTES];
        event.encode_into(&mut encoded);

        // Independent fixture: expected sequence of words is intentionally
        // written separately from EventRecord's encoder implementation.
        let expected_words: [u64; 22] = [
            1,
            2,
            3,
            4,
            5,
            6,
            u64::MAX - 1,
            u64::MAX - 2,
            u64::MAX,
            9,
            10,
            11,
            12,
            13,
            14,
            15,
            17,
            18,
            19,
            20,
            0x2122_2324_2526_2728,
            0x3132_3334_3536_3738,
        ];
        let mut expected = [0u8; EVENT_RECORD_BYTES];
        for (index, word) in expected_words.into_iter().enumerate() {
            expected[index * 8..index * 8 + 8].copy_from_slice(&word.to_le_bytes());
        }
        assert_eq!(encoded, expected);
        assert_eq!(EventRecord::decode(&expected), event);
    }

    #[test]
    fn unknown_kind_outcome_and_reserved_words_round_trip_raw() {
        let record = fixture();
        let mut bytes = [0u8; EVENT_RECORD_BYTES];
        record.encode_into(&mut bytes);
        let decoded = EventRecord::decode(&bytes);
        assert_eq!(decoded.kind, u64::MAX - 1);
        assert_eq!(decoded.outcome, u64::MAX - 2);
        assert_eq!(decoded.ids[0], u64::MAX);
        assert_eq!(decoded.reserved, record.reserved);
        let mut reencoded = [0u8; EVENT_RECORD_BYTES];
        decoded.encode_into(&mut reencoded);
        assert_eq!(reencoded, bytes);
    }

    #[test]
    fn recorder_event_append_matches_independent_fixture() {
        let event = crate::Event {
            sequence: 1,
            offset_ns: 2,
            thread_id: 3,
            span: 4,
            parent: 5,
            boundary: "wire fixture",
            kind: crate::Kind::Begin,
            outcome: crate::Outcome::Enter,
            ids: crate::Ids {
                node: Some(8),
                partition: None,
                task: Some(10),
                file: Some(11),
                row_group: Some(12),
                column: Some(13),
                page: Some(14),
                batch: Some(15),
            },
            value_a: 17,
            value_b: 18,
            cpu_ns: 19,
            duration_ns: 20,
        };
        let mut actual = [0u8; EVENT_RECORD_BYTES];
        let mut offset = 0;
        event.append(&mut actual, &mut offset);

        let expected_words = [
            1,
            2,
            3,
            4,
            5,
            crate::boundary_id("wire fixture"),
            1,
            0,
            8,
            u64::MAX,
            10,
            11,
            12,
            13,
            14,
            15,
            17,
            18,
            19,
            20,
            0,
            0,
        ];
        let mut expected = [0u8; EVENT_RECORD_BYTES];
        for (index, word) in expected_words.into_iter().enumerate() {
            expected[index * 8..index * 8 + 8].copy_from_slice(&word.to_le_bytes());
        }
        assert_eq!(offset, EVENT_RECORD_BYTES);
        assert_eq!(actual, expected);
    }
}
