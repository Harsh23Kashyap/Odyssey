from pathlib import Path
p=Path('Q/run-until-qualification-backend-candidate-v1/python/campaign.py')
s=p.read_text()
start=s.index('    gate_path_value = gate_path(root, \'platform-stress\')',s.index('def qualification_platform_evidence(root):'))
end=s.index('    fault_module, fault_module_ref = _load_pinned_qualification_accounting_module(',start)
branch=s[start:end]
helper='''def _platform_stress_evidence(root):
    """Shared strict platform-stress proof used by qualification and its alias."""
    root = Path(root)
    require_gate(root, 'stress')
'''+branch+'''    return locals()


'''
s=s[:start]+'''    stress_evidence = _platform_stress_evidence(root)
    stress_mode = stress_evidence['stress_mode']
    stress_accounting = stress_evidence['stress_accounting']
    gate_raw = stress_evidence['gate_raw']
    gate_digest = stress_evidence['gate_digest']
    receipt_raw = stress_evidence.get('receipt_raw')
    receipt = stress_evidence.get('receipt')
'''+s[end:]
pos=s.index('def qualification_platform_evidence(root):')
s=s[:pos]+helper+s[pos:]
old='''                require_gate(selected_root, name)
'''
new='''                if name == 'platform-stress':
                    stress_gate = gate_path(selected_root, 'platform-stress')
                    if (stress_gate.is_file() and not stress_gate.is_symlink()
                            and digest(stress_gate) == HISTORICAL_STRESS_GATE_SHA256):
                        _platform_stress_evidence(selected_root)
                    else:
                        require_gate(selected_root, name)
                else:
                    require_gate(selected_root, name)
'''
assert old in s
s=s.replace(old,new,1)
p.write_text(s)
