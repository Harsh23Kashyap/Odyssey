"""Refresh exact accounting bindings after the reviewed controller transport edit."""
from pathlib import Path
import hashlib
ROOT=Path(__file__).resolve().parents[2]
def digest(path):return hashlib.sha256((ROOT/path).read_bytes()).hexdigest()
def replace(path,before,after):
    p=ROOT/path;s=p.read_text();assert s.count(before)==1,(path,before);p.write_text(s.replace(before,after))
prior='013c77bfb9a29eadf235dbbb3ccc06f2f2525ba3ea581d574fc2f44f243133b8'
current=digest('python/controller.py')
replace('python/expected_failure_accounting.py',prior,current)
replace('python/expected_fault_accounting.py',prior,current)
stress=digest('python/expected_failure_accounting.py')
replace('python/expected_fault_accounting.py','bcc24a6222e620e8c94704931c8471da17c8675de86304b6eae5d37a2a411d56',stress)
faults=digest('python/expected_fault_accounting.py')
replace('python/campaign.py','bcc24a6222e620e8c94704931c8471da17c8675de86304b6eae5d37a2a411d56',stress)
replace('python/campaign.py','5e9aec102467d0e7efeb994017fdb921c8ba6604abf3d0ef58aa3b9cab0f6798',faults)
replace('tests/test_controller_auditor_generation_bridge.py',"with patch.object(archive, 'verify_sources', return_value='f' * 64), \\\n                 patch.object(controller, 'platform_capture_mode', return_value='cloudwatch_only'),", "with patch('auditor_transport.configure_auditor_keepalive', side_effect=lambda client: client), \\\n                 patch.object(archive, 'verify_sources', return_value='f' * 64), \\\n                 patch.object(controller, 'platform_capture_mode', return_value='cloudwatch_only'),")
print('Exact controller/accounting pin chain refreshed; no validator conditions changed.')
