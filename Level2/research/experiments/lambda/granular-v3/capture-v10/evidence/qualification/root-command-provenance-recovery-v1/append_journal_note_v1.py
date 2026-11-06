"""Document verified command-history coverage and its explicit limits."""
from pathlib import Path
root=Path(__file__).resolve().parents[3]
j=root.parent/'ENGINEERING-JOURNAL.md';s=j.read_text();marker='<!-- CURRENT ENGINEERING STATE BEGIN -->'
note="""

### Command provenance audit, 6 November

Root independently rehashed 184 references across the recovery manifest and its referenced command-binding manifest (action `b4b5b86f029c4436aa83696a64323769`). The recovery identifies 30 transcript-backed command inputs and 30 receipts whose enclosing Codex command input was not recovered. Some rendered historical “Command” entries are logical action labels; they must not be treated as exact executed shell commands. The outer source17 publication receipt proves its subprocess argv and working directory through the pinned recorder implementation, while its enclosing Codex command remains unavailable. No historical action was rerun or reconstructed. The first root verifier incorrectly assumed the binding summary was a list; that failed check is retained, followed by the corrected passing verifier. These limits concern command-history coverage and do not promote or invalidate separately hash-verified binary or measurement evidence. [Recovery manifest](capture-v10/evidence/qualification/root-command-provenance-recovery-v1/manifest-v4.json).
"""
assert marker in s and '### Command provenance audit, 6 November' not in s
q=j.with_name('.command-provenance-note.tmp');assert not q.exists();q.write_text(s.replace(marker,marker+note,1));q.replace(j)
print('PROVENANCE_COVERAGE_AND_GAPS_DOCUMENTED')
